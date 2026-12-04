import { useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Edit3,
  Eye,
  FileText,
  Info,
  Loader2,
  Lock,
  Save,
  Shield,
  Sparkles,
} from 'lucide-react'
import {
  approveDisputeLetter,
  downloadDisputeLetterPdf,
  generateDisputeLetter,
  updateDisputeLetter,
} from '../../services/api'
import { formatINR } from '../../utils/currency'

const CATEGORY_LABELS = {
  duplicate_charge: 'Duplicate Charge',
  unusual_price: 'Unusual Price',
  excess_quantity: 'Excess Quantity',
  non_covered_item: 'Non-Covered Item',
}

export default function DisputeLettersPage({
  reviewedBill,
  auditResult,
  coverageResult,
  disputeLetter,
  onDisputeChange,
  onGoToUpload,
}) {
  const [patientForm, setPatientForm] = useState({
    patient_name: '',
    patient_id: '',
    contact_info: '',
    insurer_name: '',
    policy_number: '',
  })
  const [includeNeedsReview, setIncludeNeedsReview] = useState(true)

  const [editRecipient, setEditRecipient] = useState(disputeLetter?.recipient || '')
  const [editSubject, setEditSubject] = useState(disputeLetter?.subject || '')
  const [editBody, setEditBody] = useState(disputeLetter?.letter_body || '')
  const [viewMode, setViewMode] = useState('split') // 'split' | 'edit' | 'preview'

  const [isGenerating, setIsGenerating] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [isApproving, setIsApproving] = useState(false)
  const [isDownloading, setIsDownloading] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  const syncEditorFields = (record) => {
    setEditRecipient(record?.recipient || '')
    setEditSubject(record?.subject || '')
    setEditBody(record?.letter_body || '')
  }

  const activeHeader = auditResult?.header || reviewedBill?.header || {
    hospital_name: null,
    bill_number: null,
    bill_date: null,
    total_amount: coverageResult?.summary?.total_hospital_bill ?? null,
  }

  const activeFindings = auditResult?.findings || []
  const confirmedCount = activeFindings.filter((f) => f.reviewer_status === 'confirmed').length
  const needsReviewCount = activeFindings.filter((f) => f.reviewer_status === 'needs_review').length
  const dismissedCount = activeFindings.filter((f) => f.reviewer_status === 'dismissed').length

  const handleGenerate = async () => {
    setErrorMsg('')
    setSuccessMsg('')
    setIsGenerating(true)
    try {
      const payload = {
        audit_id: auditResult?.audit_id || null,
        header: {
          hospital_name: activeHeader.hospital_name || null,
          bill_number: activeHeader.bill_number || null,
          bill_date: activeHeader.bill_date || null,
          total_amount:
            activeHeader.total_amount ??
            auditResult?.summary?.total_billed_amount ??
            coverageResult?.summary?.total_hospital_bill ??
            null,
        },
        patient: {
          patient_name: patientForm.patient_name.trim() || null,
          patient_id: patientForm.patient_id.trim() || null,
          contact_info: patientForm.contact_info.trim() || null,
          insurer_name: patientForm.insurer_name.trim() || null,
          policy_number: patientForm.policy_number.trim() || null,
        },
        findings: activeFindings,
        insurance: coverageResult
          ? {
              coverage_status: coverageResult.summary.coverage_status,
              total_hospital_bill: coverageResult.summary.total_hospital_bill,
              estimated_covered_amount: coverageResult.summary.estimated_covered_amount,
              estimated_non_covered_amount: coverageResult.summary.estimated_non_covered_amount,
              patient_payable_amount: coverageResult.summary.patient_payable_amount,
              policy_complete: coverageResult.policy_complete,
              breakdown: coverageResult.breakdown,
            }
          : null,
        include_needs_review: includeNeedsReview,
      }

      const created = await generateDisputeLetter(payload)
      onDisputeChange(created)
      syncEditorFields(created)
      setSuccessMsg(`Generated draft ${created.dispute_id}. Review and edit before approving.`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to generate dispute letter.')
    } finally {
      setIsGenerating(false)
    }
  }

  const hasUnsavedChanges =
    Boolean(disputeLetter) &&
    (editRecipient !== disputeLetter.recipient ||
      editSubject !== disputeLetter.subject ||
      editBody !== disputeLetter.letter_body)

  const handleSaveDraft = async () => {
    if (!disputeLetter || disputeLetter.status === 'Approved') return
    setErrorMsg('')
    setSuccessMsg('')
    setIsSaving(true)
    try {
      const updated = await updateDisputeLetter(disputeLetter.dispute_id, {
        recipient: editRecipient,
        subject: editSubject,
        letter_body: editBody,
      })
      onDisputeChange(updated)
      syncEditorFields(updated)
      setSuccessMsg('Draft changes saved.')
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save draft changes.')
    } finally {
      setIsSaving(false)
    }
  }

  const handleApprove = async () => {
    if (!disputeLetter || disputeLetter.status === 'Approved') return
    setErrorMsg('')
    setSuccessMsg('')
    setIsApproving(true)
    try {
      let current = disputeLetter
      if (hasUnsavedChanges) {
        current = await updateDisputeLetter(disputeLetter.dispute_id, {
          recipient: editRecipient,
          subject: editSubject,
          letter_body: editBody,
        })
      }
      const approved = await approveDisputeLetter(current.dispute_id, {
        approved_by: patientForm.patient_name.trim() || 'Audit Reviewer',
      })
      onDisputeChange(approved)
      syncEditorFields(approved)
      setSuccessMsg(`Dispute letter ${approved.dispute_id} approved and ready for PDF download.`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to approve dispute letter.')
    } finally {
      setIsApproving(false)
    }
  }

  const handleDownloadPdf = async () => {
    if (!disputeLetter) return
    setErrorMsg('')
    setIsDownloading(true)
    try {
      if (hasUnsavedChanges && disputeLetter.status === 'Draft') {
        const saved = await updateDisputeLetter(disputeLetter.dispute_id, {
          recipient: editRecipient,
          subject: editSubject,
          letter_body: editBody,
        })
        onDisputeChange(saved)
        syncEditorFields(saved)
      }
      await downloadDisputeLetterPdf(disputeLetter.dispute_id)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to download dispute PDF.')
    } finally {
      setIsDownloading(false)
    }
  }

  const isApproved = disputeLetter?.status === 'Approved'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      {/* Template & Privacy Notice */}
      <div className="extraction-banner banner-warning" role="note" style={{ marginBottom: 0 }}>
        <div className="extraction-banner-main">
          <Info size={18} style={{ flexShrink: 0 }} />
          <div>
            <strong>Structured Template Generator (No External AI Sent):</strong>{' '}
            Letters are generated deterministically on the backend using only your reviewed audit and insurance data.
            Unverified findings are labeled as potential discrepancies and never accuse the hospital of fraud.
          </div>
        </div>
      </div>

      {/* Generation Input & Context Card */}
      <section className="card" aria-label="Dispute Letter Generator">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <FileText size={19} color="#0d9488" />
              <span>Generate Hospital Bill Dispute Letter</span>
            </h2>
            <p className="card-subtitle">
              {reviewedBill || auditResult
                ? `${activeHeader.hospital_name || 'Hospital Statement (Placeholder if missing)'}${
                    activeHeader.bill_number ? ` • Bill #${activeHeader.bill_number}` : ''
                  } • ${confirmedCount} confirmed, ${needsReviewCount} needs review (${dismissedCount} dismissed excluded)`
                : 'No audited bill loaded yet. You can upload/audit a bill first or generate a draft with editable placeholders.'}
            </p>
          </div>
          {!reviewedBill && !auditResult && (
            <button type="button" className="btn-secondary" onClick={onGoToUpload}>
              Upload &amp; Audit a Bill
            </button>
          )}
        </div>

        {/* Optional Patient Reference Details */}
        <div className="dispute-patient-grid">
          <div className="bill-field-card">
            <label htmlFor="disp-patient-name" className="bill-field-label">
              Patient Name (Optional)
            </label>
            <input
              id="disp-patient-name"
              type="text"
              className="bill-input"
              placeholder="Leave blank to use [Patient Full Name]"
              value={patientForm.patient_name}
              onChange={(e) => setPatientForm((p) => ({ ...p, patient_name: e.target.value }))}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="disp-patient-id" className="bill-field-label">
              Patient ID / UHID (Optional)
            </label>
            <input
              id="disp-patient-id"
              type="text"
              className="bill-input"
              placeholder="Leave blank to use [Patient ID / UHID]"
              value={patientForm.patient_id}
              onChange={(e) => setPatientForm((p) => ({ ...p, patient_id: e.target.value }))}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="disp-contact" className="bill-field-label">
              Contact Phone / Email (Optional)
            </label>
            <input
              id="disp-contact"
              type="text"
              className="bill-input"
              placeholder="Leave blank to use [Patient Phone / Email]"
              value={patientForm.contact_info}
              onChange={(e) => setPatientForm((p) => ({ ...p, contact_info: e.target.value }))}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="disp-insurer" className="bill-field-label">
              Insurer &amp; Policy # (Optional)
            </label>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                id="disp-insurer"
                type="text"
                className="bill-input"
                placeholder="Insurer Name"
                value={patientForm.insurer_name}
                onChange={(e) => setPatientForm((p) => ({ ...p, insurer_name: e.target.value }))}
              />
              <input
                type="text"
                className="bill-input"
                placeholder="Policy No."
                aria-label="Policy Number"
                value={patientForm.policy_number}
                onChange={(e) => setPatientForm((p) => ({ ...p, policy_number: e.target.value }))}
              />
            </div>
          </div>
        </div>

        <div className="insurance-toggles-row">
          <label className="insurance-checkbox">
            <input
              type="checkbox"
              checked={includeNeedsReview}
              onChange={(e) => setIncludeNeedsReview(e.target.checked)}
            />
            <span>Include &ldquo;Needs Review&rdquo; audit findings (labeled as potential unverified discrepancies)</span>
          </label>
        </div>

        {errorMsg && (
          <div className="upload-error-note" style={{ marginTop: 14 }}>
            {errorMsg}
          </div>
        )}
        {successMsg && (
          <div className="extraction-banner banner-success" style={{ marginTop: 14, marginBottom: 0 }}>
            <div className="extraction-banner-main">
              <CheckCircle2 size={18} />
              <span>{successMsg}</span>
            </div>
          </div>
        )}

        <div className="review-footer">
          <div className="privacy-note">
            <Shield size={15} color="#0d9488" />
            <span>Missing fields automatically insert editable placeholders without inventing data.</span>
          </div>
          <button
            type="button"
            className="btn-primary"
            disabled={isGenerating}
            onClick={handleGenerate}
          >
            {isGenerating ? (
              <>
                <Loader2 size={16} className="spin-icon" />
                <span>Generating Draft...</span>
              </>
            ) : (
              <>
                <Sparkles size={16} />
                <span>{disputeLetter ? 'Regenerate Dispute Letter' : 'Generate Dispute Letter'}</span>
              </>
            )}
          </button>
        </div>
      </section>

      {/* Generated Dispute Letter Workspace */}
      {disputeLetter && (
        <section className="card audit-results-card" aria-label="Dispute Letter Workspace">
          <div className="card-header">
            <div>
              <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <span>Dispute Draft {disputeLetter.dispute_id}</span>
                <span className={`origin-pill ${isApproved ? 'origin-extracted' : 'origin-corrected'}`}>
                  {isApproved ? <Lock size={12} /> : <Edit3 size={12} />}
                  {disputeLetter.status}
                </span>
                <span className="pill-tag">Structured Template</span>
              </h2>
              <p className="card-subtitle">{disputeLetter.disclaimer}</p>
            </div>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                className={`decision-btn ${viewMode === 'split' ? 'active-confirm' : ''}`}
                onClick={() => setViewMode('split')}
              >
                Split View
              </button>
              <button
                type="button"
                className={`decision-btn ${viewMode === 'edit' ? 'active-confirm' : ''}`}
                onClick={() => setViewMode('edit')}
              >
                <Edit3 size={13} />
                Edit
              </button>
              <button
                type="button"
                className={`decision-btn ${viewMode === 'preview' ? 'active-confirm' : ''}`}
                onClick={() => setViewMode('preview')}
              >
                <Eye size={13} />
                Preview
              </button>
            </div>
          </div>

          {/* Summary Strip */}
          <div className="audit-kpi-strip" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
            <div className="audit-stat-box">
              <span className="audit-stat-label">Total Bill Amount (₹)</span>
              <strong className="audit-stat-value tabular-nums">
                {formatINR(disputeLetter.total_bill_amount)}
              </strong>
              <span className="audit-stat-sub">
                {disputeLetter.hospital_name || '[Hospital Name Placeholder]'}
              </span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Total Disputed Amount (₹)</span>
              <strong className="audit-stat-value tabular-nums" style={{ color: '#0f766e' }}>
                {formatINR(disputeLetter.total_disputed_amount)}
              </strong>
              <span className="audit-stat-sub">
                Across {disputeLetter.disputed_items.length} item-wise finding(s)
              </span>
            </div>

            <div className="audit-stat-box">
              <span className="audit-stat-label">Workflow Status</span>
              <div style={{ marginTop: 4 }}>
                <span className={`origin-pill ${isApproved ? 'origin-extracted' : 'origin-corrected'}`}>
                  {disputeLetter.status}
                </span>
              </div>
              <span className="audit-stat-sub" style={{ marginTop: 4 }}>
                {isApproved
                  ? `Approved by ${disputeLetter.approved_by || 'Reviewer'}`
                  : 'Editable until approved'}
              </span>
            </div>
          </div>

          {disputeLetter.missing_placeholders?.length > 0 && (
            <div className="extraction-banner banner-warning" style={{ marginBottom: 16 }}>
              <div className="extraction-banner-main">
                <AlertTriangle size={17} style={{ flexShrink: 0 }} />
                <div>
                  <strong>Editable Placeholders Inserted:</strong> Some details were unavailable and inserted as
                  placeholders ({disputeLetter.missing_placeholders.map((p) => p.replace(/_/g, ' ')).join(', ')}).
                  Replace bracketed placeholders in the editor before approval.
                </div>
              </div>
            </div>
          )}

          {/* Editor & Live Preview */}
          <div className={`dispute-workspace-grid mode-${viewMode}`}>
            {viewMode !== 'preview' && (
              <div className="dispute-editor-pane">
                <div className="bill-field-card" style={{ marginBottom: 12 }}>
                  <label htmlFor="disp-edit-recipient" className="bill-field-label">
                    Hospital Billing Department Recipient
                  </label>
                  <textarea
                    id="disp-edit-recipient"
                    rows={3}
                    className="dispute-textarea"
                    value={editRecipient}
                    disabled={isApproved}
                    onChange={(e) => setEditRecipient(e.target.value)}
                  />
                </div>

                <div className="bill-field-card" style={{ marginBottom: 12 }}>
                  <label htmlFor="disp-edit-subject" className="bill-field-label">
                    Subject Line
                  </label>
                  <input
                    id="disp-edit-subject"
                    type="text"
                    className="bill-input"
                    value={editSubject}
                    disabled={isApproved}
                    onChange={(e) => setEditSubject(e.target.value)}
                  />
                </div>

                <div className="bill-field-card">
                  <label htmlFor="disp-edit-body" className="bill-field-label">
                    Editable Letter Content
                  </label>
                  <textarea
                    id="disp-edit-body"
                    rows={16}
                    className="dispute-textarea"
                    value={editBody}
                    disabled={isApproved}
                    onChange={(e) => setEditBody(e.target.value)}
                  />
                </div>
              </div>
            )}

            {viewMode !== 'edit' && (
              <article className="dispute-preview-pane" aria-label="Formatted Dispute Letter Preview">
                <div className="letter-paper-header">
                  <div>
                    <div className="letter-paper-title">MEDI-AUDIT AI • BILLING REVIEW REQUEST</div>
                    <div className="case-sub">
                      Ref: {disputeLetter.dispute_id} • Date: {disputeLetter.letter_date} • Status: {disputeLetter.status}
                    </div>
                  </div>
                  <span className={`origin-pill ${isApproved ? 'origin-extracted' : 'origin-corrected'}`}>
                    {disputeLetter.status}
                  </span>
                </div>

                <div className="letter-paper-block">
                  <strong>To:</strong>
                  <pre className="letter-pre">{editRecipient}</pre>
                </div>

                <div className="letter-paper-block">
                  <strong>Subject: {editSubject}</strong>
                </div>

                <pre className="letter-pre letter-body-pre">{editBody}</pre>
              </article>
            )}
          </div>

          {/* Item-Wise Findings Table */}
          <div className="review-section-header" style={{ marginTop: 22 }}>
            <div>
              <h3>Item-Wise Disputed Charges ({disputeLetter.disputed_items.length})</h3>
              <p className="card-subtitle">
                Included in both the letter summary and formatted PDF export.
              </p>
            </div>
          </div>

          <div className="table-scroll">
            <table className="audit-table">
              <thead>
                <tr>
                  <th>Service / Medicine</th>
                  <th>Category</th>
                  <th>Verification Label</th>
                  <th>Original Amt (₹)</th>
                  <th>Disputed Amt (₹)</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {disputeLetter.disputed_items.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', padding: 24, color: '#64748b' }}>
                      No disputed line items included in this draft (general itemized verification request).
                    </td>
                  </tr>
                ) : (
                  disputeLetter.disputed_items.map((item, idx) => (
                    <tr key={`${item.item_id}-${idx}`}>
                      <td className="case-id">{item.service_name}</td>
                      <td>
                        <span className="pill-tag">
                          {CATEGORY_LABELS[item.issue_category] || item.issue_category}
                        </span>
                      </td>
                      <td>
                        <span
                          className={`origin-pill ${
                            item.reviewer_status === 'confirmed' ? 'origin-extracted' : 'origin-corrected'
                          }`}
                        >
                          {item.verification_label}
                        </span>
                      </td>
                      <td className="tabular-nums">{formatINR(item.original_amount)}</td>
                      <td className="tabular-nums" style={{ fontWeight: 700, color: '#0f766e' }}>
                        {formatINR(item.disputed_amount)}
                      </td>
                      <td style={{ minWidth: 240, fontSize: '0.82rem', color: '#334155' }}>{item.reason}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Actions Footer */}
          <div className="review-footer">
            <div className="privacy-note">
              <Info size={15} color="#0284c7" />
              <span>
                {isApproved
                  ? 'Letter is Approved and locked. Download the formatted PDF below.'
                  : hasUnsavedChanges
                    ? 'You have unsaved edits. Save Draft Changes or Approve Letter.'
                    : 'Review the draft, edit if needed, and click Approve Letter when ready.'}
              </span>
            </div>

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              {!isApproved && (
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={isSaving || !hasUnsavedChanges}
                  onClick={handleSaveDraft}
                >
                  <Save size={15} />
                  <span>{isSaving ? 'Saving...' : 'Save Draft Changes'}</span>
                </button>
              )}

              {!isApproved && (
                <button
                  type="button"
                  className="btn-primary"
                  disabled={isApproving}
                  onClick={handleApprove}
                >
                  <CheckCircle2 size={16} />
                  <span>{isApproving ? 'Approving...' : 'Approve Letter'}</span>
                </button>
              )}

              <button
                type="button"
                className={isApproved ? 'btn-primary' : 'btn-secondary'}
                disabled={isDownloading}
                onClick={handleDownloadPdf}
              >
                {isDownloading ? (
                  <>
                    <Loader2 size={15} className="spin-icon" />
                    <span>Generating PDF...</span>
                  </>
                ) : (
                  <>
                    <Download size={15} />
                    <span>Download PDF</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
