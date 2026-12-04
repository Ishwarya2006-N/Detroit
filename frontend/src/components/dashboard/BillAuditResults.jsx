import { useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Info,
  ShieldCheck,
  SlidersHorizontal,
  XCircle,
} from 'lucide-react'
import { fetchAuditRules, recalculateAuditReviewSummary } from '../../services/api'
import { formatINR } from '../../utils/currency'

const CATEGORY_LABELS = {
  duplicate_charge: 'Duplicate Charge',
  unusual_price: 'Unusual Price',
  excess_quantity: 'Excess Quantity',
  non_covered_item: 'Non-Covered Item',
}

const SEVERITY_META = {
  high: { label: 'High', className: 'severity-high' },
  medium: { label: 'Medium', className: 'severity-medium' },
  low: { label: 'Low', className: 'severity-low' },
}

const DECISION_META = {
  confirmed: { label: 'Confirmed', className: 'origin-extracted' },
  needs_review: { label: 'Needs Review', className: 'origin-corrected' },
  dismissed: { label: 'Dismissed', className: 'origin-dismissed' },
}

export default function BillAuditResults({
  auditResult,
  searchQuery = '',
  onGoToUpload,
  onFindingsUpdated,
  onGoToDispute,
}) {
  const [findings, setFindings] = useState(() => auditResult?.findings || [])
  const [reviewSummary, setReviewSummary] = useState(() => ({
    confirmed_count: auditResult?.summary?.confirmed_count ?? 0,
    dismissed_count: auditResult?.summary?.dismissed_count ?? 0,
    needs_review_count: auditResult?.summary?.needs_review_count ?? (auditResult?.findings?.length || 0),
    confirmed_disputed_amount: auditResult?.summary?.confirmed_disputed_amount ?? 0,
    active_disputed_amount: auditResult?.summary?.potential_disputed_amount ?? 0,
  }))
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [severityFilter, setSeverityFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [decisionError, setDecisionError] = useState('')

  const [rulesOpen, setRulesOpen] = useState(false)
  const [rulesConfig, setRulesConfig] = useState(null)
  const [rulesError, setRulesError] = useState('')
  const [loadingRules, setLoadingRules] = useState(false)

  const handleToggleRules = async () => {
    const nextOpen = !rulesOpen
    setRulesOpen(nextOpen)
    if (nextOpen && !rulesConfig && !loadingRules) {
      setLoadingRules(true)
      setRulesError('')
      try {
        const data = await fetchAuditRules()
        setRulesConfig(data)
      } catch (err) {
        setRulesError(err instanceof Error ? err.message : 'Unable to load configurable rules.')
      } finally {
        setLoadingRules(false)
      }
    }
  }

  const handleDecisionChange = async (findingId, newDecision) => {
    setDecisionError('')
    const previousFindings = findings
    const updatedFindings = findings.map((f) =>
      f.finding_id === findingId ? { ...f, reviewer_status: newDecision } : f
    )
    setFindings(updatedFindings)

    try {
      const summary = await recalculateAuditReviewSummary(
        updatedFindings.map((f) => ({
          finding_id: f.finding_id,
          potential_disputed_amount: f.potential_disputed_amount,
          reviewer_status: f.reviewer_status,
        })),
        auditResult.audit_id || null
      )
      setReviewSummary(summary)
      if (onFindingsUpdated) {
        onFindingsUpdated(updatedFindings, summary)
      }
    } catch (err) {
      setFindings(previousFindings)
      setDecisionError(err instanceof Error ? err.message : 'Could not update reviewer decision.')
    }
  }

  if (!auditResult) {
    return (
      <section className="card" aria-label="Bill Auditor Empty State">
        <div className="card-header">
          <div>
            <h2 className="card-title">Bill Auditing Engine</h2>
            <p className="card-subtitle">
              Upload a hospital bill, review extracted line items, and run automated duplicate, pricing, quantity, and coverage checks.
            </p>
          </div>
          <button type="button" className="btn-primary" onClick={onGoToUpload}>
            Upload &amp; Review a Bill
          </button>
        </div>
        <div className="upload-status-note">
          No audited bill in the current session yet. Upload a bill or inspect the active configurable rules below.
        </div>
        <div style={{ marginTop: 14 }}>
          <button type="button" className="btn-secondary" onClick={handleToggleRules}>
            <SlidersHorizontal size={15} />
            <span>{rulesOpen ? 'Hide Active Audit Rules' : 'Inspect Configurable Audit Rules'}</span>
          </button>
        </div>
        {rulesOpen && (
          <RulesInspectorPanel
            loading={loadingRules}
            error={rulesError}
            rulesConfig={rulesConfig}
          />
        )}
      </section>
    )
  }

  const normalizedSearch = searchQuery.trim().toLowerCase()
  const filteredFindings = findings.filter((item) => {
    if (categoryFilter !== 'all' && item.issue_category !== categoryFilter) return false
    if (severityFilter !== 'all' && item.severity !== severityFilter) return false
    if (statusFilter !== 'all' && item.reviewer_status !== statusFilter) return false
    if (normalizedSearch) {
      return (
        item.service_name.toLowerCase().includes(normalizedSearch) ||
        item.explanation.toLowerCase().includes(normalizedSearch) ||
        (CATEGORY_LABELS[item.issue_category] || '').toLowerCase().includes(normalizedSearch)
      )
    }
    return true
  })

  return (
    <section className="card audit-results-card" aria-label="Hospital Bill Audit Results">
      <div className="card-header">
        <div>
          <h2 className="card-title">Hospital Bill Audit Results</h2>
          <p className="card-subtitle">
            {auditResult.header?.hospital_name || 'Hospital Statement'}
            {auditResult.header?.bill_number ? ` • Bill #${auditResult.header.bill_number}` : ''}
            {auditResult.header?.bill_date ? ` • Date: ${auditResult.header.bill_date}` : ''}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          {auditResult.uses_unverified_sample_rules && (
            <span className="origin-pill origin-corrected">
              Illustrative Sample Rules Active (Unverified)
            </span>
          )}
          <button type="button" className="btn-secondary" onClick={handleToggleRules}>
            <SlidersHorizontal size={15} />
            <span>{rulesOpen ? 'Hide Audit Rules' : 'View Audit Rules'}</span>
            {rulesOpen ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </button>
          {onGoToDispute && (
            <button type="button" className="btn-primary" onClick={onGoToDispute}>
              <span>Generate Dispute Letter</span>
            </button>
          )}
        </div>
      </div>

      {/* Transparency & Non-Accusatory Disclaimer */}
      <div className="extraction-banner banner-warning" role="note" style={{ marginBottom: 18 }}>
        <div className="extraction-banner-main">
          <Info size={18} style={{ flexShrink: 0 }} />
          <div>
            <strong>Pre-Payment Review Notice:</strong> {auditResult.audit_disclaimer}
          </div>
        </div>
      </div>

      {/* Audit Summary KPI Strip */}
      <div className="audit-kpi-strip">
        <div className="audit-stat-box">
          <span className="audit-stat-label">Total Billed Amount (₹)</span>
          <strong className="audit-stat-value tabular-nums">
            {formatINR(auditResult.summary.total_billed_amount)}
          </strong>
          <span className="audit-stat-sub">
            {auditResult.summary.total_line_items_audited} line items audited ({auditResult.currency || 'INR'})
          </span>
        </div>

        <div className="audit-stat-box">
          <span className="audit-stat-label">Flagged Items &amp; Findings</span>
          <strong className="audit-stat-value tabular-nums">
            {auditResult.summary.flagged_item_count} item{auditResult.summary.flagged_item_count === 1 ? '' : 's'}
          </strong>
          <span className="audit-stat-sub">
            {auditResult.summary.total_findings} total finding{auditResult.summary.total_findings === 1 ? '' : 's'}
          </span>
        </div>

        <div className="audit-stat-box">
          <span className="audit-stat-label">Active Disputed Amount (₹)</span>
          <strong className="audit-stat-value tabular-nums" style={{ color: '#0f766e' }}>
            {formatINR(reviewSummary.active_disputed_amount)}
          </strong>
          <span className="audit-stat-sub">Excludes dismissed findings</span>
        </div>

        <div className="audit-stat-box">
          <span className="audit-stat-label">Confirmed Disputed (₹)</span>
          <strong className="audit-stat-value tabular-nums" style={{ color: '#0284c7' }}>
            {formatINR(reviewSummary.confirmed_disputed_amount)}
          </strong>
          <span className="audit-stat-sub">
            {reviewSummary.confirmed_count} confirmed • {reviewSummary.needs_review_count} review •{' '}
            {reviewSummary.dismissed_count} dismissed
          </span>
        </div>
      </div>

      {/* Filters */}
      <div className="audit-filter-bar">
        <div className="audit-filter-group">
          <label htmlFor="filter-category">Category</label>
          <select
            id="filter-category"
            className="audit-select"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="all">All Categories ({findings.length})</option>
            <option value="duplicate_charge">
              Duplicate Charge ({auditResult.summary.category_counts.duplicate_charge || 0})
            </option>
            <option value="unusual_price">
              Unusual Price ({auditResult.summary.category_counts.unusual_price || 0})
            </option>
            <option value="excess_quantity">
              Excess Quantity ({auditResult.summary.category_counts.excess_quantity || 0})
            </option>
            <option value="non_covered_item">
              Non-Covered Item ({auditResult.summary.category_counts.non_covered_item || 0})
            </option>
          </select>
        </div>

        <div className="audit-filter-group">
          <label htmlFor="filter-severity">Severity</label>
          <select
            id="filter-severity"
            className="audit-select"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
          >
            <option value="all">All Severities</option>
            <option value="high">High ({auditResult.summary.severity_counts.high || 0})</option>
            <option value="medium">Medium ({auditResult.summary.severity_counts.medium || 0})</option>
            <option value="low">Low ({auditResult.summary.severity_counts.low || 0})</option>
          </select>
        </div>

        <div className="audit-filter-group">
          <label htmlFor="filter-status">Reviewer Status</label>
          <select
            id="filter-status"
            className="audit-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">All Decisions</option>
            <option value="needs_review">Needs Review ({reviewSummary.needs_review_count})</option>
            <option value="confirmed">Confirmed ({reviewSummary.confirmed_count})</option>
            <option value="dismissed">Dismissed ({reviewSummary.dismissed_count})</option>
          </select>
        </div>
      </div>

      {decisionError && (
        <div className="upload-error-note" style={{ marginBottom: 14 }}>
          {decisionError}
        </div>
      )}

      {/* Findings List */}
      {findings.length === 0 ? (
        <div className="extraction-banner banner-success" style={{ marginTop: 12 }}>
          <div className="extraction-banner-main">
            <ShieldCheck size={18} />
            <div>
              <strong>No billing discrepancies matched active audit rules.</strong>
              <p style={{ marginTop: 4, fontSize: '0.84rem' }}>
                All reviewed line items passed duplicate, reference price, quantity threshold, and coverage exclusion checks.
              </p>
            </div>
          </div>
        </div>
      ) : (
        <div className="table-scroll">
          <table className="audit-table">
            <thead>
              <tr>
                <th>Flagged Item</th>
                <th>Issue Category &amp; Severity</th>
                <th>Explanation &amp; Rule Basis</th>
                <th>Original Amt (₹)</th>
                <th>Potential Disputed (₹)</th>
                <th>Reviewer Decision</th>
              </tr>
            </thead>
            <tbody>
              {filteredFindings.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', padding: 26, color: '#64748b' }}>
                    No findings match the selected filters.
                  </td>
                </tr>
              ) : (
                filteredFindings.map((finding) => {
                  const sev = SEVERITY_META[finding.severity] || SEVERITY_META.medium
                  const dec = DECISION_META[finding.reviewer_status] || DECISION_META.needs_review
                  const isDismissed = finding.reviewer_status === 'dismissed'

                  return (
                    <tr key={finding.finding_id} className={isDismissed ? 'row-dismissed' : ''}>
                      <td style={{ minWidth: 180 }}>
                        <div className="case-id">{finding.service_name}</div>
                        <div className="case-sub">
                          Row{finding.row_numbers.length > 1 ? 's' : ''} #
                          {finding.row_numbers.join(', #')}
                        </div>
                      </td>
                      <td style={{ minWidth: 165 }}>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-start' }}>
                          <span className="pill-tag">
                            {CATEGORY_LABELS[finding.issue_category] || finding.issue_category}
                          </span>
                          <span className={`severity-pill ${sev.className}`}>
                            <AlertTriangle size={12} />
                            {sev.label} Severity
                          </span>
                        </div>
                      </td>
                      <td style={{ minWidth: 280, maxWidth: 420 }}>
                        <p style={{ fontSize: '0.83rem', color: '#334155', lineHeight: 1.5 }}>
                          {finding.explanation}
                        </p>
                        <div style={{ marginTop: 6 }}>
                          <span
                            className={`origin-pill ${
                              finding.rule_verification_status === 'verified_reference'
                                ? 'origin-extracted'
                                : finding.rule_verification_status === 'deterministic_check'
                                  ? 'origin-manual'
                                  : 'origin-corrected'
                            }`}
                          >
                            {finding.rule_source_label}
                          </span>
                        </div>
                      </td>
                      <td className="tabular-nums" style={{ fontWeight: 600 }}>
                        {formatINR(finding.original_amount)}
                      </td>
                      <td
                        className="tabular-nums"
                        style={{
                          fontWeight: 700,
                          color: isDismissed ? '#94a3b8' : '#0f766e',
                          textDecoration: isDismissed ? 'line-through' : 'none',
                        }}
                      >
                        {formatINR(finding.potential_disputed_amount)}
                      </td>
                      <td style={{ minWidth: 215 }}>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                          <span className={`origin-pill ${dec.className}`} style={{ width: 'fit-content' }}>
                            {dec.label}
                          </span>
                          <div className="decision-btn-group">
                            <button
                              type="button"
                              className={`decision-btn ${finding.reviewer_status === 'confirmed' ? 'active-confirm' : ''}`}
                              onClick={() => handleDecisionChange(finding.finding_id, 'confirmed')}
                            >
                              <CheckCircle2 size={13} />
                              Confirm
                            </button>
                            <button
                              type="button"
                              className={`decision-btn ${finding.reviewer_status === 'needs_review' ? 'active-review' : ''}`}
                              onClick={() => handleDecisionChange(finding.finding_id, 'needs_review')}
                            >
                              <Clock size={13} />
                              Review
                            </button>
                            <button
                              type="button"
                              className={`decision-btn ${finding.reviewer_status === 'dismissed' ? 'active-dismiss' : ''}`}
                              onClick={() => handleDecisionChange(finding.finding_id, 'dismissed')}
                            >
                              <XCircle size={13} />
                              Dismiss
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {rulesOpen && (
        <RulesInspectorPanel
          loading={loadingRules}
          error={rulesError}
          rulesConfig={rulesConfig}
        />
      )}
    </section>
  )
}

function RulesInspectorPanel({ loading, error, rulesConfig }) {
  return (
    <div className="rules-inspector">
      <div className="review-section-header">
        <div>
          <h3>Configurable Audit Rules</h3>
          <p className="card-subtitle">
            Active reference prices, quantity thresholds, and coverage exclusions loaded from FastAPI.
          </p>
        </div>
      </div>

      {loading && <p className="case-sub">Loading configurable rules...</p>}
      {error && <div className="upload-error-note">{error}</div>}
      {rulesConfig && (
        <>
          <div className="upload-status-note" style={{ marginBottom: 14 }}>
            {rulesConfig.default_rules_notice}
          </div>
          <div className="rules-grid">
            <div className="bill-field-card">
              <div className="bill-field-label">
                Reference Price Benchmarks ({rulesConfig.reference_prices.length} • {rulesConfig.default_currency || 'INR'})
              </div>
              <div className="rules-list">
                {rulesConfig.reference_prices.map((r) => (
                  <div key={r.rule_id} className="rules-row">
                    <span>{r.canonical_name}</span>
                    <span className="tabular-nums">
                      {formatINR(r.reference_unit_price)} ({r.max_expected_multiplier}x) •{' '}
                      <em>
                        {r.verification_status === 'verified_reference'
                          ? 'Verified'
                          : 'Illustrative Sample (Not Verified Market Price)'}
                      </em>
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="bill-field-card">
              <div className="bill-field-label">
                Quantity &amp; Coverage Rules (Default Max Qty: {rulesConfig.global_max_quantity})
              </div>
              <div className="rules-list">
                {rulesConfig.quantity_rules.map((q) => (
                  <div key={q.rule_id} className="rules-row">
                    <span>{q.category}</span>
                    <span className="tabular-nums">
                      Max {q.max_expected_quantity} •{' '}
                      <em>{q.verification_status === 'verified_reference' ? 'Verified' : 'Sample (Unverified)'}</em>
                    </span>
                  </div>
                ))}
                {rulesConfig.coverage_rules.map((c) => (
                  <div key={c.rule_id} className="rules-row">
                    <span>{c.category}</span>
                    <span>
                      {c.severity.toUpperCase()} •{' '}
                      <em>{c.verification_status === 'verified_reference' ? 'Verified' : 'Sample (Unverified)'}</em>
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
