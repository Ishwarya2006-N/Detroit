"""Deterministic parser for extracting structured fields from hospital bill text.

Privacy note: Functions in this module operate strictly in-memory on text strings
and must never log or persist patient or billing contents.
"""

import re
from dataclasses import dataclass, field


_HOSPITAL_KEYWORDS = (
    "hospital",
    "medical center",
    "medical centre",
    "clinic",
    "healthcare",
    "health care",
    "infirmary",
    "memorial",
    "surgical",
    "diagnostics",
    "health system",
    "care center",
    "care centre",
    "multispecialty",
    "multi-specialty",
    "polyclinic",
)

_LABELED_HOSPITAL_RE = re.compile(
    r"^(?:Hospital|Medical\s+Center|Clinic|Facility|Provider)\s*(?:Name)?\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)

_BILL_NUMBER_RE = re.compile(
    r"(?:Bill|Invoice|Receipt|Statement|Claim)\s*(?:No\.?|Number|#)\s*[:#\-]?\s*([A-Za-z0-9][A-Za-z0-9\-\/]{1,31})",
    re.IGNORECASE,
)

_LABELED_DATE_RE = re.compile(
    r"(?:Bill|Invoice|Statement|Issue|Service|Discharge)\s*Date\s*[:\-]?\s*([A-Za-z0-9,\-\/ ]{6,26})",
    re.IGNORECASE,
)

_GENERIC_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*,?\s+\d{2,4}|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{2,4})\b",
    re.IGNORECASE,
)

_CURRENCY_PREFIX = r"(?:[$₹€£]|USD|INR|CAD|AUD|EUR|GBP|Rs\.?)?"
_CURRENCY_SUFFIX = r"(?:\s*(?:USD|INR|CAD|AUD|EUR|GBP|Rs\.?))?"
_NUM_PATTERN = r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
_AMOUNT_TOKEN_RE = re.compile(rf"^{_CURRENCY_PREFIX}\s*{_NUM_PATTERN}{_CURRENCY_SUFFIX}$", re.IGNORECASE)

_STRONG_TOTAL_LABELS = (
    r"Grand\s+Total",
    r"Total\s+Amount",
    r"Net\s+Payable",
    r"Net\s+Amount",
    r"Amount\s+Payable",
    r"Total\s+Payable",
    r"Total\s+Bill",
    r"Bill\s+Total",
    r"Balance\s+Due",
    r"Amount\s+Due",
    r"Total\s+Due",
    r"Total\s+Charges",
    r"Final\s+Total",
    r"Final\s+Amount",
)

_STRONG_TOTAL_RE = re.compile(
    rf"(?:{'|'.join(_STRONG_TOTAL_LABELS)})\s*(?:\([^)]{{1,24}}\))?\s*[:\-]?\s*"
    rf"{_CURRENCY_PREFIX}\s*{_NUM_PATTERN}{_CURRENCY_SUFFIX}\s*$",
    re.IGNORECASE,
)

_STRONG_TOTAL_LABEL_ONLY_RE = re.compile(
    rf"^(?:{'|'.join(_STRONG_TOTAL_LABELS)})\s*(?:\([^)]{{1,24}}\))?\s*[:\-]?\s*$",
    re.IGNORECASE,
)

_GENERIC_TOTAL_RE = re.compile(
    rf"^(?:Total)\s*(?:\([^)]{{1,24}}\))?\s*[:\-]?\s*{_CURRENCY_PREFIX}\s*{_NUM_PATTERN}{_CURRENCY_SUFFIX}\s*$",
    re.IGNORECASE,
)

_GENERIC_TOTAL_LABEL_ONLY_RE = re.compile(
    r"^(?:Total)\s*(?:\([^)]{{1,24}}\))?\s*[:\-]?\s*$",
    re.IGNORECASE,
)

_SUMMARY_OR_META_LINE_RE = re.compile(
    r"^(?:"
    r"sub[\s-]*total|grand\s+total|total\s+amount|total\s+bill|bill\s+total|"
    r"total\s+charges|total\s+due|total\s+payable|net\s+payable|net\s+amount|"
    r"amount\s+due|amount\s+payable|balance\s+due|final\s+total|final\s+amount|"
    r"total\s*(?:\([^)]*\))?\s*[:\-]|total\s+(?:[$₹€£]|usd|inr|rs\.?)?\s*[0-9]|"
    r"tax\b|gst\b|cgst\b|sgst\b|igst\b|vat\b|discount\b|savings\b|"
    r"insurance\s+paid|plan\s+paid|co[\s-]*pay\b|deductible\b|patient\s+responsibility|"
    r"bill\s*(?:no\.?|number|#|date)|invoice\s*(?:no\.?|number|#|date)|"
    r"statement\s*(?:no\.?|number|date)|receipt\s*(?:no\.?|number|#)|"
    r"date\s+of\s+service|discharge\s+date|admission\s+date|"
    r"patient\s*(?:name|id|info)|uhid\b|mrn\b|page\s+\d+\b|"
    r"phone\b|tel\b|email\b|address\b|thank\s+you\b"
    r")",
    re.IGNORECASE,
)

_TABLE_HEADER_TERMS = (
    "description",
    "service name",
    "medicine",
    "medication",
    "particulars",
    "item name",
    "item description",
    "procedure",
    "charge description",
    "qty",
    "quantity",
    "unit price",
    "unit cost",
    "rate",
    "amount",
    "line total",
    "total",
)

_QTY_UNIT_WORDS = (
    r"(?:pcs?|pieces?|tabs?|tablets?|caps?|capsules?|vials?|amps?|ampoules?|"
    r"bottles?|units?|days?|hrs?|hours?|sessions?|tests?|packs?|boxes?|strips?|nos?\.?|ea)"
)

_SEP = r"(?:\s+|\s*[|xX*@=]\s*)"
_QTY_PATTERN = rf"(?P<qty>[0-9]+(?:\.[0-9]+)?)(?:\s*{_QTY_UNIT_WORDS})?"
_UNIT_PATTERN = rf"{_CURRENCY_PREFIX}\s*(?P<unit>[0-9][0-9,]*(?:\.[0-9]{{1,2}})?)"
_TOTAL_PATTERN = rf"{_CURRENCY_PREFIX}\s*(?P<total>[0-9][0-9,]*(?:\.[0-9]{{1,2}})?)"

# Leading optional serial number like "1." / "01)" / "1  "
_LEADING_SERIAL_RE = re.compile(r"^(?:\d{1,3}[\.\)]\s+|\d{1,3}\s{2,})")

# Format A: "<service>  <qty [unit]>  <unit_price>  <total>"
_ROW_THREE_COL_RE = re.compile(
    rf"^(?P<name>.+?)\s+(?:[|]\s*)?{_QTY_PATTERN}{_SEP}{_UNIT_PATTERN}{_SEP}{_TOTAL_PATTERN}\s*$",
    re.IGNORECASE,
)

# Format B: "<service>  <qty> x <unit_price> = <total>"
_ROW_MULT_RE = re.compile(
    rf"^(?P<name>.+?)\s+{_QTY_PATTERN}\s*[xX*]\s*{_UNIT_PATTERN}\s*=?\s+{_TOTAL_PATTERN}\s*$",
    re.IGNORECASE,
)

# Format C: "<service>  <total_amount>" (single trailing amount when qty/unit price are absent)
_ROW_ONE_AMOUNT_RE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9\s\-\/\(\)\.,&+%#:]+?)\s{{2,}}{_TOTAL_PATTERN}\s*$",
    re.IGNORECASE,
)


@dataclass
class ParsedLineItem:
    """Parsed line item structure."""

    item_id: str
    service_name: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    total_amount: float | None = None
    unreadable_fields: list[str] = field(default_factory=list)


@dataclass
class ParsedBillData:
    """Complete parsed bill header, items, and missing-field metadata."""

    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_amount: float | None = None
    line_items: list[ParsedLineItem] = field(default_factory=list)
    unreadable_fields: list[str] = field(default_factory=list)


def _to_float(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = raw.replace(",", "").strip()
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def _parse_amount_only(line: str) -> float | None:
    match = _AMOUNT_TOKEN_RE.match(line.strip())
    if match:
        return _to_float(match.group(1))
    return None


def _extract_hospital_name(lines: list[str]) -> str | None:
    for line in lines[:14]:
        for segment in re.split(r"\s{2,}|\s*\|\s*", line):
            segment = segment.strip()
            labeled = _LABELED_HOSPITAL_RE.match(segment)
            if labeled:
                candidate = labeled.group(1).strip(" :-")
                if len(candidate) >= 3:
                    return candidate

    for line in lines[:12]:
        for segment in re.split(r"\s{2,}|\s*\|\s*", line):
            segment = segment.strip()
            lower = segment.lower()
            if any(skip in lower for skip in ("bill", "invoice", "receipt", "statement", "patient")):
                continue
            if any(keyword in lower for keyword in _HOSPITAL_KEYWORDS):
                if 3 <= len(segment) <= 100:
                    return segment
    return None


def _extract_bill_number(text: str) -> str | None:
    match = _BILL_NUMBER_RE.search(text)
    if match:
        value = match.group(1).strip(" .:-")
        if value.lower() not in {"no", "number", "date"}:
            return value
    return None


def _extract_bill_date(text: str) -> str | None:
    labeled = _LABELED_DATE_RE.search(text)
    if labeled:
        date_match = _GENERIC_DATE_RE.search(labeled.group(1))
        if date_match:
            return date_match.group(0).strip()
        candidate = labeled.group(1).strip(" .:-")
        if 6 <= len(candidate) <= 22:
            return candidate

    generic = _GENERIC_DATE_RE.search(text)
    if generic:
        return generic.group(0).strip()
    return None


def _extract_bill_total(lines: list[str]) -> float | None:
    # Pass 1: Strong total labels on full line, pipe/column segment, or split across two lines (bottom-up)
    for idx in range(len(lines) - 1, -1, -1):
        line = lines[idx]
        collapsed = re.sub(r"\s{2,}|\s*\|\s*", " ", line).strip()
        full_match = _STRONG_TOTAL_RE.search(collapsed)
        if full_match:
            return _to_float(full_match.group(1))

        for segment in reversed(re.split(r"\s{2,}|\s*\|\s*", line)):
            match = _STRONG_TOTAL_RE.search(segment.strip())
            if match:
                return _to_float(match.group(1))

        if _STRONG_TOTAL_LABEL_ONLY_RE.match(line) and idx + 1 < len(lines):
            next_val = _parse_amount_only(lines[idx + 1])
            if next_val is not None:
                return next_val

    # Pass 2: Standalone "Total: $..." or "Total  $..." or "Total\n$..." near the bottom
    for idx in range(len(lines) - 1, -1, -1):
        line = lines[idx]
        collapsed = re.sub(r"\s{2,}|\s*\|\s*", " ", line).strip()
        match = _GENERIC_TOTAL_RE.match(collapsed)
        if match:
            return _to_float(match.group(1))

        if _GENERIC_TOTAL_LABEL_ONLY_RE.match(line) and idx + 1 < len(lines):
            next_val = _parse_amount_only(lines[idx + 1])
            if next_val is not None:
                return next_val

    return None


_SINGLE_HEADER_WORD_RE = re.compile(
    r"^(?:#|s\.?\s*no\.?|sr\.?\s*no\.?|description|item(?:\s+description|\s+name)?|"
    r"service(?:\s+name)?|medicine|medication|particulars|procedure|"
    r"qty|quantity|unit\s+price|unit\s+cost|rate|price|amount|line\s+total|total)$",
    re.IGNORECASE,
)


def _is_table_header_line(line: str) -> bool:
    stripped = line.strip()
    if _SINGLE_HEADER_WORD_RE.match(stripped):
        return True
    lower = stripped.lower()
    hits = sum(1 for term in _TABLE_HEADER_TERMS if re.search(rf"\b{re.escape(term)}\b", lower))
    return hits >= 2


def _is_skippable_line(line: str) -> bool:
    stripped = line.strip()
    if len(stripped) < 3:
        return True
    if _is_table_header_line(stripped):
        return True
    return bool(_SUMMARY_OR_META_LINE_RE.match(stripped))


def _normalize_row_line(line: str) -> str:
    if "|" in line:
        parts = [part.strip() for part in line.split("|") if part.strip()]
        return "  ".join(parts)
    if "\t" in line:
        parts = [part.strip() for part in line.split("\t") if part.strip()]
        return "  ".join(parts)
    return line.strip()


def _clean_item_name(raw_name: str) -> str:
    cleaned = _LEADING_SERIAL_RE.sub("", raw_name).strip(" -|:")
    return re.sub(r"\s{2,}", " ", cleaned)


def _extract_stacked_items(lines: list[str], start_idx: int) -> list[ParsedLineItem]:
    """Fallback for PDF/OCR outputs where each table cell sits on its own newline."""
    items: list[ParsedLineItem] = []
    idx = start_idx

    while idx < len(lines):
        line = lines[idx].strip()
        if _SUMMARY_OR_META_LINE_RE.match(line):
            break
        if _is_table_header_line(line) or _parse_amount_only(line) is not None:
            idx += 1
            continue

        # Check 4-line stacked cell pattern: <name> / <qty> / <unit_price> / <total_amount>
        if idx + 3 < len(lines):
            qty = _parse_amount_only(re.sub(rf"\s*{_QTY_UNIT_WORDS}$", "", lines[idx + 1].strip(), flags=re.I))
            unit = _parse_amount_only(lines[idx + 2])
            total = _parse_amount_only(lines[idx + 3])
            name = _clean_item_name(line)
            if (
                name
                and not _is_skippable_line(name)
                and qty is not None
                and qty <= 10000
                and unit is not None
                and total is not None
            ):
                items.append(
                    ParsedLineItem(
                        item_id=f"item-{len(items) + 1}",
                        service_name=name,
                        quantity=qty,
                        unit_price=unit,
                        total_amount=total,
                        unreadable_fields=[],
                    )
                )
                idx += 4
                continue

        idx += 1

    return items


def _extract_line_items(lines: list[str]) -> list[ParsedLineItem]:
    items: list[ParsedLineItem] = []
    first_header_idx: int | None = None

    for idx, raw_line in enumerate(lines):
        line = _normalize_row_line(raw_line)
        if first_header_idx is None and _is_table_header_line(line):
            first_header_idx = idx
            continue
        if _is_skippable_line(line):
            continue

        matched_item: ParsedLineItem | None = None
        row_index = len(items) + 1

        for pattern in (_ROW_MULT_RE, _ROW_THREE_COL_RE):
            match = pattern.match(line)
            if match:
                name = _clean_item_name(match.group("name"))
                qty = _to_float(match.group("qty"))
                unit = _to_float(match.group("unit"))
                total = _to_float(match.group("total"))
                if name and not _is_skippable_line(name) and qty is not None and qty <= 10000:
                    unreadable = []
                    if unit is None:
                        unreadable.append("unit_price")
                    if total is None:
                        unreadable.append("total_amount")
                    matched_item = ParsedLineItem(
                        item_id=f"item-{row_index}",
                        service_name=name,
                        quantity=qty,
                        unit_price=unit,
                        total_amount=total,
                        unreadable_fields=unreadable,
                    )
                break

        if matched_item is None:
            one_amt = _ROW_ONE_AMOUNT_RE.match(line)
            if one_amt:
                name = _clean_item_name(one_amt.group("name"))
                total = _to_float(one_amt.group("total"))
                if name and not _is_skippable_line(name) and total is not None:
                    matched_item = ParsedLineItem(
                        item_id=f"item-{row_index}",
                        service_name=name,
                        quantity=None,
                        unit_price=None,
                        total_amount=total,
                        unreadable_fields=["quantity", "unit_price"],
                    )

        if matched_item is not None:
            items.append(matched_item)

    if not items:
        return _extract_stacked_items(lines, (first_header_idx + 1) if first_header_idx is not None else 0)

    return items


def parse_bill_text(raw_text: str) -> ParsedBillData:
    """Parse extracted bill text into structured header and line-item fields.

    Missing or ambiguous fields are left as None and recorded in unreadable_fields.
    """
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not lines:
        return ParsedBillData(
            unreadable_fields=[
                "hospital_name",
                "bill_number",
                "bill_date",
                "line_items",
                "total_amount",
            ]
        )

    hospital_name = _extract_hospital_name(lines)
    bill_number = _extract_bill_number(raw_text)
    bill_date = _extract_bill_date(raw_text)
    total_amount = _extract_bill_total(lines)
    line_items = _extract_line_items(lines)

    unreadable_fields: list[str] = []
    if not hospital_name:
        unreadable_fields.append("hospital_name")
    if not bill_number:
        unreadable_fields.append("bill_number")
    if not bill_date:
        unreadable_fields.append("bill_date")
    if not line_items:
        unreadable_fields.append("line_items")
    if total_amount is None:
        unreadable_fields.append("total_amount")

    return ParsedBillData(
        hospital_name=hospital_name,
        bill_number=bill_number,
        bill_date=bill_date,
        total_amount=total_amount,
        line_items=line_items,
        unreadable_fields=unreadable_fields,
    )
