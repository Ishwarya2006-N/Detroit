"""Service layer for Innovation 1: Clinical Evidence Matching, NetworkX Graph & Persistence.

Privacy & safety rules:
- Never log or store patient PII.
- Never invent clinical facts when OCR fails or fields are absent.
- Missing documentation never proves a service was not performed or medically unnecessary.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import re
from uuid import uuid4

import networkx as nx
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_session_factory, init_db
from app.models.audit import AuditedBill
from app.models.evidence import (
    AuditedBillLineItem,
    ClinicalEvidenceDocument,
    EvidenceGraphEdge,
    EvidenceGraphNode,
    EvidenceVerificationResult,
)
from app.schemas.audit import AuditFindingSchema, AuditLineItemInputSchema
from app.schemas.evidence import (
    ClinicalDocumentPreviewResponseSchema,
    ClinicalDocumentResponseSchema,
    ClinicalReferenceNoteSchema,
    DocumentPagePreviewSchema,
    EvidenceAnalyzeRequestSchema,
    EvidenceClassification,
    EvidenceDocumentType,
    EvidenceGraphEdgeSchema,
    EvidenceGraphMetricsSchema,
    EvidenceGraphNodeSchema,
    EvidenceGraphResponseSchema,
    EvidenceResultsResponseSchema,
    EvidenceReviewRequestSchema,
    EvidenceSourceMatchSchema,
    EvidenceSummaryCountsSchema,
    EvidenceVerificationItemSchema,
    ExtractedClinicalEntitySchema,
    MissingDocumentAlertSchema,
)
from app.services.audit_service import normalize_service_name
from app.services.clinical_extractor import (
    clean_clinical_item_name,
    extract_quantity_and_unit,
    extract_safe_page_previews,
    infer_unit_from_name,
    normalize_clinical_unit,
    parse_clinical_pages,
    sanitize_clinical_line,
)
from app.services.extraction_service import extract_document_pages_in_memory, get_ocr_status

_DISCLAIMER = (
    "Clinical Evidence Intelligence Graph compares uploaded clinical documents against billed hospital items "
    "to assist human pre-payment review. Missing supporting documentation never proves a service was not performed "
    "or was medically unnecessary."
)

_STOPWORDS = {
    "test", "scan", "profile", "panel", "assay", "tab", "cap", "inj", "iv", "sol",
    "charge", "charges", "fee", "care", "service", "procedure", "unit", "units",
    "the", "and", "for", "with", "per", "day", "days",
}

_SYNONYM_GROUPS: tuple[set[str], ...] = (
    {"cbc", "complete blood count", "hemogram"},
    {"lft", "liver function test", "liver function"},
    {"kft", "rft", "kidney function", "renal function"},
    {"mri brain", "brain mri", "mri brain scan"},
    {"chest x ray", "x ray chest", "radiograph chest", "chest xray"},
    {"ultrasound", "sonography", "usg", "usg abdomen"},
    {"ecg", "ekg", "electrocardiogram"},
    {"echo", "echocardiogram", "2d echo"},
    {"paracetamol", "acetaminophen"},
    {"general medicine consultation", "physician consultation", "doctor consultation", "opd consultation"},
)


def _to_utc_iso(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _content_tokens(normalized: str) -> set[str]:
    return {t for t in normalized.split() if len(t) >= 2 and t not in _STOPWORDS}


def _synonym_group_index(normalized: str) -> int | None:
    for idx, group in enumerate(_SYNONYM_GROUPS):
        if any(phrase in normalized or normalized in phrase for phrase in group):
            return idx
    return None


def _doc_row_to_schema(doc: ClinicalEvidenceDocument) -> ClinicalDocumentResponseSchema:
    entities = [ExtractedClinicalEntitySchema(**item) for item in (doc.extracted_entities_json or [])]
    tests = [e for e in entities if e.category == "test"]
    medicines = [e for e in entities if e.category == "medicine"]
    procedures = [e for e in entities if e.category == "procedure"]
    refs = [ClinicalReferenceNoteSchema(**ref) for ref in (doc.clinical_references_json or [])]

    dates: list[str] = []
    quantities: list[dict] = []
    for ent in entities:
        if ent.date and ent.date not in dates:
            dates.append(ent.date)
        if ent.quantity is not None:
            quantities.append(
                {
                    "entity_id": ent.entity_id,
                    "name": ent.name,
                    "quantity": ent.quantity,
                    "unit": ent.unit,
                    "page_number": ent.page_number,
                }
            )
    for ref in refs:
        if ref.date and ref.date not in dates:
            dates.append(ref.date)

    status_msg_map = {
        "extracted": f"Extracted {len(entities)} clinical entity item(s) across {doc.page_count} page(s).",
        "partial": f"Partial extraction across {doc.page_count} page(s); verify any missing clinical details manually.",
        "manual_text": f"Parsed {len(entities)} clinical entity item(s) from manual text entry.",
        "ocr_unavailable": "Automatic OCR was unavailable for scanned/image content; use manual clinical text entry.",
        "failed": "No readable clinical entities were detected; review warnings or enter text manually.",
    }
    msg = status_msg_map.get(doc.extraction_status, "Clinical document processed.")

    if doc.safe_pages_json is not None:
        pages_out = [DocumentPagePreviewSchema(**p) for p in doc.safe_pages_json]
    else:
        # Backward-compatible reconstruction for pre-0003 rows without inventing missing text
        lines_by_page: dict[int, list[str]] = defaultdict(list)
        for r in refs:
            if r.summary:
                lines_by_page[r.page_number].append(r.summary)
        for e in entities:
            excerpt = e.line_excerpt or e.name
            if excerpt and excerpt not in lines_by_page[e.page_number]:
                lines_by_page[e.page_number].append(excerpt)
        total_pages = max(1, int(doc.page_count or 1))
        pages_out = []
        for pno in range(1, total_pages + 1):
            joined = "\n".join(lines_by_page.get(pno, [])).strip()
            pages_out.append(
                DocumentPagePreviewSchema(
                    page_number=pno,
                    safe_text=joined,
                    has_readable_text=bool(joined),
                    is_reconstructed_from_entities=bool(joined),
                )
            )

    return ClinicalDocumentResponseSchema(
        document_id=doc.document_id,
        bill_id=doc.bill_reference,
        document_type=doc.document_type,  # type: ignore[arg-type]
        file_name=doc.file_name,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        extraction_status=doc.extraction_status,
        extraction_method=doc.extraction_method,
        ocr_available=doc.ocr_available,
        extraction_message=msg,
        tests=tests,
        medicines=medicines,
        procedures=procedures,
        dates=dates,
        quantities=quantities,
        clinical_references=refs,
        pages=pages_out,
        warnings=list(doc.warnings_json or []),
        created_at=_to_utc_iso(doc.created_at),
    )


async def upload_and_extract_clinical_document(
    document_type: EvidenceDocumentType,
    bill_id: str | None = None,
    file: UploadFile | None = None,
    manual_text: str | None = None,
    db: Session | None = None,
) -> ClinicalDocumentResponseSchema:
    """Validate and extract structured non-PII clinical information from a document or manual text."""
    if file is None and not (manual_text and manual_text.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either a document file (PDF, PNG, JPG, JPEG) or manual clinical text.",
        )

    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        bill_ref = (bill_id or "").strip() or f"BILL-{uuid4().hex[:8].upper()}"
        audited_bill = session.scalar(select(AuditedBill).where(AuditedBill.audit_id == bill_ref))

        warnings: list[str] = []
        pages: list[tuple[int, str]] = []

        if file is not None:
            extracted = await extract_document_pages_in_memory(file)
            file_name = extracted.file_name
            file_type = extracted.file_type
            file_size = extracted.file_size_bytes
            page_count = extracted.page_count
            method = extracted.method
            ocr_available = extracted.ocr_available
            pages.extend(extracted.pages)
            warnings.extend(extracted.warnings)

            if manual_text and manual_text.strip():
                pages.append((page_count + 1, manual_text.strip()))
                method = f"{method}+manual_text" if method != "manual_fallback" else "manual_text"
        else:
            ocr_status = get_ocr_status()
            file_name = f"manual_{document_type}.txt"
            file_type = "manual_text"
            clean_manual = (manual_text or "").strip()
            file_size = len(clean_manual.encode("utf-8"))
            page_count = 1
            method = "manual_text"
            ocr_available = ocr_status.ocr_available
            pages = [(1, clean_manual)]

        parsed = parse_clinical_pages(pages, document_type)
        doc_id = f"DOC-{uuid4().hex[:8].upper()}"

        entities_payload = [
            ExtractedClinicalEntitySchema(
                entity_id=f"{doc_id}-E{idx + 1}",
                category=ent.category,
                name=ent.name,
                normalized_name=ent.normalized_name,
                quantity=ent.quantity,
                unit=ent.unit,
                date=ent.date,
                clinical_reference=ent.clinical_reference,
                conflict_markers=ent.conflict_markers,
                source_document_id=doc_id,
                source_document_name=file_name,
                document_type=document_type,
                page_number=ent.page_number,
                line_excerpt=ent.line_excerpt,
            ).model_dump()
            for idx, ent in enumerate(parsed.entities)
        ]

        refs_payload = [
            ClinicalReferenceNoteSchema(
                reference_id=f"{doc_id}-R{idx + 1}",
                document_id=doc_id,
                document_name=file_name,
                document_type=document_type,
                page_number=ref.page_number,
                date=ref.date,
                summary=ref.summary,
            ).model_dump()
            for idx, ref in enumerate(parsed.clinical_references)
        ]

        if file is not None and method == "manual_fallback" and not ocr_available and not (manual_text and manual_text.strip()):
            extraction_status = "ocr_unavailable"
        elif file_type == "manual_text" and entities_payload:
            extraction_status = "manual_text"
        elif not entities_payload and not refs_payload:
            extraction_status = "failed"
            warnings.append("No structured clinical tests, medicines, or procedures could be identified.")
        elif parsed.entities and any(e.quantity is None for e in parsed.entities) and any(e.date is None for e in parsed.entities):
            extraction_status = "partial"
        else:
            extraction_status = "extracted"

        if sanitize_clinical_line(file_name) is None:
            file_name = f"{document_type}.{file_type}"

        safe_pages_payload = extract_safe_page_previews(pages)

        doc_row = ClinicalEvidenceDocument(
            document_id=doc_id,
            audited_bill_id=audited_bill.id if audited_bill else None,
            bill_reference=bill_ref,
            document_type=document_type,
            file_name=file_name,
            file_type=file_type,
            file_size_bytes=file_size,
            page_count=page_count,
            extraction_status=extraction_status,
            extraction_method=method,
            ocr_available=ocr_available,
            extracted_entities_json=entities_payload,
            clinical_references_json=refs_payload,
            safe_pages_json=safe_pages_payload,
            warnings_json=warnings,
        )
        session.add(doc_row)
        session.commit()
        session.refresh(doc_row)

        return _doc_row_to_schema(doc_row)
    finally:
        if owns_session:
            session.close()


_METRIC_CONVERSIONS: dict[str, tuple[str, float]] = {
    "ml": ("ml", 1.0),
    "l": ("ml", 1000.0),
    "mcg": ("mg", 0.001),
    "mg": ("mg", 1.0),
    "g": ("mg", 1000.0),
}

_DISCRETE_COUNT_UNITS = {
    "tablet", "capsule", "vial", "ampoule", "bottle", "strip", "sachet",
    "syringe", "pack", "kit", "session", "day", "hour", "test", "scan",
    "procedure", "unit",
}

_DOC_TYPE_HUMAN_LABELS = {
    "hospital_bill": "Hospital Bill",
    "doctor_prescription": "Doctor Prescription",
    "laboratory_report": "Laboratory Report",
    "discharge_summary": "Discharge Summary",
    "medical_procedure_record": "Medical Procedure Record",
}


def _evaluate_unit_compatibility(
    billed_qty: float,
    billed_unit: str | None,
    doc_qty: float,
    doc_unit: str | None,
) -> tuple[str, float, float, str | None]:
    """Compare units carefully; convert exact metric pairs and reject incompatible units.

    Returns (status, norm_billed_qty, norm_doc_qty, comparable_unit_label) where status is
    'compatible' or 'incompatible'.
    """
    u_b = normalize_clinical_unit(billed_unit)
    u_d = normalize_clinical_unit(doc_unit)

    if u_b in _METRIC_CONVERSIONS and u_d in _METRIC_CONVERSIONS:
        base_b, mult_b = _METRIC_CONVERSIONS[u_b]
        base_d, mult_d = _METRIC_CONVERSIONS[u_d]
        if base_b != base_d:
            return "incompatible", billed_qty, doc_qty, None
        return "compatible", round(billed_qty * mult_b, 4), round(doc_qty * mult_d, 4), base_b

    if u_b in _METRIC_CONVERSIONS or u_d in _METRIC_CONVERSIONS:
        # Never compare e.g. '100 ml' against '1 bottle' or '1 unit' without pack-size knowledge
        return "incompatible", billed_qty, doc_qty, None

    if u_b in {None, "unit"} and u_d in {None, "unit"}:
        return "compatible", billed_qty, doc_qty, "unit(s)"

    if u_b in {None, "unit"} and u_d in _DISCRETE_COUNT_UNITS:
        return "compatible", billed_qty, doc_qty, f"{u_d}(s)"

    if u_d in {None, "unit"} and u_b in _DISCRETE_COUNT_UNITS:
        return "compatible", billed_qty, doc_qty, f"{u_b}(s)"

    if u_b == u_d and u_b is not None:
        return "compatible", billed_qty, doc_qty, f"{u_b}(s)"

    return "incompatible", billed_qty, doc_qty, None


def _format_qty_with_unit(qty: float, unit: str | None, fallback_unit: str | None = None) -> str:
    eff = normalize_clinical_unit(unit) or normalize_clinical_unit(fallback_unit)
    if eff == "unit" or not eff:
        return f"{qty:g} unit(s)"
    if eff in {"ml", "l", "mg", "mcg", "g"}:
        return f"{qty:g} {eff}"
    return f"{qty:g} {eff}(s)"


def _normalize_bill_item_name(service_name: str) -> str:
    cleaned = clean_clinical_item_name(service_name)
    return normalize_service_name(cleaned or service_name)


def _match_entity_to_bill_item(
    bill_norm: str,
    entity_norm: str,
) -> str | None:
    """Return 'exact', 'synonym', 'partial', or None without inventing weak matches."""
    if not bill_norm or not entity_norm:
        return None
    if bill_norm == entity_norm:
        return "exact"

    bill_tokens = _content_tokens(bill_norm)
    ent_tokens = _content_tokens(entity_norm)
    if bill_tokens and bill_tokens == ent_tokens:
        return "exact"

    bill_grp = _synonym_group_index(bill_norm)
    ent_grp = _synonym_group_index(entity_norm)
    if bill_grp is not None and bill_grp == ent_grp:
        return "synonym"

    if bill_norm in entity_norm or entity_norm in bill_norm:
        if min(len(bill_norm), len(entity_norm)) >= 4:
            return "synonym"

    if bill_tokens and ent_tokens:
        overlap = bill_tokens & ent_tokens
        if overlap:
            # Avoid weak single-word matches unless at least half of smaller token set matches
            min_len = min(len(bill_tokens), len(ent_tokens))
            if len(overlap) >= 2 or (min_len == 1 and len(overlap) == 1):
                return "partial"

    return None


def _expected_doc_type_for_item(service_name: str) -> str | None:
    lower = service_name.lower()
    if any(k in lower for k in ("cbc", "x-ray", "xray", "mri", "ct", "scan", "ultrasound", "usg", "lab", "blood", "panel", "test", "ecg", "echo", "culture", "biopsy")):
        return "laboratory_report"
    if any(k in lower for k in ("tab", "cap", "inj", "syrup", "paracetamol", "antibiotic", "saline", "medicine", "drug", "mg", "ml")):
        return "doctor_prescription"
    if any(k in lower for k in ("surgery", "operation", "procedure", "endoscopy", "angioplasty", "dialysis", "icu", "anesthesia", "physiotherapy", "ventilation")):
        return "medical_procedure_record"
    return None


def _build_missing_document_alerts(
    items: list[AuditLineItemInputSchema],
    documents: list[ClinicalEvidenceDocument],
) -> list[MissingDocumentAlertSchema]:
    uploaded_types = {doc.document_type for doc in documents}
    alerts: list[MissingDocumentAlertSchema] = []

    by_expected: dict[str, list[str]] = defaultdict(list)
    for item in items:
        expected = _expected_doc_type_for_item(item.service_name)
        if expected and expected not in uploaded_types:
            by_expected[expected].append(item.service_name)

    labels = {
        "laboratory_report": "Laboratory Reports",
        "doctor_prescription": "Doctor Prescriptions",
        "medical_procedure_record": "Medical Procedure Records",
    }

    for doc_type, item_names in by_expected.items():
        if doc_type == "medical_procedure_record" and "discharge_summary" in uploaded_types:
            continue
        alerts.append(
            MissingDocumentAlertSchema(
                alert_id=f"ALERT-{doc_type.upper()}",
                severity="warning",
                missing_document_type=doc_type,
                affected_items=list(dict.fromkeys(item_names)),
                message=(
                    f"No {labels.get(doc_type, doc_type)} were uploaded for {len(item_names)} billed item(s). "
                    "Missing documentation never proves a service was not performed or was medically unnecessary."
                ),
            )
        )

    if not documents and items:
        alerts.append(
            MissingDocumentAlertSchema(
                alert_id="ALERT-NO-SUPPORTING-DOCS",
                severity="info",
                missing_document_type="supporting_clinical_documents",
                affected_items=[i.service_name for i in items],
                message=(
                    "No clinical documents have been uploaded for this bill yet. Upload prescriptions, lab reports, "
                    "discharge summaries, or procedure records to verify charges. Missing documentation never proves non-performance."
                ),
            )
        )

    return alerts


def _assign_layered_coordinates(graph: nx.MultiDiGraph) -> dict[str, tuple[float, float]]:
    """Assign clean horizontal columns by node_type so React + SVG renders an uncluttered DAG."""
    x_map = {
        "document": 110.0,
        "clinical_evidence": 350.0,
        "test": 590.0,
        "medicine": 590.0,
        "procedure": 590.0,
        "bill_item": 850.0,
        "audit_finding": 1110.0,
    }
    columns: dict[float, list[str]] = defaultdict(list)
    for node_id, attrs in graph.nodes(data=True):
        col_x = x_map.get(attrs.get("node_type", "clinical_evidence"), 590.0)
        columns[col_x].append(node_id)

    coords: dict[str, tuple[float, float]] = {}
    for col_x, node_ids in columns.items():
        spacing = 104.0 if len(node_ids) <= 8 else max(72.0, 820.0 / max(1, len(node_ids)))
        start_y = 85.0
        for idx, nid in enumerate(node_ids):
            coords[nid] = (col_x, round(start_y + idx * spacing, 1))
    return coords


def _resolve_bill_context(
    request: EvidenceAnalyzeRequestSchema,
    session: Session,
    documents: list[ClinicalEvidenceDocument] | None = None,
) -> tuple[AuditedBill | None, list[AuditLineItemInputSchema], list[AuditFindingSchema]]:
    bill_ref = request.bill_id.strip()
    audited_bill = session.scalar(
        select(AuditedBill)
        .options(selectinload(AuditedBill.findings))
        .where(AuditedBill.audit_id == bill_ref)
    )

    line_items = list(request.line_items or [])
    if not line_items and audited_bill is not None:
        stored_items = session.scalars(
            select(AuditedBillLineItem)
            .where(AuditedBillLineItem.audited_bill_id == audited_bill.id)
            .order_by(AuditedBillLineItem.row_number)
        ).all()
        line_items = [
            AuditLineItemInputSchema(
                item_id=row.item_id,
                service_name=row.service_name,
                quantity=row.quantity,
                unit_price=row.unit_price,
                total_amount=row.total_amount,
            )
            for row in stored_items
        ]
        # Fallback for pre-Task-Innovation audits that only stored AuditFinding rows
        if not line_items and audited_bill.findings:
            seen_item_ids: set[str] = set()
            for f in audited_bill.findings:
                if f.item_id in seen_item_ids:
                    continue
                seen_item_ids.add(f.item_id)
                line_items.append(
                    AuditLineItemInputSchema(
                        item_id=f.item_id,
                        service_name=f.service_name,
                        quantity=None,
                        unit_price=None,
                        total_amount=f.original_amount,
                    )
                )

    findings = list(request.findings or [])
    if not findings and audited_bill is not None:
        for f in audited_bill.findings:
            findings.append(
                AuditFindingSchema(
                    finding_id=f.finding_id,
                    item_id=f.item_id,
                    row_numbers=list(f.row_numbers or []),
                    service_name=f.service_name,
                    issue_category=f.issue_category,  # type: ignore[arg-type]
                    severity=f.severity,  # type: ignore[arg-type]
                    explanation=f.explanation,
                    original_amount=f.original_amount,
                    potential_disputed_amount=f.potential_disputed_amount,
                    rule_id=f.rule_id,
                    rule_verification_status=f.rule_verification_status,  # type: ignore[arg-type]
                    rule_source_label=f.rule_source_label,
                )
            )

    if not line_items and documents:
        # Support Evidence Graph analysis directly from an uploaded Hospital Bill document if no audit run preceded it
        for doc in documents:
            if doc.document_type != "hospital_bill":
                continue
            for idx, raw_ent in enumerate(doc.extracted_entities_json or [], start=1):
                ent = ExtractedClinicalEntitySchema(**raw_ent)
                line_items.append(
                    AuditLineItemInputSchema(
                        item_id=ent.entity_id or f"hb-item-{idx}",
                        service_name=ent.name,
                        quantity=ent.quantity,
                        unit_price=None,
                        total_amount=None,
                    )
                )

    if not line_items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No hospital bill line items provided or stored for this bill_id.",
        )

    return audited_bill, line_items, findings


def analyze_evidence_for_bill(
    request: EvidenceAnalyzeRequestSchema,
    db: Session | None = None,
) -> EvidenceResultsResponseSchema:
    """Match uploaded clinical documents with bill line items and build the NetworkX evidence graph."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        bill_ref = request.bill_id.strip()

        doc_stmt = select(ClinicalEvidenceDocument).where(ClinicalEvidenceDocument.bill_reference == bill_ref)
        if request.document_ids:
            doc_stmt = select(ClinicalEvidenceDocument).where(
                (ClinicalEvidenceDocument.bill_reference == bill_ref)
                | (ClinicalEvidenceDocument.document_id.in_(request.document_ids))
            )
        documents = list(session.scalars(doc_stmt.order_by(ClinicalEvidenceDocument.created_at)).all())

        audited_bill, line_items, findings = _resolve_bill_context(request, session, documents=documents)

        # Ensure any selected document_ids are linked cleanly to this bill_reference & audited_bill
        for doc in documents:
            if audited_bill and doc.audited_bill_id is None:
                doc.audited_bill_id = audited_bill.id
            if doc.bill_reference != bill_ref and request.document_ids and doc.document_id in request.document_ids:
                doc.bill_reference = bill_ref

        # Preserve prior reviewer decisions if re-analyzing the same bill_reference
        existing_decisions: dict[str, tuple[str, str | None, datetime | None]] = {}
        prev_results = session.scalars(
            select(EvidenceVerificationResult).where(EvidenceVerificationResult.bill_reference == bill_ref)
        ).all()
        for prev in prev_results:
            existing_decisions[prev.item_id] = (prev.reviewer_decision, prev.reviewer_note, prev.decided_at)

        # Clear previous persisted graph/results for this bill_reference before saving fresh analysis
        session.execute(delete(EvidenceGraphEdge).where(EvidenceGraphEdge.bill_reference == bill_ref))
        session.execute(delete(EvidenceGraphNode).where(EvidenceGraphNode.bill_reference == bill_ref))
        session.execute(delete(EvidenceVerificationResult).where(EvidenceVerificationResult.bill_reference == bill_ref))

        has_ocr_unavailable_doc = any(d.extraction_status in {"ocr_unavailable", "failed"} for d in documents)

        # Separate supporting clinical docs from any uploaded hospital_bill doc(s)
        supporting_docs = [d for d in documents if d.document_type != "hospital_bill"]
        hospital_bill_docs = [d for d in documents if d.document_type == "hospital_bill"]

        corroborating_entities: list[ExtractedClinicalEntitySchema] = []
        for d in supporting_docs:
            for raw_ent in (d.extracted_entities_json or []):
                corroborating_entities.append(ExtractedClinicalEntitySchema(**raw_ent))

        bill_doc_entities: list[ExtractedClinicalEntitySchema] = []
        for d in hospital_bill_docs:
            for raw_ent in (d.extracted_entities_json or []):
                bill_doc_entities.append(ExtractedClinicalEntitySchema(**raw_ent))

        findings_by_item: dict[str, list[AuditFindingSchema]] = defaultdict(list)
        for f in findings:
            findings_by_item[f.item_id].append(f)

        # Resolve per-item quantity, unit, normalized name, and source reference
        resolved_bill_items: list[tuple[AuditLineItemInputSchema, str, float | None, str | None, str]] = []
        billed_qty_by_norm: dict[str, list[tuple[float, str | None]]] = defaultdict(list)
        for item in line_items:
            bill_norm = _normalize_bill_item_name(item.service_name)
            emb_qty, emb_unit = extract_quantity_and_unit(item.service_name)
            inferred_unit = emb_unit or infer_unit_from_name(item.service_name)

            eff_qty = float(item.quantity) if item.quantity is not None else emb_qty
            eff_unit = inferred_unit
            bill_source_ref = f"Hospital bill ({bill_ref}, item '{item.item_id}')"

            for hb_ent in bill_doc_entities:
                if _match_entity_to_bill_item(bill_norm, hb_ent.normalized_name):
                    if eff_qty is None and hb_ent.quantity is not None:
                        eff_qty = float(hb_ent.quantity)
                    if eff_unit is None and hb_ent.unit:
                        eff_unit = hb_ent.unit
                    bill_source_ref = f"Hospital Bill '{hb_ent.source_document_name}' (p.{hb_ent.page_number})"
                    break

            resolved_bill_items.append((item, bill_norm, eff_qty, eff_unit, bill_source_ref))
            if eff_qty is not None:
                billed_qty_by_norm[bill_norm].append((eff_qty, eff_unit))

        graph = nx.MultiDiGraph()

        # 1. Add document, clinical_evidence reference, and clinical entity nodes
        for doc in documents:
            doc_node_id = f"doc:{doc.document_id}"
            graph.add_node(
                doc_node_id,
                node_type="document",
                label=doc.file_name,
                normalized_key=doc.document_type,
                source_document_id=doc.document_id,
                page_number=doc.page_count,
                metadata={
                    "document_id": doc.document_id,
                    "document_type": doc.document_type,
                    "extraction_status": doc.extraction_status,
                    "extraction_method": doc.extraction_method,
                    "page_count": doc.page_count,
                },
            )

            for ref in (doc.clinical_references_json or []):
                ref_node_id = f"ref:{ref['reference_id']}"
                graph.add_node(
                    ref_node_id,
                    node_type="clinical_evidence",
                    label=ref["summary"][:80] + ("..." if len(ref["summary"]) > 80 else ""),
                    normalized_key=None,
                    source_document_id=doc.document_id,
                    page_number=ref.get("page_number", 1),
                    metadata={
                        "reference_id": ref["reference_id"],
                        "summary": ref["summary"],
                        "date": ref.get("date"),
                        "document_name": doc.file_name,
                        "page_number": ref.get("page_number", 1),
                    },
                )
                graph.add_edge(
                    doc_node_id,
                    ref_node_id,
                    edge_id=f"e:{doc_node_id}->{ref_node_id}",
                    relationship_type="contains_reference",
                    weight=1.0,
                    metadata={"page_number": ref.get("page_number", 1)},
                )

            for raw_ent in (doc.extracted_entities_json or []):
                ent = ExtractedClinicalEntitySchema(**raw_ent)
                ent_node_id = f"ent:{ent.entity_id}"
                graph.add_node(
                    ent_node_id,
                    node_type=ent.category if ent.category in {"test", "medicine", "procedure"} else "clinical_evidence",
                    label=ent.name,
                    normalized_key=ent.normalized_name,
                    source_document_id=doc.document_id,
                    page_number=ent.page_number,
                    metadata={
                        "entity_id": ent.entity_id,
                        "category": ent.category,
                        "quantity": ent.quantity,
                        "unit": ent.unit,
                        "date": ent.date,
                        "conflict_markers": ent.conflict_markers,
                        "clinical_reference": ent.clinical_reference,
                        "source_document_name": doc.file_name,
                        "document_type": doc.document_type,
                        "page_number": ent.page_number,
                    },
                )
                graph.add_edge(
                    doc_node_id,
                    ent_node_id,
                    edge_id=f"e:{doc_node_id}->{ent_node_id}",
                    relationship_type="documents_entity",
                    weight=1.0,
                    metadata={"page_number": ent.page_number},
                )

        # 2. Evaluate each bill line item against extracted clinical evidence
        verification_items: list[EvidenceVerificationItemSchema] = []

        for item, bill_norm, eff_billed_qty, eff_billed_unit, bill_source_ref in resolved_bill_items:
            bill_node_id = f"bill:{item.item_id}"
            item_findings = findings_by_item.get(item.item_id, [])

            matches: list[tuple[str, ExtractedClinicalEntitySchema]] = []
            for ent in corroborating_entities:
                m_type = _match_entity_to_bill_item(bill_norm, ent.normalized_name)
                if m_type:
                    matches.append((m_type, ent))

            # Group matched entities with quantities by source document so split-dose entries in one Rx sum,
            # while restating the same prescription in a discharge summary does not double-count.
            doc_qty_sums: dict[str, tuple[float, str | None]] = {}
            doc_incompatible_units: set[str] = set()
            if eff_billed_qty is not None:
                by_doc: dict[str, list[ExtractedClinicalEntitySchema]] = defaultdict(list)
                for _, ent in matches:
                    if ent.quantity is not None:
                        by_doc[ent.source_document_id].append(ent)

                for doc_id, doc_ents in by_doc.items():
                    base_unit = doc_ents[0].unit
                    running_sum = 0.0
                    all_compat = True
                    for de in doc_ents:
                        if de.quantity is None:
                            continue
                        status_c, _, norm_doc_q, compat_label = _evaluate_unit_compatibility(
                            eff_billed_qty, eff_billed_unit, float(de.quantity), de.unit
                        )
                        if status_c != "compatible":
                            all_compat = False
                            doc_incompatible_units.add(doc_id)
                            break
                        if base_unit is None and de.unit:
                            base_unit = de.unit
                        # Convert into canonical base when combining metric weights/volumes
                        if base_unit in _METRIC_CONVERSIONS and de.unit in _METRIC_CONVERSIONS:
                            running_sum = round(running_sum + norm_doc_q, 4)
                        else:
                            running_sum = round(running_sum + float(de.quantity), 4)
                    if all_compat:
                        resolved_sum_unit = (
                            _METRIC_CONVERSIONS[base_unit][0]
                            if base_unit in _METRIC_CONVERSIONS
                            else (base_unit or compat_label)
                        )
                        doc_qty_sums[doc_id] = (running_sum, resolved_sum_unit)

            # Compute cumulative billed quantity across duplicate bill lines when units are compatible
            same_norm_entries = billed_qty_by_norm.get(bill_norm, [])
            cum_billed_qty = eff_billed_qty
            if eff_billed_qty is not None and len(same_norm_entries) > 1:
                total_same = 0.0
                for q_val, u_val in same_norm_entries:
                    st, _, norm_q, _ = _evaluate_unit_compatibility(
                        eff_billed_qty, eff_billed_unit, q_val, u_val
                    )
                    if st == "compatible":
                        total_same = round(total_same + norm_q, 4)
                if total_same > 0:
                    cum_billed_qty = total_same

            matched_sources: list[EvidenceSourceMatchSchema] = []
            conflict_reasons: list[str] = []
            incompatible_unit_notes: list[str] = []

            for m_type, ent in matches:
                c_reason = None
                effective_match_type = m_type
                doc_label = _DOC_TYPE_HUMAN_LABELS.get(ent.document_type, ent.document_type)

                if ent.conflict_markers:
                    effective_match_type = "conflict"
                    c_reason = (
                        f"{doc_label} '{ent.source_document_name}' (p.{ent.page_number}) notes: "
                        f"{', '.join(ent.conflict_markers)}."
                    )
                    conflict_reasons.append(c_reason)
                elif eff_billed_qty is not None and ent.quantity is not None:
                    comp_status, norm_billed, norm_doc, compat_unit_label = _evaluate_unit_compatibility(
                        eff_billed_qty, eff_billed_unit, float(ent.quantity), ent.unit
                    )
                    if comp_status == "incompatible":
                        effective_match_type = "partial"
                        b_disp = _format_qty_with_unit(eff_billed_qty, eff_billed_unit)
                        d_disp = _format_qty_with_unit(float(ent.quantity), ent.unit)
                        incompatible_unit_notes.append(
                            f"Units for '{item.service_name}' cannot be automatically equated: "
                            f"{bill_source_ref} lists {b_disp}, whereas {doc_label} "
                            f"'{ent.source_document_name}' (p.{ent.page_number}) lists {d_disp}. "
                            "Routed for human review."
                        )
                    else:
                        doc_total, doc_total_unit = doc_qty_sums.get(
                            ent.source_document_id, (float(ent.quantity), ent.unit)
                        )
                        _, _, norm_doc_total, _ = _evaluate_unit_compatibility(
                            eff_billed_qty, eff_billed_unit, doc_total, doc_total_unit
                        )
                        check_billed = cum_billed_qty if len(same_norm_entries) > 1 else norm_billed
                        if abs(check_billed - norm_doc_total) > 1e-6:
                            effective_match_type = "conflict"
                            b_disp = _format_qty_with_unit(
                                check_billed,
                                compat_unit_label if compat_unit_label in {"ml", "mg"} else (eff_billed_unit or ent.unit),
                                ent.unit,
                            )
                            d_disp = _format_qty_with_unit(
                                norm_doc_total,
                                compat_unit_label if compat_unit_label in {"ml", "mg"} else (doc_total_unit or eff_billed_unit),
                                eff_billed_unit,
                            )
                            c_reason = (
                                f"Quantity mismatch for '{item.service_name}': {bill_source_ref} records {b_disp}, "
                                f"while {doc_label} '{ent.source_document_name}' (p.{ent.page_number}) documents {d_disp}. "
                                "Requires human review; a quantity discrepancy does not constitute fraud or proof of unnecessary treatment."
                            )
                            conflict_reasons.append(c_reason)

                matched_sources.append(
                    EvidenceSourceMatchSchema(
                        document_id=ent.source_document_id,
                        document_type=ent.document_type,
                        file_name=ent.source_document_name,
                        page_number=ent.page_number,
                        entity_id=ent.entity_id,
                        entity_category=ent.category,
                        entity_name=ent.name,
                        extracted_quantity=ent.quantity,
                        extracted_date=ent.date,
                        clinical_reference=ent.clinical_reference,
                        match_type=effective_match_type,  # type: ignore[arg-type]
                        conflict_reason=c_reason,
                    )
                )

            classification: EvidenceClassification
            confidence: str
            explanation: str

            if conflict_reasons:
                classification = "Conflicting Information"
                confidence = "high"
                explanation = " ".join(dict.fromkeys(conflict_reasons))
            elif incompatible_unit_notes:
                classification = "Needs Human Review"
                confidence = "medium"
                explanation = " ".join(dict.fromkeys(incompatible_unit_notes))
            elif matches:
                exact_or_syn = any(m in {"exact", "synonym"} for m, _ in matches)
                max_doc_qty = max((v[0] for v in doc_qty_sums.values()), default=None)
                if exact_or_syn and not any(f.issue_category == "duplicate_charge" for f in item_findings):
                    classification = "Evidence Matched"
                    confidence = "high"
                    src_desc = ", ".join(
                        dict.fromkeys(f"{s.file_name} (p.{s.page_number})" for s in matched_sources)
                    )
                    explanation = f"Corroborated by clinical documentation in {src_desc}."
                elif any(f.issue_category == "duplicate_charge" for f in item_findings) and (
                    max_doc_qty is None
                    or (cum_billed_qty is not None and cum_billed_qty > max_doc_qty + 1e-6)
                ):
                    classification = "Conflicting Information"
                    confidence = "medium"
                    explanation = (
                        "Item is flagged as a potential duplicate charge in the bill audit while clinical documentation "
                        "only records a single occurrence/quantity. Requires human review to verify whether separate administration occurred."
                    )
                else:
                    classification = "Needs Human Review"
                    confidence = "medium"
                    explanation = (
                        "Partial clinical term overlap found, or bill lacks clear quantity confirmation. "
                        "Human reviewer verification against source records is recommended."
                    )
            else:
                if has_ocr_unavailable_doc or (eff_billed_qty is None and item.total_amount is None):
                    classification = "Needs Human Review"
                    confidence = "low"
                    explanation = (
                        "One or more clinical documents could not be automatically read via OCR or item details are incomplete. "
                        "Please review manually or enter clinical details via text fallback."
                    )
                else:
                    classification = "Supporting Evidence Missing"
                    confidence = "medium"
                    explanation = (
                        "No uploaded supporting clinical document mentions this billed service. "
                        "Missing documentation never proves a service was not performed or was medically unnecessary."
                    )

            prev_dec, prev_note, prev_at = existing_decisions.get(item.item_id, ("pending", None, None))
            result_id = f"EVR-{uuid4().hex[:8].upper()}"

            v_item = EvidenceVerificationItemSchema(
                result_id=result_id,
                item_id=item.item_id,
                service_name=item.service_name,
                billed_quantity=eff_billed_qty,
                billed_total_amount=item.total_amount,
                classification=classification,
                confidence_level=confidence,  # type: ignore[arg-type]
                explanation=explanation,
                matched_sources=matched_sources,
                linked_finding_ids=[f.finding_id for f in item_findings],
                reviewer_decision=prev_dec,  # type: ignore[arg-type]
                reviewer_note=prev_note,
                decided_at=prev_at,
            )
            verification_items.append(v_item)

            # Add bill_item node and link edges in NetworkX
            graph.add_node(
                bill_node_id,
                node_type="bill_item",
                label=item.service_name,
                normalized_key=bill_norm,
                source_document_id=None,
                page_number=None,
                metadata={
                    "item_id": item.item_id,
                    "billed_quantity": eff_billed_qty,
                    "billed_unit": eff_billed_unit,
                    "billed_total_amount": item.total_amount,
                    "classification": classification,
                    "confidence_level": confidence,
                    "result_id": result_id,
                    "reviewer_decision": prev_dec,
                },
            )

            for src in matched_sources:
                ent_node_id = f"ent:{src.entity_id}"
                if ent_node_id not in graph:
                    continue
                if src.match_type == "conflict":
                    rel_type = "contradicts"
                elif src.match_type == "partial":
                    rel_type = "partial_match"
                else:
                    rel_type = "supports"
                graph.add_edge(
                    ent_node_id,
                    bill_node_id,
                    edge_id=f"e:{ent_node_id}->{bill_node_id}",
                    relationship_type=rel_type,
                    weight=1.0 if rel_type in {"supports", "contradicts"} else 0.6,
                    metadata={
                        "document_id": src.document_id,
                        "page_number": src.page_number,
                        "conflict_reason": src.conflict_reason,
                        "conflict_type": "quantity_mismatch" if src.conflict_reason and "Quantity mismatch" in src.conflict_reason else None,
                        "billed_quantity": eff_billed_qty,
                        "billed_unit": eff_billed_unit,
                        "documented_quantity": src.extracted_quantity,
                    },
                )

            # Link bill items to existing AuditFindings
            for f in item_findings:
                finding_node_id = f"find:{f.finding_id}"
                if finding_node_id not in graph:
                    graph.add_node(
                        finding_node_id,
                        node_type="audit_finding",
                        label=f"{f.issue_category.replace('_', ' ').title()}: {f.service_name}",
                        normalized_key=f.issue_category,
                        source_document_id=None,
                        page_number=None,
                        metadata={
                            "finding_id": f.finding_id,
                            "issue_category": f.issue_category,
                            "severity": f.severity,
                            "potential_disputed_amount": f.potential_disputed_amount,
                            "reviewer_status": f.reviewer_status,
                        },
                    )
                graph.add_edge(
                    bill_node_id,
                    finding_node_id,
                    edge_id=f"e:{bill_node_id}->{finding_node_id}",
                    relationship_type="flagged_in_audit",
                    weight=1.0,
                    metadata={"severity": f.severity},
                )

        # 3. Assign layout coordinates via NetworkX topology and persist nodes/edges/results
        coords = _assign_layered_coordinates(graph)

        for node_id, attrs in graph.nodes(data=True):
            px, py = coords.get(node_id, (0.0, 0.0))
            session.add(
                EvidenceGraphNode(
                    audited_bill_id=audited_bill.id if audited_bill else None,
                    bill_reference=bill_ref,
                    node_id=node_id,
                    node_type=attrs.get("node_type", "clinical_evidence"),
                    label=attrs.get("label", node_id),
                    normalized_key=attrs.get("normalized_key"),
                    source_document_id=attrs.get("source_document_id"),
                    page_number=attrs.get("page_number"),
                    pos_x=px,
                    pos_y=py,
                    metadata_json=attrs.get("metadata", {}),
                )
            )

        for idx, (u, v, attrs) in enumerate(graph.edges(data=True), start=1):
            session.add(
                EvidenceGraphEdge(
                    audited_bill_id=audited_bill.id if audited_bill else None,
                    bill_reference=bill_ref,
                    edge_id=attrs.get("edge_id") or f"edge-{idx}",
                    source_node_id=u,
                    target_node_id=v,
                    relationship_type=attrs.get("relationship_type", "related_to"),
                    weight=float(attrs.get("weight", 1.0)),
                    metadata_json=attrs.get("metadata", {}),
                )
            )

        for v_item in verification_items:
            session.add(
                EvidenceVerificationResult(
                    result_id=v_item.result_id,
                    audited_bill_id=audited_bill.id if audited_bill else None,
                    bill_reference=bill_ref,
                    item_id=v_item.item_id,
                    service_name=v_item.service_name,
                    billed_quantity=v_item.billed_quantity,
                    billed_total_amount=v_item.billed_total_amount,
                    classification=v_item.classification,
                    confidence_level=v_item.confidence_level,
                    explanation=v_item.explanation,
                    matched_sources_json=[s.model_dump() for s in v_item.matched_sources],
                    linked_finding_ids_json=v_item.linked_finding_ids,
                    reviewer_decision=v_item.reviewer_decision,
                    reviewer_note=v_item.reviewer_note,
                    decided_at=v_item.decided_at,
                )
            )

        session.commit()

        return _assemble_results_response(
            bill_ref=bill_ref,
            documents=documents,
            verification_items=verification_items,
            line_items=line_items,
            graph=graph,
            coords=coords,
        )
    finally:
        if owns_session:
            session.close()


def _compute_graph_metrics(
    nodes: list[EvidenceGraphNodeSchema],
    edges: list[EvidenceGraphEdgeSchema],
) -> EvidenceGraphMetricsSchema:
    g = nx.MultiDiGraph()
    node_type_counts: dict[str, int] = defaultdict(int)
    for n in nodes:
        g.add_node(n.node_id, node_type=n.node_type)
        node_type_counts[n.node_type] += 1

    rel_counts: dict[str, int] = defaultdict(int)
    corroborated_bill_nodes: set[str] = set()
    for e in edges:
        g.add_edge(e.source_node_id, e.target_node_id)
        rel_counts[e.relationship_type] += 1
        if e.relationship_type in {"supports", "partial_match"} and e.target_node_id.startswith("bill:"):
            corroborated_bill_nodes.add(e.target_node_id)

    total_bill_nodes = node_type_counts.get("bill_item", 0)
    components = nx.number_weakly_connected_components(g) if g.number_of_nodes() > 0 else 0

    return EvidenceGraphMetricsSchema(
        total_nodes=len(nodes),
        total_edges=len(edges),
        weakly_connected_components=components,
        node_type_counts=dict(node_type_counts),
        relationship_counts=dict(rel_counts),
        corroborated_bill_items=len(corroborated_bill_nodes),
        uncorroborated_bill_items=max(0, total_bill_nodes - len(corroborated_bill_nodes)),
    )


def _assemble_results_response(
    bill_ref: str,
    documents: list[ClinicalEvidenceDocument],
    verification_items: list[EvidenceVerificationItemSchema],
    line_items: list[AuditLineItemInputSchema],
    graph: nx.MultiDiGraph,
    coords: dict[str, tuple[float, float]],
) -> EvidenceResultsResponseSchema:
    node_schemas = [
        EvidenceGraphNodeSchema(
            node_id=nid,
            node_type=attrs.get("node_type", "clinical_evidence"),
            label=attrs.get("label", nid),
            normalized_key=attrs.get("normalized_key"),
            source_document_id=attrs.get("source_document_id"),
            page_number=attrs.get("page_number"),
            pos_x=coords.get(nid, (0.0, 0.0))[0],
            pos_y=coords.get(nid, (0.0, 0.0))[1],
            metadata=attrs.get("metadata", {}),
        )
        for nid, attrs in graph.nodes(data=True)
    ]
    edge_schemas = [
        EvidenceGraphEdgeSchema(
            edge_id=attrs.get("edge_id") or f"edge-{idx}",
            source_node_id=u,
            target_node_id=v,
            relationship_type=attrs.get("relationship_type", "related_to"),
            weight=float(attrs.get("weight", 1.0)),
            metadata=attrs.get("metadata", {}),
        )
        for idx, (u, v, attrs) in enumerate(graph.edges(data=True), start=1)
    ]

    graph_resp = EvidenceGraphResponseSchema(
        bill_id=bill_ref,
        graph_engine="networkx",
        disclaimer=_DISCLAIMER,
        metrics=_compute_graph_metrics(node_schemas, edge_schemas),
        nodes=node_schemas,
        edges=edge_schemas,
    )

    summary = _summarize_verification_items(verification_items)
    alerts = _build_missing_document_alerts(line_items, documents)

    return EvidenceResultsResponseSchema(
        bill_id=bill_ref,
        currency="INR",
        currency_symbol="₹",
        disclaimer=_DISCLAIMER,
        documents=[_doc_row_to_schema(d) for d in documents],
        summary=summary,
        missing_document_alerts=alerts,
        results=verification_items,
        graph=graph_resp,
    )


def _summarize_verification_items(
    items: list[EvidenceVerificationItemSchema],
) -> EvidenceSummaryCountsSchema:
    return EvidenceSummaryCountsSchema(
        total_bill_items=len(items),
        evidence_matched_count=sum(1 for i in items if i.classification == "Evidence Matched"),
        supporting_evidence_missing_count=sum(1 for i in items if i.classification == "Supporting Evidence Missing"),
        conflicting_information_count=sum(1 for i in items if i.classification == "Conflicting Information"),
        needs_human_review_count=sum(1 for i in items if i.classification == "Needs Human Review"),
        reviewer_pending_count=sum(1 for i in items if i.reviewer_decision == "pending"),
        reviewer_confirmed_count=sum(1 for i in items if i.reviewer_decision == "confirmed"),
        reviewer_dismissed_count=sum(1 for i in items if i.reviewer_decision == "dismissed"),
        reviewer_additional_requested_count=sum(
            1 for i in items if i.reviewer_decision == "additional_evidence_requested"
        ),
    )


def _load_graph_response(bill_ref: str, session: Session) -> EvidenceGraphResponseSchema:
    nodes_rows = session.scalars(
        select(EvidenceGraphNode)
        .where(EvidenceGraphNode.bill_reference == bill_ref)
        .order_by(EvidenceGraphNode.id)
    ).all()
    edges_rows = session.scalars(
        select(EvidenceGraphEdge)
        .where(EvidenceGraphEdge.bill_reference == bill_ref)
        .order_by(EvidenceGraphEdge.id)
    ).all()

    node_schemas = [
        EvidenceGraphNodeSchema(
            node_id=n.node_id,
            node_type=n.node_type,  # type: ignore[arg-type]
            label=n.label,
            normalized_key=n.normalized_key,
            source_document_id=n.source_document_id,
            page_number=n.page_number,
            pos_x=n.pos_x,
            pos_y=n.pos_y,
            metadata=dict(n.metadata_json or {}),
        )
        for n in nodes_rows
    ]
    edge_schemas = [
        EvidenceGraphEdgeSchema(
            edge_id=e.edge_id,
            source_node_id=e.source_node_id,
            target_node_id=e.target_node_id,
            relationship_type=e.relationship_type,
            weight=e.weight,
            metadata=dict(e.metadata_json or {}),
        )
        for e in edges_rows
    ]

    return EvidenceGraphResponseSchema(
        bill_id=bill_ref,
        graph_engine="networkx",
        disclaimer=_DISCLAIMER,
        metrics=_compute_graph_metrics(node_schemas, edge_schemas),
        nodes=node_schemas,
        edges=edge_schemas,
    )


def get_evidence_graph(bill_id: str, db: Session | None = None) -> EvidenceGraphResponseSchema:
    """Fetch persisted NetworkX graph nodes and edges for a bill_id."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        bill_ref = bill_id.strip()
        graph = _load_graph_response(bill_ref, session)
        if not graph.nodes:
            docs_exist = session.scalar(
                select(ClinicalEvidenceDocument.id).where(ClinicalEvidenceDocument.bill_reference == bill_ref)
            )
            if docs_exist is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"No clinical evidence graph found for bill '{bill_ref}'.",
                )
        return graph
    finally:
        if owns_session:
            session.close()


def get_evidence_results(bill_id: str, db: Session | None = None) -> EvidenceResultsResponseSchema:
    """Fetch persisted verification results, uploaded documents, alerts, and graph for bill_id."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        bill_ref = bill_id.strip()
        documents = list(
            session.scalars(
                select(ClinicalEvidenceDocument)
                .where(ClinicalEvidenceDocument.bill_reference == bill_ref)
                .order_by(ClinicalEvidenceDocument.created_at)
            ).all()
        )
        result_rows = list(
            session.scalars(
                select(EvidenceVerificationResult)
                .where(EvidenceVerificationResult.bill_reference == bill_ref)
                .order_by(EvidenceVerificationResult.id)
            ).all()
        )

        if not documents and not result_rows:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No clinical evidence verification results found for bill '{bill_ref}'.",
            )

        verification_items = [
            EvidenceVerificationItemSchema(
                result_id=r.result_id,
                item_id=r.item_id,
                service_name=r.service_name,
                billed_quantity=r.billed_quantity,
                billed_total_amount=r.billed_total_amount,
                classification=r.classification,  # type: ignore[arg-type]
                confidence_level=r.confidence_level,  # type: ignore[arg-type]
                explanation=r.explanation,
                matched_sources=[EvidenceSourceMatchSchema(**m) for m in (r.matched_sources_json or [])],
                linked_finding_ids=list(r.linked_finding_ids_json or []),
                reviewer_decision=r.reviewer_decision,  # type: ignore[arg-type]
                reviewer_note=r.reviewer_note,
                decided_at=_to_utc_iso(r.decided_at) if r.decided_at else None,
            )
            for r in result_rows
        ]

        synthetic_items = [
            AuditLineItemInputSchema(
                item_id=r.item_id,
                service_name=r.service_name,
                quantity=r.billed_quantity,
                unit_price=None,
                total_amount=r.billed_total_amount,
            )
            for r in result_rows
        ]

        return EvidenceResultsResponseSchema(
            bill_id=bill_ref,
            currency="INR",
            currency_symbol="₹",
            disclaimer=_DISCLAIMER,
            documents=[_doc_row_to_schema(d) for d in documents],
            summary=_summarize_verification_items(verification_items),
            missing_document_alerts=_build_missing_document_alerts(synthetic_items, documents),
            results=verification_items,
            graph=_load_graph_response(bill_ref, session),
        )
    finally:
        if owns_session:
            session.close()


def apply_evidence_review_actions(
    bill_id: str,
    payload: EvidenceReviewRequestSchema,
    db: Session | None = None,
) -> EvidenceResultsResponseSchema:
    """Update human reviewer actions (confirm, dismiss, request additional evidence) in PostgreSQL."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        bill_ref = bill_id.strip()
        updates_map = {u.result_id: u for u in payload.updates}
        rows = list(
            session.scalars(
                select(EvidenceVerificationResult).where(
                    EvidenceVerificationResult.bill_reference == bill_ref,
                    EvidenceVerificationResult.result_id.in_(list(updates_map.keys())),
                )
            ).all()
        )
        if not rows:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No matching evidence verification items found for bill '{bill_ref}'.",
            )

        now_utc = datetime.now(timezone.utc)
        for row in rows:
            upd = updates_map[row.result_id]
            row.reviewer_decision = upd.reviewer_decision
            row.reviewer_note = re.sub(r"\s+", " ", upd.reviewer_note).strip() if upd.reviewer_note else None
            row.decided_at = now_utc

            # Sync reviewer_decision metadata into the persisted bill_item graph node too
            node = session.scalar(
                select(EvidenceGraphNode).where(
                    EvidenceGraphNode.bill_reference == bill_ref,
                    EvidenceGraphNode.node_id == f"bill:{row.item_id}",
                )
            )
            if node is not None:
                meta = dict(node.metadata_json or {})
                meta["reviewer_decision"] = upd.reviewer_decision
                node.metadata_json = meta

        session.commit()
        return get_evidence_results(bill_ref, db=session)
    finally:
        if owns_session:
            session.close()


def get_evidence_document_preview(
    document_id: str,
    page: int | None = None,
    db: Session | None = None,
) -> ClinicalDocumentPreviewResponseSchema:
    """Return read-only metadata, extracted entities, and PII-scrubbed extracted page text."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        doc_row = session.scalar(
            select(ClinicalEvidenceDocument).where(
                ClinicalEvidenceDocument.document_id == document_id.strip()
            )
        )
        if doc_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Clinical evidence document '{document_id}' was not found.",
            )

        base = _doc_row_to_schema(doc_row)
        total_pages = max(1, base.page_count)
        requested_page = min(max(1, page), total_pages) if page is not None else 1

        return ClinicalDocumentPreviewResponseSchema(
            **base.model_dump(),
            requested_page=requested_page,
            privacy_notice=(
                "Read-only preview displays safely sanitized extracted text without patient personal identifiers. "
                "When extraction or OCR could not read a page, blank content is never fabricated."
            ),
        )
    finally:
        if owns_session:
            session.close()
