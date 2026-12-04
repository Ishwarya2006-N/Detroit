"""Hospital bill auditing engine for duplicate, pricing, quantity, and coverage checks.

Privacy guarantee: All auditing operates strictly in memory on reviewed bill data
and must never log or persist patient or billing contents.
"""

import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.schemas.audit import (
    AuditFindingSchema,
    AuditLineItemInputSchema,
    AuditRuleOverridesSchema,
    AuditRulesConfigSchema,
    AuditRunRequestSchema,
    AuditRunResponseSchema,
    AuditSummaryMetricsSchema,
    CoverageRuleSchema,
    QuantityRuleSchema,
    ReferencePriceRuleSchema,
    ReviewSummaryRequestSchema,
    ReviewSummaryResponseSchema,
)
from app.services.history_service import record_audit_run, sync_audit_review

_RULES_FILE_PATH = Path(__file__).resolve().parent.parent / "data" / "audit_rules.json"

_ABBREVIATION_MAP = {
    "tablets": "tab",
    "tablet": "tab",
    "tabs": "tab",
    "capsules": "cap",
    "capsule": "cap",
    "caps": "cap",
    "injection": "inj",
    "injections": "inj",
    "milligrams": "mg",
    "milligram": "mg",
    "milliliters": "ml",
    "milliliter": "ml",
    "solution": "sol",
    "intravenous": "iv",
}


@lru_cache
def _load_default_rules_raw() -> dict:
    """Load configurable default audit rules from JSON."""
    with _RULES_FILE_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def format_inr(amount: float) -> str:
    """Format a numeric amount in Indian Rupees (₹) using the Indian numbering system."""
    sign = "-" if amount < 0 else ""
    value = abs(round(float(amount), 2))
    whole_str, frac_str = f"{value:.2f}".split(".")
    if len(whole_str) > 3:
        last_three = whole_str[-3:]
        rest = whole_str[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = ",".join(reversed(groups)) + "," + last_three
    else:
        grouped = whole_str
    return f"{sign}₹{grouped}.{frac_str}"


def get_active_audit_rules(overrides: AuditRuleOverridesSchema | None = None) -> AuditRulesConfigSchema:
    """Return active audit rules, applying any caller-supplied overrides."""
    settings = get_settings()
    raw = _load_default_rules_raw()
    qty_defaults = raw.get("quantity_defaults", {})

    config = AuditRulesConfigSchema(
        rules_version=raw.get("rules_version", "1.1.0"),
        default_currency=raw.get("default_currency", settings.default_currency),
        currency_symbol=settings.currency_symbol,
        default_rules_notice=raw.get("default_rules_notice", ""),
        global_max_quantity=qty_defaults.get("global_max_quantity", 30),
        price_tolerance_multiplier=raw.get("price_tolerance_multiplier", 1.5),
        high_severity_price_multiplier=raw.get("high_severity_price_multiplier", 2.5),
        reference_prices=[ReferencePriceRuleSchema(**item) for item in raw.get("reference_prices", [])],
        quantity_rules=[QuantityRuleSchema(**item) for item in raw.get("quantity_rules", [])],
        coverage_rules=[CoverageRuleSchema(**item) for item in raw.get("coverage_rules", [])],
    )

    if overrides:
        if overrides.global_max_quantity is not None:
            config.global_max_quantity = overrides.global_max_quantity
        if overrides.reference_prices is not None:
            config.reference_prices = overrides.reference_prices
        if overrides.quantity_rules is not None:
            config.quantity_rules = overrides.quantity_rules
        if overrides.coverage_rules is not None:
            config.coverage_rules = overrides.coverage_rules

    return config


def normalize_service_name(name: str) -> str:
    """Normalize medicine/service text for reliable duplicate and rule matching."""
    cleaned = name.lower().strip()
    cleaned = re.sub(r"^(?:\d{1,3}[\.\)]\s*)", "", cleaned)
    cleaned = re.sub(r"(\d+)\s*(mg|ml|mcg|g)\b", r"\1\2", cleaned)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    tokens = [_ABBREVIATION_MAP.get(tok, tok) for tok in cleaned.split()]
    return " ".join(tokens)


def _resolve_item_amounts(item: AuditLineItemInputSchema) -> tuple[float, float | None, float]:
    """Return (effective_qty, effective_unit_price, effective_total_amount)."""
    qty = item.quantity if item.quantity is not None and item.quantity > 0 else 1.0

    if item.total_amount is not None:
        total = round(item.total_amount, 2)
    elif item.unit_price is not None:
        total = round(item.unit_price * qty, 2)
    else:
        total = 0.0

    if item.unit_price is not None:
        unit_price: float | None = round(item.unit_price, 2)
    elif item.total_amount is not None and qty > 0:
        unit_price = round(item.total_amount / qty, 2)
    else:
        unit_price = None

    return qty, unit_price, total


def _match_best_keyword_rule(normalized_name: str, rules: list, key_attr: str):
    """Find the rule with the longest matching alias/keyword inside normalized_name."""
    best_rule = None
    best_len = 0
    for rule in rules:
        for kw in getattr(rule, key_attr, []):
            norm_kw = normalize_service_name(kw)
            if not norm_kw:
                continue
            if re.search(rf"\b{re.escape(norm_kw)}\b", normalized_name):
                if len(norm_kw) > best_len:
                    best_len = len(norm_kw)
                    best_rule = rule
    return best_rule


def _detect_duplicates(
    items: list[AuditLineItemInputSchema],
    bill_number: str | None,
    bill_date: str | None,
) -> list[AuditFindingSchema]:
    findings: list[AuditFindingSchema] = []
    groups: dict[str, list[tuple[int, AuditLineItemInputSchema]]] = defaultdict(list)

    for idx, item in enumerate(items, start=1):
        norm = normalize_service_name(item.service_name)
        if norm:
            groups[norm].append((idx, item))

    bill_context = []
    if bill_number:
        bill_context.append(f"bill #{bill_number}")
    if bill_date:
        bill_context.append(f"date {bill_date}")
    context_suffix = f" ({', '.join(bill_context)})" if bill_context else ""

    for norm_name, entries in groups.items():
        if len(entries) < 2:
            continue

        first_row, first_item = entries[0]
        _, first_unit, _ = _resolve_item_amounts(first_item)

        for row_num, dup_item in entries[1:]:
            _, dup_unit, dup_total = _resolve_item_amounts(dup_item)
            same_unit_price = (
                first_unit is not None
                and dup_unit is not None
                and abs(first_unit - dup_unit) <= 0.01
            )

            if same_unit_price:
                severity = "high"
                explanation = (
                    f"'{dup_item.service_name}' matches row #{first_row} ('{first_item.service_name}') "
                    f"with an identical normalized description and unit price ({format_inr(dup_unit)}) on the same statement{context_suffix}. "
                    "Verify with the billing office whether this reflects separate clinical administrations or a duplicate charge."
                )
            else:
                severity = "medium"
                explanation = (
                    f"'{dup_item.service_name}' shares the same normalized service name as row #{first_row} "
                    f"('{first_item.service_name}') on the same statement{context_suffix}, though pricing or quantity differs. "
                    "Confirm whether both entries represent distinct administrations."
                )

            findings.append(
                AuditFindingSchema(
                    finding_id=f"dup-{dup_item.item_id}-{row_num}",
                    item_id=dup_item.item_id,
                    row_numbers=[first_row, row_num],
                    service_name=dup_item.service_name,
                    issue_category="duplicate_charge",
                    severity=severity,
                    explanation=explanation,
                    original_amount=dup_total,
                    potential_disputed_amount=dup_total,
                    rule_id=f"dup-check-{norm_name[:24]}",
                    rule_verification_status="deterministic_check",
                    rule_source_label="Statement Duplicate Comparison",
                    reviewer_status="needs_review",
                )
            )

    return findings


def _detect_unusual_prices(
    items: list[AuditLineItemInputSchema],
    rules: AuditRulesConfigSchema,
) -> list[AuditFindingSchema]:
    findings: list[AuditFindingSchema] = []

    for row_num, item in enumerate(items, start=1):
        qty, unit_price, total = _resolve_item_amounts(item)

        # Check 2a: Line-item arithmetic inconsistency (qty * unit_price vs total_amount)
        if item.quantity is not None and item.unit_price is not None and item.total_amount is not None:
            expected_total = round(item.quantity * item.unit_price, 2)
            diff = round(item.total_amount - expected_total, 2)
            if diff > 1.0:
                findings.append(
                    AuditFindingSchema(
                        finding_id=f"math-{item.item_id}-{row_num}",
                        item_id=item.item_id,
                        row_numbers=[row_num],
                        service_name=item.service_name,
                        issue_category="unusual_price",
                        severity="high" if diff > 500.0 else "medium",
                        explanation=(
                            f"Line total ({format_inr(item.total_amount)}) exceeds quantity ({item.quantity:g}) × unit price "
                            f"({format_inr(item.unit_price)} = {format_inr(expected_total)}) by {format_inr(diff)}. "
                            "Request itemized clarification before payment."
                        ),
                        original_amount=total,
                        potential_disputed_amount=diff,
                        rule_id="arithmetic-consistency",
                        rule_verification_status="deterministic_check",
                        rule_source_label="Line-Item Arithmetic Check",
                        reviewer_status="needs_review",
                    )
                )

        if unit_price is None or unit_price <= 0:
            continue

        norm_name = normalize_service_name(item.service_name)
        ref_rule: ReferencePriceRuleSchema | None = _match_best_keyword_rule(
            norm_name, rules.reference_prices, "aliases"
        )
        if not ref_rule:
            continue

        threshold_price = round(ref_rule.reference_unit_price * ref_rule.max_expected_multiplier, 2)
        if unit_price > threshold_price:
            high_cutoff = ref_rule.reference_unit_price * rules.high_severity_price_multiplier
            severity = "high" if unit_price >= high_cutoff else "medium"
            disputed = round(max(0.0, (unit_price - ref_rule.reference_unit_price) * qty), 2)
            ratio = round(unit_price / ref_rule.reference_unit_price, 2)
            status_note = (
                "an unverified illustrative sample INR benchmark (not a verified market price)"
                if ref_rule.verification_status == "illustrative_sample"
                else "a verified reference price schedule"
            )

            findings.append(
                AuditFindingSchema(
                    finding_id=f"price-{item.item_id}-{row_num}",
                    item_id=item.item_id,
                    row_numbers=[row_num],
                    service_name=item.service_name,
                    issue_category="unusual_price",
                    severity=severity,
                    explanation=(
                        f"Billed unit price ({format_inr(unit_price)}) is {ratio}x the configured benchmark "
                        f"({format_inr(ref_rule.reference_unit_price)} for {ref_rule.canonical_name}), exceeding the "
                        f"{ref_rule.max_expected_multiplier:g}x threshold ({format_inr(threshold_price)}). "
                        f"Note: This benchmark uses {status_note}; confirm pricing with the provider or payer schedule."
                    ),
                    original_amount=total,
                    potential_disputed_amount=min(total, disputed) if total > 0 else disputed,
                    rule_id=ref_rule.rule_id,
                    rule_verification_status=ref_rule.verification_status,
                    rule_source_label=ref_rule.source_label,
                    reviewer_status="needs_review",
                )
            )

    return findings


def _detect_excess_quantities(
    items: list[AuditLineItemInputSchema],
    rules: AuditRulesConfigSchema,
) -> list[AuditFindingSchema]:
    findings: list[AuditFindingSchema] = []

    for row_num, item in enumerate(items, start=1):
        if item.quantity is None or item.quantity <= 0:
            continue

        qty, unit_price, total = _resolve_item_amounts(item)
        norm_name = normalize_service_name(item.service_name)
        matched_rule: QuantityRuleSchema | None = _match_best_keyword_rule(
            norm_name, rules.quantity_rules, "keywords"
        )

        if matched_rule:
            max_qty = matched_rule.max_expected_quantity
            rule_id = matched_rule.rule_id
            ver_status = matched_rule.verification_status
            src_label = matched_rule.source_label
            rule_desc = f"{matched_rule.category} threshold ({max_qty:g})"
        else:
            max_qty = rules.global_max_quantity
            rule_id = "qty-global-default"
            ver_status = "illustrative_sample"
            src_label = "Illustrative Sample Quantity Threshold (Unverified)"
            rule_desc = f"default single-bill quantity threshold ({max_qty:g})"

        if qty > max_qty:
            excess_qty = qty - max_qty
            if unit_price is not None:
                disputed = round(excess_qty * unit_price, 2)
            elif total > 0 and qty > 0:
                disputed = round((excess_qty / qty) * total, 2)
            else:
                disputed = 0.0

            severity = "high" if qty >= max_qty * 2 else "medium"
            findings.append(
                AuditFindingSchema(
                    finding_id=f"qty-{item.item_id}-{row_num}",
                    item_id=item.item_id,
                    row_numbers=[row_num],
                    service_name=item.service_name,
                    issue_category="excess_quantity",
                    severity=severity,
                    explanation=(
                        f"Billed quantity ({qty:g}) exceeds the configured {rule_desc}. "
                        "Verify administration logs or pharmacy dispense records to confirm whether the full quantity was provided."
                    ),
                    original_amount=total,
                    potential_disputed_amount=min(total, disputed) if total > 0 else disputed,
                    rule_id=rule_id,
                    rule_verification_status=ver_status,
                    rule_source_label=src_label,
                    reviewer_status="needs_review",
                )
            )

    return findings


def _detect_non_covered_items(
    items: list[AuditLineItemInputSchema],
    rules: AuditRulesConfigSchema,
) -> list[AuditFindingSchema]:
    findings: list[AuditFindingSchema] = []

    for row_num, item in enumerate(items, start=1):
        _, _, total = _resolve_item_amounts(item)
        norm_name = normalize_service_name(item.service_name)
        cov_rule: CoverageRuleSchema | None = _match_best_keyword_rule(
            norm_name, rules.coverage_rules, "keywords"
        )
        if not cov_rule:
            continue

        status_note = (
            "Illustrative sample exclusion rule (unverified against your specific policy)."
            if cov_rule.verification_status == "illustrative_sample"
            else "Verified coverage schedule rule."
        )

        findings.append(
            AuditFindingSchema(
                finding_id=f"cov-{item.item_id}-{row_num}",
                item_id=item.item_id,
                row_numbers=[row_num],
                service_name=item.service_name,
                issue_category="non_covered_item",
                severity=cov_rule.severity,
                explanation=f"{cov_rule.reason} {status_note}",
                original_amount=total,
                potential_disputed_amount=total,
                rule_id=cov_rule.rule_id,
                rule_verification_status=cov_rule.verification_status,
                rule_source_label=cov_rule.source_label,
                reviewer_status="needs_review",
            )
        )

    return findings


def summarize_reviewer_decisions(
    request: ReviewSummaryRequestSchema,
    db: Session | None = None,
) -> ReviewSummaryResponseSchema:
    """Recompute confirmed, dismissed, needs-review counts and active disputed amounts."""
    confirmed_count = 0
    dismissed_count = 0
    needs_review_count = 0
    confirmed_disputed = 0.0
    active_disputed = 0.0

    for item in request.findings:
        if item.reviewer_status == "confirmed":
            confirmed_count += 1
            confirmed_disputed += item.potential_disputed_amount
            active_disputed += item.potential_disputed_amount
        elif item.reviewer_status == "dismissed":
            dismissed_count += 1
        else:
            needs_review_count += 1
            active_disputed += item.potential_disputed_amount

    resp = ReviewSummaryResponseSchema(
        confirmed_count=confirmed_count,
        dismissed_count=dismissed_count,
        needs_review_count=needs_review_count,
        confirmed_disputed_amount=round(confirmed_disputed, 2),
        active_disputed_amount=round(active_disputed, 2),
    )
    sync_audit_review(
        audit_id=request.audit_id,
        confirmed_count=confirmed_count,
        dismissed_count=dismissed_count,
        needs_review_count=needs_review_count,
        confirmed_disputed_amount=resp.confirmed_disputed_amount,
        active_disputed_amount=resp.active_disputed_amount,
        finding_decisions={item.finding_id: item.reviewer_status for item in request.findings},
        db=db,
    )
    return resp


def run_bill_audit(
    request: AuditRunRequestSchema,
    db: Session | None = None,
) -> AuditRunResponseSchema:
    """Execute duplicate, pricing, quantity, and coverage checks on reviewed bill items."""
    rules = get_active_audit_rules(request.rule_overrides)

    dup_findings = _detect_duplicates(
        request.line_items, request.header.bill_number, request.header.bill_date
    )
    price_findings = _detect_unusual_prices(request.line_items, rules)
    qty_findings = _detect_excess_quantities(request.line_items, rules)
    cov_findings = _detect_non_covered_items(request.line_items, rules)

    all_findings = [*dup_findings, *price_findings, *qty_findings, *cov_findings]

    line_total_sum = round(sum(_resolve_item_amounts(i)[2] for i in request.line_items), 2)
    total_billed = (
        round(request.header.total_amount, 2)
        if request.header.total_amount is not None and request.header.total_amount > 0
        else line_total_sum
    )

    flagged_item_ids = {f.item_id for f in all_findings}
    potential_disputed = round(sum(f.potential_disputed_amount for f in all_findings), 2)

    category_counts: dict[str, int] = {
        "duplicate_charge": len(dup_findings),
        "unusual_price": len(price_findings),
        "excess_quantity": len(qty_findings),
        "non_covered_item": len(cov_findings),
    }

    severity_counts: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    for finding in all_findings:
        severity_counts[finding.severity] = severity_counts.get(finding.severity, 0) + 1

    uses_unverified = any(
        r.verification_status == "illustrative_sample"
        for r in [*rules.reference_prices, *rules.quantity_rules, *rules.coverage_rules]
    )

    summary_metrics = AuditSummaryMetricsSchema(
        total_line_items_audited=len(request.line_items),
        flagged_item_count=len(flagged_item_ids),
        total_findings=len(all_findings),
        total_billed_amount=total_billed,
        potential_disputed_amount=potential_disputed,
        confirmed_disputed_amount=0.0,
        confirmed_count=0,
        dismissed_count=0,
        needs_review_count=len(all_findings),
        category_counts=category_counts,
        severity_counts=severity_counts,
    )

    audit_id = record_audit_run(
        header=request.header,
        summary=summary_metrics,
        findings=all_findings,
        db=db,
        line_items=request.line_items,
        normalized_names={
            item.item_id: normalize_service_name(item.service_name)
            for item in request.line_items
        },
    )

    settings = get_settings()
    return AuditRunResponseSchema(
        audit_id=audit_id,
        currency=rules.default_currency or settings.default_currency,
        currency_symbol=rules.currency_symbol or settings.currency_symbol,
        audit_disclaimer=(
            "Audit flags identify potential billing discrepancies for pre-payment verification and do not "
            "constitute a finding of fraud or final insurance coverage determination. "
            "Illustrative sample INR benchmarks are not verified market prices and should be confirmed against verified payer or hospital schedules."
        ),
        uses_unverified_sample_rules=uses_unverified,
        rules_version=rules.rules_version,
        header=request.header,
        summary=summary_metrics,
        findings=all_findings,
    )
