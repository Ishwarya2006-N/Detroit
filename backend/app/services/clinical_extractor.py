"""Privacy-safe clinical entity extraction from supporting medical documents.

Extracts tests, medicines, procedures, dates, quantities, and sanitized clinical
references while preserving source document attribution and page numbers.
Never invents missing information or retains patient personal identifiers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.evidence import ClinicalEntityCategory, EvidenceDocumentType
from app.services.audit_service import normalize_service_name

_PII_PREFIX_RE = re.compile(
    r"^(?:patient\s*name|name\s*of\s*patient|patient|mrn|uhid|ip\s*no|op\s*no|uhid\s*no|"
    r"phone|mobile|contact|email|address|residence|aadhaar|pan\s*no|dob|date\s*of\s*birth|"
    r"guardian|spouse|attender|age\s*/?\s*sex|sex\s*/?\s*age|gender)\b\s*[:\-]",
    re.IGNORECASE,
)

_PHONE_RE = re.compile(r"(?:\+91[\-\s]?)?\b[6-9]\d{9}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[\s\-]\d{4}[\s\-]\d{4}\b")

_DATE_PATTERNS = (
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    re.compile(r"\b(\d{2}/\d{2}/\d{4})\b"),
    re.compile(r"\b(\d{2}-\d{2}-\d{4})\b"),
    re.compile(r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b", re.IGNORECASE),
)

_UNIT_WORD_PATTERN = (
    r"(?:tablets?|tabs?|capsules?|caps?|vials?|ampoules?|amps?|bottles?|strips?|sachets?|"
    r"syringes?|packs?|kits?|sessions?|sittings?|days?|hours?|hrs?|tests?|scans?|procedures?|"
    r"units?|nos?\.?|ml|litres?|liters?|l|mg|mcg|grams?|g)"
)

_UNIT_ALIASES: dict[str, str] = {
    "tab": "tablet",
    "tabs": "tablet",
    "tablet": "tablet",
    "tablets": "tablet",
    "cap": "capsule",
    "caps": "capsule",
    "capsule": "capsule",
    "capsules": "capsule",
    "vial": "vial",
    "vials": "vial",
    "amp": "ampoule",
    "amps": "ampoule",
    "ampoule": "ampoule",
    "ampoules": "ampoule",
    "bottle": "bottle",
    "bottles": "bottle",
    "strip": "strip",
    "strips": "strip",
    "sachet": "sachet",
    "sachets": "sachet",
    "syringe": "syringe",
    "syringes": "syringe",
    "pack": "pack",
    "packs": "pack",
    "kit": "kit",
    "kits": "kit",
    "session": "session",
    "sessions": "session",
    "sitting": "session",
    "sittings": "session",
    "day": "day",
    "days": "day",
    "hr": "hour",
    "hrs": "hour",
    "hour": "hour",
    "hours": "hour",
    "test": "test",
    "tests": "test",
    "scan": "scan",
    "scans": "scan",
    "procedure": "procedure",
    "procedures": "procedure",
    "unit": "unit",
    "units": "unit",
    "no": "unit",
    "nos": "unit",
    "ml": "ml",
    "l": "l",
    "liter": "l",
    "liters": "l",
    "litre": "l",
    "litres": "l",
    "mg": "mg",
    "mcg": "mcg",
    "g": "g",
    "gram": "g",
    "grams": "g",
}

_EXPLICIT_QTY_PATTERNS = (
    re.compile(rf"\b(?:qty|quantity|count)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*({_UNIT_WORD_PATTERN})?\b", re.IGNORECASE),
    re.compile(rf"\bx\s*(\d+(?:\.\d+)?)\s*({_UNIT_WORD_PATTERN})?\b", re.IGNORECASE),
    re.compile(rf"\b(\d+(?:\.\d+)?)\s*x(?:\s*({_UNIT_WORD_PATTERN}))?\b", re.IGNORECASE),
)

_COUNT_UNIT_PATTERN = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(tablets?|tabs?|capsules?|caps?|vials?|ampoules?|amps?|bottles?|strips?|sachets?|"
    r"syringes?|packs?|kits?|sessions?|sittings?|days?|hours?|hrs?|tests?|scans?|procedures?|units?|nos?\.?)\b",
    re.IGNORECASE,
)

_QTY_ONLY_LINE_RE = re.compile(
    rf"^(?:qty|quantity|count)\s*[:=\-]?\s*\d+(?:\.\d+)?(?:\s*{_UNIT_WORD_PATTERN})?$|^\d+(?:\.\d+)?\s*{_UNIT_WORD_PATTERN}$",
    re.IGNORECASE,
)


def normalize_clinical_unit(unit: str | None) -> str | None:
    """Normalize clinical quantity units to singular canonical names."""
    if not unit:
        return None
    cleaned = re.sub(r"[^a-z]", "", unit.lower().strip())
    if not cleaned:
        return None
    return _UNIT_ALIASES.get(cleaned, cleaned)

_CONFLICT_PATTERNS = (
    ("cancelled", re.compile(r"\b(?:cancelled|canceled|aborted|withheld)\b", re.IGNORECASE)),
    ("not_performed", re.compile(r"\b(?:not\s+performed|not\s+done|not\s+administered|not\s+conducted|skipped)\b", re.IGNORECASE)),
    ("discontinued", re.compile(r"\b(?:discontinued|stopped|omitted)\b", re.IGNORECASE)),
    ("declined", re.compile(r"\b(?:declined|refused\s+by\s+patient|deferred)\b", re.IGNORECASE)),
    ("contraindicated", re.compile(r"\b(?:contraindicated|contra-indicated)\b", re.IGNORECASE)),
)

_TEST_KEYWORDS = {
    "cbc", "complete blood count", "hemogram", "lft", "liver function", "kft", "rft",
    "kidney function", "renal function", "mri", "ct", "scan", "x-ray", "xray", "radiograph",
    "ultrasound", "usg", "sonography", "ecg", "ekg", "echo", "echocardiogram",
    "hba1c", "crp", "esr", "d-dimer", "troponin", "culture", "biopsy", "panel", "profile",
    "assay", "blood glucose", "fasting", "lipid", "thyroid", "tsh", "urine", "pathology",
    "serology", "electrolytes", "coagulation", "pt", "inr", "bilirubin", "creatinine",
}

_MEDICINE_PREFIXES = (
    "tab", "tablet", "tablets", "cap", "capsule", "capsules", "inj", "injection",
    "syr", "syrup", "iv", "ointment", "drops", "neb", "nebulizer", "infusion",
)

_MEDICINE_KEYWORDS = {
    "paracetamol", "acetaminophen", "amoxicillin", "azithromycin", "ceftriaxone",
    "pantoprazole", "omeprazole", "metformin", "insulin", "heparin", "enoxaparin",
    "saline", "dextrose", "ringer", "antibiotic", "analgesic", "iv fluid", "ondansetron",
    "atorvastatin", "clopidogrel", "aspirin", "meropenem", "piperacillin", "amoxiclav",
}

_PROCEDURE_KEYWORDS = {
    "consultation", "opd", "ward", "room", "icu", "nicu", "surgery", "surgical",
    "operation", "procedure", "anesthesia", "anaesthesia", "endoscopy", "colonoscopy",
    "angioplasty", "angiography", "dialysis", "physiotherapy", "ventilation", "ventilator",
    "intubation", "catheterization", "dressing", "suturing", "nebulization", "transfusion",
    "debridement", "appendectomy", "laparoscopy", "biopsy procedure", "therapy",
}

_CLINICAL_REF_HINTS = (
    "diagnosis", "indication", "impression", "clinical note", "findings", "plan",
    "advice", "chief complaint", "history of present", "summary", "follow up", "provisional",
)

_SECTION_HINTS: dict[str, ClinicalEntityCategory] = {
    "laboratory": "test",
    "investigations": "test",
    "lab report": "test",
    "tests": "test",
    "rx": "medicine",
    "medications": "medicine",
    "prescription": "medicine",
    "medicines": "medicine",
    "drugs": "medicine",
    "procedures": "procedure",
    "operative": "procedure",
    "interventions": "procedure",
    "clinical": "clinical_reference",
    "diagnosis": "clinical_reference",
    "impression": "clinical_reference",
}


@dataclass
class ParsedClinicalEntity:
    category: ClinicalEntityCategory
    name: str
    normalized_name: str
    quantity: float | None
    unit: str | None
    date: str | None
    clinical_reference: str | None
    conflict_markers: list[str] = field(default_factory=list)
    page_number: int = 1
    line_excerpt: str = ""


@dataclass
class ParsedClinicalReference:
    page_number: int
    date: str | None
    summary: str


@dataclass
class ParsedClinicalDocument:
    entities: list[ParsedClinicalEntity] = field(default_factory=list)
    clinical_references: list[ParsedClinicalReference] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)


def sanitize_clinical_line(line: str) -> str | None:
    """Redact potential patient identifiers before storing or returning clinical text snippets."""
    cleaned = re.sub(r"\s+", " ", line).strip()
    if not cleaned:
        return None
    if _PII_PREFIX_RE.match(cleaned):
        return None
    cleaned = _PHONE_RE.sub("[REDACTED-CONTACT]", cleaned)
    cleaned = _EMAIL_RE.sub("[REDACTED-EMAIL]", cleaned)
    cleaned = _AADHAAR_RE.sub("[REDACTED-ID]", cleaned)
    return cleaned


def extract_safe_page_previews(pages: list[tuple[int, str]]) -> list[dict]:
    """Produce PII-scrubbed per-page text previews without fabricating missing content."""
    previews: list[dict] = []
    for page_num, page_text in pages:
        safe_lines: list[str] = []
        if page_text:
            for raw_line in page_text.splitlines():
                sanitized = sanitize_clinical_line(raw_line)
                if sanitized:
                    safe_lines.append(sanitized)
        joined = "\n".join(safe_lines).strip()
        previews.append(
            {
                "page_number": int(page_num),
                "safe_text": joined,
                "has_readable_text": bool(joined),
                "is_reconstructed_from_entities": False,
            }
        )
    return previews


def _extract_dates_from_text(text: str) -> list[str]:
    found: list[str] = []
    for pattern in _DATE_PATTERNS:
        for match in pattern.findall(text):
            val = match.strip()
            if val and val not in found:
                found.append(val)
    return found


def extract_quantity_and_unit(line: str) -> tuple[float | None, str | None]:
    """Extract numeric quantity and normalized unit without confusing drug dosage strength (e.g. 500mg)."""
    # 1. Match explicit 'qty / quantity / count / x N [unit]' phrases before dosage masking so explicit volume/weight qty works
    for pattern in _EXPLICIT_QTY_PATTERNS:
        match = pattern.search(line)
        if not match:
            continue
        try:
            qty_val = float(match.group(1))
        except (ValueError, IndexError):
            continue
        if qty_val <= 0:
            continue
        raw_unit = match.group(2) if len(match.groups()) >= 2 else None
        return qty_val, normalize_clinical_unit(raw_unit)

    # 2. Mask drug strength tokens (500mg, 10ml, 5g, 100mcg, 40iu) before scanning '<N> <unit>'
    dosage_masked = re.sub(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|l|iu)\b", " ", line, flags=re.IGNORECASE)
    match = _COUNT_UNIT_PATTERN.search(dosage_masked)
    if match:
        try:
            qty_val = float(match.group(1))
        except ValueError:
            return None, None
        if qty_val > 0:
            return qty_val, normalize_clinical_unit(match.group(2))
    return None, None


def infer_unit_from_name(name: str) -> str | None:
    """Infer an explicit unit keyword from a service/medicine name when count is separate (e.g. 'Paracetamol 500mg Tablets')."""
    if not name:
        return None
    matches = re.findall(
        r"\b(tablets?|tabs?|capsules?|caps?|vials?|ampoules?|amps?|bottles?|strips?|sachets?|"
        r"syringes?|packs?|kits?|sessions?|sittings?|days?|hours?|hrs?|tests?|scans?|procedures?)\b",
        name,
        flags=re.IGNORECASE,
    )
    if not matches:
        return None
    return normalize_clinical_unit(matches[-1])


def clean_clinical_item_name(raw_line: str) -> str:
    """Extract concise service/medicine/test name from a structured or semi-structured line."""
    # Prefer pipe/tab separated primary column if tabular
    text = raw_line.strip()
    if "|" in text:
        parts = [p.strip() for p in text.split("|") if p.strip()]
        if parts:
            text = parts[1] if len(parts) > 1 and re.fullmatch(r"\d+[\.)]?", parts[0]) else parts[0]

    # Strip leading numbering / bullets / prefixes like "Test:" or "Rx:"
    text = re.sub(r"^(?:[-*•]+|\d{1,3}[\.)]\s*)", "", text).strip()
    text = re.sub(
        r"^(?:test|investigation|medicine|drug|rx|medication|procedure|service|diagnosis|indication)\s*[:\-]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    # Strip trailing quantity / conflict parentheticals / price columns when cleanly separated
    text = re.sub(r"\s{2,}.*$", "", text).strip()
    text = re.sub(r"\s*[,;]\s*(?:qty|quantity|count|status|note|result)\b.*$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(
        rf"\s*[,;:\-–]?\s*\(?\s*(?:qty|quantity|count)\s*[:=\-]?\s*\d+(?:\.\d+)?(?:\s*{_UNIT_WORD_PATTERN})?\s*\)?.*$",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    text = re.sub(
        r"\s*[,;\-–]\s*\d+(?:\.\d+)?\s*(?:tablets?|tabs?|capsules?|caps?|vials?|ampoules?|amps?|bottles?|strips?|sachets?|syringes?|packs?|kits?|sessions?|sittings?|days?|tests?|scans?|units?|nos?\.?)\b.*$",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    text = re.sub(
        r"\s*\(\s*\d+(?:\.\d+)?\s*(?:tablets?|tabs?|capsules?|caps?|vials?|ampoules?|amps?|bottles?|strips?|sachets?|syringes?|packs?|kits?|sessions?|sittings?|days?|tests?|scans?|units?|nos?\.?)\s*\)\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    text = re.sub(r"\s*\((?:cancelled|canceled|not performed|discontinued|contraindicated|declined)[^)]*\)", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s*[-–:]\s*(?:cancelled|canceled|not performed|discontinued|contraindicated|declined)\b.*$", "", text, flags=re.IGNORECASE).strip()
    return text[:220].strip(" -:,;|(")


def _detect_conflict_markers(line: str) -> list[str]:
    markers: list[str] = []
    for label, pattern in _CONFLICT_PATTERNS:
        if pattern.search(line):
            markers.append(label)
    return markers


def _classify_line_category(
    line: str,
    document_type: EvidenceDocumentType,
    active_section: ClinicalEntityCategory | None,
) -> ClinicalEntityCategory | None:
    lower = line.lower()

    if any(lower.startswith(hint) for hint in _CLINICAL_REF_HINTS):
        return "clinical_reference"

    if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in _TEST_KEYWORDS):
        return "test"

    tokens = re.findall(r"[a-z]+", lower)
    if (tokens and tokens[0] in _MEDICINE_PREFIXES) or any(
        re.search(rf"\b{re.escape(kw)}\b", lower) for kw in _MEDICINE_KEYWORDS
    ) or re.search(r"\b\d+\s*(?:mg|mcg|ml)\b", lower):
        return "medicine"

    if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in _PROCEDURE_KEYWORDS):
        return "procedure"

    if active_section:
        return active_section

    if document_type == "laboratory_report":
        return "test"
    if document_type == "doctor_prescription":
        return "medicine"
    if document_type == "medical_procedure_record":
        return "procedure"
    return None


def parse_clinical_pages(
    pages: list[tuple[int, str]],
    document_type: EvidenceDocumentType,
) -> ParsedClinicalDocument:
    """Parse page-level text from a clinical document into structured non-PII entities."""
    parsed = ParsedClinicalDocument()
    seen_dates: set[str] = set()
    active_section: ClinicalEntityCategory | None = None

    for page_num, page_text in pages:
        if not page_text:
            continue

        page_dates = _extract_dates_from_text(page_text)
        for d in page_dates:
            if d not in seen_dates:
                seen_dates.add(d)
                parsed.dates.append(d)
        page_primary_date = page_dates[0] if page_dates else None

        for raw_line in page_text.splitlines():
            sanitized = sanitize_clinical_line(raw_line)
            if not sanitized:
                continue

            lower = sanitized.lower()

            # Detect standalone section headers (e.g. "Medications:" or "Investigations")
            matched_section: ClinicalEntityCategory | None = None
            has_colon_value = ":" in sanitized and not sanitized.rstrip().endswith(":")
            if not has_colon_value:
                for hint, sec_cat in _SECTION_HINTS.items():
                    if lower.startswith(hint) and len(sanitized) <= 45:
                        matched_section = sec_cat
                        break
            if matched_section and len(sanitized.split()) <= 5 and not re.search(r"\d", sanitized):
                active_section = matched_section
                continue

            # Skip generic header/footer boilerplate
            if re.match(
                r"^(?:page\s+\d+|hospital\s+name|bill\s+number|date\s*:|description\b|item\b|authorized\s+signatory)",
                lower,
            ):
                continue

            category = _classify_line_category(sanitized, document_type, active_section)
            if category is None:
                continue

            line_dates = _extract_dates_from_text(sanitized)
            eff_date = line_dates[0] if line_dates else page_primary_date
            conflicts = _detect_conflict_markers(sanitized)

            if category == "clinical_reference":
                parsed.clinical_references.append(
                    ParsedClinicalReference(
                        page_number=page_num,
                        date=eff_date,
                        summary=sanitized[:320],
                    )
                )
                continue

            # Attach standalone continuation quantity lines (e.g. "Quantity: 5 tablets") to the immediately preceding entity on this page
            if _QTY_ONLY_LINE_RE.match(sanitized) and parsed.entities and parsed.entities[-1].page_number == page_num:
                cont_qty, cont_unit = extract_quantity_and_unit(sanitized)
                if cont_qty is not None and parsed.entities[-1].quantity is None:
                    parsed.entities[-1].quantity = cont_qty
                    parsed.entities[-1].unit = cont_unit or parsed.entities[-1].unit
                    if eff_date and parsed.entities[-1].date is None:
                        parsed.entities[-1].date = eff_date
                    parsed.entities[-1].line_excerpt = f"{parsed.entities[-1].line_excerpt} | {sanitized}"[:260]
                continue

            clean_name = clean_clinical_item_name(sanitized)
            if len(clean_name) < 2:
                continue
            norm_name = normalize_service_name(clean_name)
            if not norm_name:
                continue

            qty, unit = extract_quantity_and_unit(sanitized)
            if unit is None:
                unit = infer_unit_from_name(clean_name)
            ref_note = None
            if conflicts:
                ref_note = f"Conflict cue detected: {', '.join(conflicts)}"
            elif len(sanitized) > len(clean_name) + 3:
                ref_note = sanitized[:240]

            parsed.entities.append(
                ParsedClinicalEntity(
                    category=category,
                    name=clean_name,
                    normalized_name=norm_name,
                    quantity=qty,
                    unit=unit,
                    date=eff_date,
                    clinical_reference=ref_note,
                    conflict_markers=conflicts,
                    page_number=page_num,
                    line_excerpt=sanitized[:260],
                )
            )

    return parsed
