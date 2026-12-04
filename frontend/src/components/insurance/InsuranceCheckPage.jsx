import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  FileCheck2,
  Info,
  Loader2,
  Shield,
  ShieldCheck,
  UploadCloud,
} from 'lucide-react'
import {
  fetchInsuranceProviders,
  runInsuranceCheck,
  submitInsuranceReviewOverrides,
  validateInsurancePolicy,
} from '../../services/api'
import { formatINR } from '../../utils/currency'

const COVERAGE_STATUS_OPTIONS = [
  'Covered',
  'Partially Covered',
  'Not Covered',
  'Requires Manual Verification',
]

function getCoverageBadgeClass(status) {
  switch (status) {
    case 'Covered':
      return 'origin-extracted'
    case 'Partially Covered':
      return 'origin-corrected'
    case 'Not Covered':
      return 'origin-missing'
    default:
      return 'origin-manual'
  }
}

function getCheckStatusClass(status) {
  switch (status) {
    case 'pass':
      return 'origin-extracted'
    case 'warning':
      return 'origin-corrected'
    case 'fail':
      return 'origin-missing'
    default:
      return 'origin-manual'
  }
}

function getCheckStatusLabel(status) {
  switch (status) {
    case 'pass':
      return 'Passed'
    case 'warning':
      return 'Attention'
    case 'fail':
      return 'Outside Policy'
    default:
      return 'Requires Manual Verification'
  }
}

export default function InsuranceCheckPage({
  reviewedBill,
  auditId = null,
  coverageResult,
  onCoverageComplete,
  onGoToUpload,
  searchQuery = '',
}) {
  const [providersMeta, setProvidersMeta] = useState(null)
  const [selectedProviderOption, setSelectedProviderOption] = useState('')
  const [formState, setFormState] = useState({
    provider_name: '',
    policy_number: '',
    policy_type: 'Family Floater',
    sum_insured: '',
    policy_start_date: '',
    policy_expiry_date: '',
    network_status: 'in_network',
    copay_percentage: '10',
    deductible_amount: '0',
    pre_auth_confirmed: false,
    is_emergency: false,
  })

  const [policyValidation, setPolicyValidation] = useState(null)
  const [formError, setFormError] = useState('')
  const [isValidating, setIsValidating] = useState(false)
  const [isChecking, setIsChecking] = useState(false)
  const [isUpdatingReview, setIsUpdatingReview] = useState(false)

  useEffect(() => {
    let cancelled = false
    fetchInsuranceProviders()
      .then((data) => {
        if (cancelled) return
        setProvidersMeta(data)
      })
      .catch(() => {
        // Fallback options remain usable even if metadata endpoint is temporarily offline
      })
    return () => {
      cancelled = true
    }
  }, [])

  const updateField = (field, value) => {
    setFormError('')
    setPolicyValidation(null)
    setFormState((prev) => ({ ...prev, [field]: value }))
  }

  const handleProviderSelect = (value) => {
    setSelectedProviderOption(value)
    if (value === 'Other / Custom Insurer') {
      updateField('provider_name', '')
    } else {
      updateField('provider_name', value)
    }
  }

  const buildPolicyPayload = () => {
    const parseOptNum = (raw) => {
      const trimmed = String(raw ?? '').trim()
      if (!trimmed) return null
      const num = Number(trimmed)
      return Number.isFinite(num) ? num : NaN
    }

    const sumInsured = parseOptNum(formState.sum_insured)
    const copayPct = parseOptNum(formState.copay_percentage)
    const deductible = parseOptNum(formState.deductible_amount)

    if (Number.isNaN(sumInsured) || (sumInsured !== null && sumInsured < 0)) {
      return { error: 'Sum Insured (₹) must be a valid non-negative number.' }
    }
    if (Number.isNaN(copayPct) || (copayPct !== null && (copayPct < 0 || copayPct > 100))) {
      return { error: 'Co-payment Percentage must be between 0 and 100.' }
    }
    if (Number.isNaN(deductible) || (deductible !== null && deductible < 0)) {
      return { error: 'Deductible Amount (₹) must be a valid non-negative number.' }
    }

    return {
      policy: {
        provider_name: formState.provider_name.trim() || null,
        policy_number: formState.policy_number.trim() || null,
        policy_type: formState.policy_type || null,
        sum_insured: sumInsured,
        policy_start_date: formState.policy_start_date || null,
        policy_expiry_date: formState.policy_expiry_date || null,
        network_status: formState.network_status,
        copay_percentage: copayPct ?? 0,
        deductible_amount: deductible ?? 0,
        pre_auth_confirmed: formState.pre_auth_confirmed,
        is_emergency: formState.is_emergency,
      },
    }
  }

  const handleValidatePolicy = async () => {
    const built = buildPolicyPayload()
    if (built.error) {
      setFormError(built.error)
      return
    }
    setFormError('')
    setIsValidating(true)
    try {
      const res = await validateInsurancePolicy(built.policy)
      setPolicyValidation(res)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Policy validation failed.')
    } finally {
      setIsValidating(false)
    }
  }

  const handleRunCoverageCheck = async () => {
    if (!reviewedBill?.line_items?.length) {
      setFormError('Upload and confirm a hospital bill first before running coverage verification.')
      return
    }
    const built = buildPolicyPayload()
    if (built.error) {
      setFormError(built.error)
      return
    }
    setFormError('')
    setIsChecking(true)
    try {
      const res = await runInsuranceCheck({
        policy: built.policy,
        header: reviewedBill.header,
        line_items: reviewedBill.line_items,
        audit_id: auditId || null,
      })
      onCoverageComplete(res)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Coverage verification failed.')
    } finally {
      setIsChecking(false)
    }
  }

  const handleManualOverride = async (itemId, newStatus, customEligibleAmount = null) => {
    if (!coverageResult || !reviewedBill) return
    const built = buildPolicyPayload()
    if (built.error) {
      setFormError(built.error)
      return
    }
    setIsUpdatingReview(true)
    setFormError('')
    try {
      const updated = await submitInsuranceReviewOverrides({
        policy: built.policy,
        header: reviewedBill.header,
        breakdown: coverageResult.breakdown,
        audit_id: auditId || null,
        overrides: [
          {
            item_id: itemId,
            coverage_status: newStatus,
            eligible_amount: customEligibleAmount,
          },
        ],
      })
      onCoverageComplete(updated)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Failed to update coverage decision.')
    } finally {
      setIsUpdatingReview(false)
    }
  }

  const billTotalDisplay = reviewedBill
    ? reviewedBill.header?.total_amount ??
      reviewedBill.line_items.reduce((acc, item) => acc + Number(item.total_amount ?? 0), 0)
    : 0

  const normalizedSearch = searchQuery.trim().toLowerCase()
  const filteredBreakdown = (coverageResult?.breakdown || []).filter((row) => {
    if (!normalizedSearch) return true
    return (
      row.service_name.toLowerCase().includes(normalizedSearch) ||
      row.coverage_status.toLowerCase().includes(normalizedSearch) ||
      row.explanation.toLowerCase().includes(normalizedSearch)
    )
  })

  const providerList = providersMeta?.providers || [
    { provider_id: 'star', name: 'Star Health Insurance (Illustrative Sample)' },
    { provider_id: 'hdfc', name: 'HDFC ERGO Health (Illustrative Sample)' },
    { provider_id: 'icici', name: 'ICICI Lombard Health (Illustrative Sample)' },
    { provider_id: 'other', name: 'Other / Custom Insurer' },
  ]
  const policyTypes = providersMeta?.policy_types || [
    'Individual Health',
    'Family Floater',
    'Corporate Group',
    'Senior Citizen',
    'Top-Up / Super Top-Up',
    'Not Specified',
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      {/* Safety & Accuracy Disclaimer */}
      <div className="extraction-banner banner-warning" role="note" style={{ marginBottom: 0 }}>
        <div className="extraction-banner-main">
          <Info size={18} style={{ flexShrink: 0 }} />
          <div>
            <strong>Estimated Coverage Notice:</strong>{' '}
            {providersMeta?.policy_rules_notice ||
              'Coverage estimates use illustrative sample policy rules in INR (₹) and do NOT represent live insurer integrations or official claim approval.'}
          </div>
        </div>
      </div>

      {/* Reviewed Bill Context */}
      <section className="card" aria-label="Reviewed Hospital Bill Context">
        <div className="card-header" style={{ marginBottom: 10 }}>
          <div>
            <h2 className="card-title">Reviewed Hospital Bill for Coverage Check</h2>
            <p className="card-subtitle">
              {reviewedBill
                ? `${reviewedBill.header?.hospital_name || 'Hospital Statement'}${
                    reviewedBill.header?.bill_number ? ` • Bill #${reviewedBill.header.bill_number}` : ''
                  }${reviewedBill.header?.bill_date ? ` • Date: ${reviewedBill.header.bill_date}` : ''} • ${
                    reviewedBill.line_items.length
                  } line item(s) • Total: ${formatINR(billTotalDisplay)}`
                : 'No reviewed hospital bill loaded in the current session yet.'}
            </p>
          </div>
          <button type="button" className="btn-secondary" onClick={onGoToUpload}>
            <UploadCloud size={15} />
            <span>{reviewedBill ? 'Change / Edit Bill' : 'Upload & Review Bill'}</span>
          </button>
        </div>
      </section>

      {/* Insurance Policy Input Form */}
      <section className="card" aria-label="Insurance Policy Details Form">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <FileCheck2 size={19} color="#0d9488" />
              <span>Insurance Policy Details</span>
            </h2>
            <p className="card-subtitle">
              Enter your policy terms in INR (₹). Missing fields will automatically mark coverage as{' '}
              <strong>Requires Manual Verification</strong>.
            </p>
          </div>
          <span className="pill-tag pill-tag-teal">INR (₹) Policy Check</span>
        </div>

        <div className="insurance-form-grid">
          <div className="bill-field-card">
            <label htmlFor="ins-provider-select" className="bill-field-label">
              Insurance Provider Name
            </label>
            <select
              id="ins-provider-select"
              className="bill-input"
              value={selectedProviderOption}
              onChange={(e) => handleProviderSelect(e.target.value)}
            >
              <option value="">Select sample provider or enter below...</option>
              {providerList.map((p) => (
                <option key={p.provider_id} value={p.name}>
                  {p.name}
                </option>
              ))}
            </select>
            <input
              type="text"
              className="bill-input"
              placeholder="Or type insurer name..."
              value={formState.provider_name}
              aria-label="Insurance Provider Name text"
              onChange={(e) => updateField('provider_name', e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-policy-number" className="bill-field-label">
              Policy Number
            </label>
            <input
              id="ins-policy-number"
              type="text"
              className="bill-input"
              placeholder="e.g. POL-2026-88421"
              value={formState.policy_number}
              onChange={(e) => updateField('policy_number', e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-policy-type" className="bill-field-label">
              Policy Type
            </label>
            <select
              id="ins-policy-type"
              className="bill-input"
              value={formState.policy_type}
              onChange={(e) => updateField('policy_type', e.target.value)}
            >
              {policyTypes.map((pt) => (
                <option key={pt} value={pt}>
                  {pt}
                </option>
              ))}
            </select>
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-sum-insured" className="bill-field-label">
              Sum Insured (₹)
            </label>
            <input
              id="ins-sum-insured"
              type="number"
              min="0"
              step="100"
              className="bill-input tabular-nums"
              placeholder="e.g. 500000"
              value={formState.sum_insured}
              onChange={(e) => updateField('sum_insured', e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-start-date" className="bill-field-label">
              Policy Start Date
            </label>
            <input
              id="ins-start-date"
              type="date"
              className="bill-input"
              value={formState.policy_start_date}
              onChange={(e) => updateField('policy_start_date', e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-expiry-date" className="bill-field-label">
              Policy Expiry Date
            </label>
            <input
              id="ins-expiry-date"
              type="date"
              className="bill-input"
              value={formState.policy_expiry_date}
              onChange={(e) => updateField('policy_expiry_date', e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-network-status" className="bill-field-label">
              Hospital Network Status
            </label>
            <select
              id="ins-network-status"
              className="bill-input"
              value={formState.network_status}
              onChange={(e) => updateField('network_status', e.target.value)}
            >
              <option value="in_network">In-Network (Cashless Eligible)</option>
              <option value="out_of_network">Out-of-Network (Reimbursement)</option>
              <option value="unknown">Unknown / Unverified</option>
            </select>
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-copay" className="bill-field-label">
              Co-payment Percentage (%)
            </label>
            <input
              id="ins-copay"
              type="number"
              min="0"
              max="100"
              step="1"
              className="bill-input tabular-nums"
              placeholder="0 - 100"
              value={formState.copay_percentage}
              onChange={(e) => updateField('copay_percentage', e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="ins-deductible" className="bill-field-label">
              Deductible Amount (₹)
            </label>
            <input
              id="ins-deductible"
              type="number"
              min="0"
              step="100"
              className="bill-input tabular-nums"
              placeholder="e.g. 5000"
              value={formState.deductible_amount}
              onChange={(e) => updateField('deductible_amount', e.target.value)}
            />
          </div>
        </div>

        <div className="insurance-toggles-row">
          <label className="insurance-checkbox">
            <input
              type="checkbox"
              checked={formState.pre_auth_confirmed}
              onChange={(e) => updateField('pre_auth_confirmed', e.target.checked)}
            />
            <span>Pre-authorization confirmed for high-value procedures/admissions</span>
          </label>
          <label className="insurance-checkbox">
            <input
              type="checkbox"
              checked={formState.is_emergency}
              onChange={(e) => updateField('is_emergency', e.target.checked)}
            />
            <span>Emergency / accidental hospitalization</span>
          </label>
        </div>

        {formError && (
          <div className="upload-error-note" style={{ marginTop: 14 }}>
            {formError}
          </div>
        )}

        {policyValidation && (
          <div
            className={`extraction-banner ${policyValidation.is_complete ? 'banner-success' : 'banner-warning'}`}
            style={{ marginTop: 14, marginBottom: 0 }}
          >
            <div className="extraction-banner-main">
              {policyValidation.is_complete ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
              <div>
                <strong>
                  {policyValidation.is_complete
                    ? 'Policy details validated and complete for coverage estimation.'
                    : `Policy incomplete — missing: ${policyValidation.missing_fields
                        .map((f) => f.replace(/_/g, ' '))
                        .join(', ')}.`}
                </strong>
                {policyValidation.validation_warnings?.length > 0 && (
                  <ul className="extraction-warning-list">
                    {policyValidation.validation_warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}

        <div className="review-footer">
          <div className="privacy-note">
            <Shield size={15} color="#0d9488" />
            <span>Policy and bill evaluations execute in memory with no sensitive data logged.</span>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-secondary"
              disabled={isValidating || isChecking}
              onClick={handleValidatePolicy}
            >
              {isValidating ? 'Validating...' : 'Validate Policy Details'}
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={isChecking || !reviewedBill?.line_items?.length}
              onClick={handleRunCoverageCheck}
            >
              {isChecking ? (
                <>
                  <Loader2 size={16} className="spin-icon" />
                  <span>Analyzing Coverage...</span>
                </>
              ) : (
                <>
                  <ShieldCheck size={16} />
                  <span>Run Coverage Verification</span>
                </>
              )}
            </button>
          </div>
        </div>
      </section>

      {/* Coverage Results Dashboard & Breakdown Table */}
      {coverageResult && (
        <section className="card audit-results-card" aria-label="Insurance Coverage Results">
          <div className="card-header">
            <div>
              <h2 className="card-title">Estimated Insurance Coverage Dashboard</h2>
              <p className="card-subtitle">{coverageResult.disclaimer}</p>
            </div>
            <span className={`origin-pill ${getCoverageBadgeClass(coverageResult.summary.coverage_status)}`}>
              {coverageResult.summary.coverage_status}
            </span>
          </div>

          {/* 6 Summary Cards */}
          <div className="insurance-summary-grid">
            <div className="audit-stat-box">
              <span className="audit-stat-label">Total Hospital Bill</span>
              <strong className="audit-stat-value tabular-nums">
                {formatINR(coverageResult.summary.total_hospital_bill)}
              </strong>
              <span className="audit-stat-sub">Reviewed statement total</span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Estimated Covered Amount</span>
              <strong className="audit-stat-value tabular-nums" style={{ color: '#0f766e' }}>
                {formatINR(coverageResult.summary.estimated_covered_amount)}
              </strong>
              <span className="audit-stat-sub">Subject to insurer approval</span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Estimated Non-Covered</span>
              <strong className="audit-stat-value tabular-nums" style={{ color: '#991b1b' }}>
                {formatINR(coverageResult.summary.estimated_non_covered_amount)}
              </strong>
              <span className="audit-stat-sub">Excluded or unverified items</span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Patient Payable Amount</span>
              <strong className="audit-stat-value tabular-nums" style={{ color: '#0b1f3a' }}>
                {formatINR(coverageResult.summary.patient_payable_amount)}
              </strong>
              <span className="audit-stat-sub">
                Deductible {formatINR(coverageResult.summary.deductible_applied)} + Co-pay{' '}
                {formatINR(coverageResult.summary.copay_applied)}
                {coverageResult.summary.sum_insured_shortfall > 0
                  ? ` + Shortfall ${formatINR(coverageResult.summary.sum_insured_shortfall)}`
                  : ''}
              </span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Remaining Insurance Balance</span>
              <strong className="audit-stat-value tabular-nums" style={{ color: '#0284c7' }}>
                {coverageResult.summary.remaining_insurance_balance !== null
                  ? formatINR(coverageResult.summary.remaining_insurance_balance)
                  : 'Requires Verification'}
              </strong>
              <span className="audit-stat-sub">
                {coverageResult.summary.sum_insured_shortfall > 0
                  ? `Shortfall: ${formatINR(coverageResult.summary.sum_insured_shortfall)}`
                  : 'Estimated post-claim balance'}
              </span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Coverage Status</span>
              <div style={{ marginTop: 4 }}>
                <span className={`origin-pill ${getCoverageBadgeClass(coverageResult.summary.coverage_status)}`}>
                  {coverageResult.summary.coverage_status}
                </span>
              </div>
              <span className="audit-stat-sub" style={{ marginTop: 4 }}>
                Illustrative estimation only
              </span>
            </div>
          </div>

          {/* Policy Checks Strip */}
          <div className="review-section-header" style={{ marginTop: 10 }}>
            <h3>Policy &amp; Eligibility Checks</h3>
          </div>
          <div className="checks-grid">
            {coverageResult.checks.map((chk) => (
              <div key={chk.check_key} className="bill-field-card">
                <div className="bill-field-top">
                  <span className="bill-field-label">{chk.title}</span>
                  <span className={`origin-pill ${getCheckStatusClass(chk.status)}`}>
                    {getCheckStatusLabel(chk.status)}
                  </span>
                </div>
                <p style={{ fontSize: '0.82rem', color: '#475569', lineHeight: 1.45 }}>{chk.detail}</p>
              </div>
            ))}
          </div>

          {/* Coverage Breakdown Table */}
          <div className="review-section-header" style={{ marginTop: 22 }}>
            <div>
              <h3>Coverage Breakdown by Line Item ({coverageResult.breakdown.length})</h3>
              <p className="card-subtitle">
                Manually adjust any item&apos;s coverage decision below to recalculate estimated totals.
              </p>
            </div>
            {isUpdatingReview && (
              <span className="origin-pill origin-manual">
                <Loader2 size={12} className="spin-icon" />
                Recalculating...
              </span>
            )}
          </div>

          <div className="table-scroll">
            <table className="audit-table">
              <thead>
                <tr>
                  <th>Service / Medicine Name</th>
                  <th>Billed Amount (₹)</th>
                  <th>Coverage Status</th>
                  <th>Eligible Amount (₹)</th>
                  <th>Patient Payable (₹)</th>
                  <th>Explanation</th>
                  <th>Update Decision</th>
                </tr>
              </thead>
              <tbody>
                {filteredBreakdown.length === 0 ? (
                  <tr>
                    <td colSpan={7} style={{ textAlign: 'center', padding: 24, color: '#64748b' }}>
                      No line items match &ldquo;{searchQuery}&rdquo;.
                    </td>
                  </tr>
                ) : (
                  filteredBreakdown.map((row) => (
                    <tr key={row.item_id}>
                      <td style={{ minWidth: 185 }}>
                        <div className="case-id">{row.service_name}</div>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                          {row.pre_auth_required && (
                            <span className="origin-pill origin-corrected">Pre-Auth Flag</span>
                          )}
                          {row.reviewer_overridden && (
                            <span className="origin-pill origin-manual">Reviewer Updated</span>
                          )}
                        </div>
                      </td>
                      <td className="tabular-nums" style={{ fontWeight: 600 }}>
                        {formatINR(row.billed_amount)}
                      </td>
                      <td>
                        <span className={`origin-pill ${getCoverageBadgeClass(row.coverage_status)}`}>
                          {row.coverage_status}
                        </span>
                      </td>
                      <td className="tabular-nums" style={{ fontWeight: 700, color: '#0f766e' }}>
                        {formatINR(row.eligible_amount)}
                      </td>
                      <td className="tabular-nums" style={{ fontWeight: 700, color: '#0b1f3a' }}>
                        {formatINR(row.patient_payable)}
                      </td>
                      <td style={{ minWidth: 240, maxWidth: 360 }}>
                        <p style={{ fontSize: '0.82rem', color: '#334155', lineHeight: 1.45 }}>
                          {row.explanation}
                        </p>
                      </td>
                      <td style={{ minWidth: 190 }}>
                        <select
                          className="audit-select"
                          style={{ width: '100%' }}
                          value={row.coverage_status}
                          disabled={isUpdatingReview}
                          aria-label={`Update coverage status for ${row.service_name}`}
                          onChange={(e) => handleManualOverride(row.item_id, e.target.value)}
                        >
                          {COVERAGE_STATUS_OPTIONS.map((opt) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
