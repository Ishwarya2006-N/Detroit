import { useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Edit3,
  Loader2,
  Lock,
  Plus,
  RotateCcw,
  Shield,
  ShieldAlert,
  Trash2,
} from 'lucide-react'
import { runBillAudit } from '../../services/api'

const HEADER_FIELD_LABELS = {
  hospital_name: 'Hospital Name',
  bill_number: 'Bill Number',
  bill_date: 'Bill Date',
  total_amount: 'Total Amount (₹)',
}

const STATUS_BADGE_META = {
  extracted: { label: 'Extracted', className: 'origin-extracted' },
  partial: { label: 'Partial Extraction', className: 'origin-corrected' },
  ocr_unavailable: { label: 'OCR Unavailable (Manual Fallback)', className: 'origin-missing' },
  failed: { label: 'Extraction Failed', className: 'origin-missing' },
}

const METHOD_LABELS = {
  pymupdf: 'PyMuPDF (Digital PDF)',
  tesseract_ocr: 'Tesseract OCR',
  pymupdf_and_ocr: 'PyMuPDF + Tesseract OCR',
  manual_fallback: 'Manual Fallback (OCR Not Available)',
}

function toInputStr(val) {
  return val === null || val === undefined ? '' : String(val)
}

function toOptionalFloat(val) {
  const trimmed = String(val ?? '').trim()
  if (!trimmed) return null
  const num = Number(trimmed)
  return Number.isFinite(num) && num >= 0 ? num : NaN
}

function normalizeItems(items) {
  return (items || []).map((item, idx) => ({
    item_id: item.item_id || `item-${idx + 1}`,
    service_name: toInputStr(item.service_name),
    quantity: toInputStr(item.quantity),
    unit_price: toInputStr(item.unit_price),
    total_amount: toInputStr(item.total_amount),
    original: {
      service_name: toInputStr(item.service_name),
      quantity: toInputStr(item.quantity),
      unit_price: toInputStr(item.unit_price),
      total_amount: toInputStr(item.total_amount),
    },
    isManualRow: false,
  }))
}

function getFieldOrigin(currentVal, originalVal, isManualRow = false) {
  const cur = String(currentVal ?? '').trim()
  const orig = String(originalVal ?? '').trim()

  if (!cur) {
    return { key: 'missing', label: 'Unreadable / Missing', className: 'origin-missing' }
  }
  if (isManualRow || !orig) {
    return { key: 'manual', label: 'Manual Entry', className: 'origin-manual' }
  }
  if (cur !== orig) {
    return { key: 'corrected', label: 'Manually Corrected', className: 'origin-corrected' }
  }
  return { key: 'extracted', label: 'Extracted', className: 'origin-extracted' }
}

function getRowOrigin(row) {
  const fields = ['service_name', 'quantity', 'unit_price', 'total_amount']
  const origins = fields.map((f) => getFieldOrigin(row[f], row.original?.[f], row.isManualRow))

  if (origins.some((o) => o.key === 'missing')) {
    return { label: 'Needs Review', className: 'origin-missing' }
  }
  if (origins.some((o) => o.key === 'corrected')) {
    return { label: 'Corrected', className: 'origin-corrected' }
  }
  if (row.isManualRow || origins.some((o) => o.key === 'manual')) {
    return { label: 'Manual Entry', className: 'origin-manual' }
  }
  return { label: 'Extracted', className: 'origin-extracted' }
}

export default function BillExtractionReview({
  extraction,
  onResetUpload,
  onBillReviewed,
  onAuditComplete,
  onGoToInsurance,
}) {
  const [originalHeader] = useState(() => ({
    hospital_name: toInputStr(extraction.header?.hospital_name),
    bill_number: toInputStr(extraction.header?.bill_number),
    bill_date: toInputStr(extraction.header?.bill_date),
    total_amount: toInputStr(extraction.header?.total_amount),
  }))

  const [header, setHeader] = useState(() => ({ ...originalHeader }))
  const [rows, setRows] = useState(() => normalizeItems(extraction.line_items))
  const [isConfirmed, setIsConfirmed] = useState(false)
  const [reviewError, setReviewError] = useState('')
  const [isAuditing, setIsAuditing] = useState(false)

  const statusMeta = STATUS_BADGE_META[extraction.extraction_status] || STATUS_BADGE_META.failed

  const updateHeaderField = (field, value) => {
    setIsConfirmed(false)
    setReviewError('')
    setHeader((prev) => ({ ...prev, [field]: value }))
  }

  const updateRowField = (itemId, field, value) => {
    setIsConfirmed(false)
    setReviewError('')
    setRows((prev) =>
      prev.map((row) => (row.item_id === itemId ? { ...row, [field]: value } : row))
    )
  }

  const resetRow = (itemId) => {
    setIsConfirmed(false)
    setReviewError('')
    setRows((prev) =>
      prev.map((row) =>
        row.item_id === itemId
          ? {
              ...row,
              service_name: row.original.service_name,
              quantity: row.original.quantity,
              unit_price: row.original.unit_price,
              total_amount: row.original.total_amount,
            }
          : row
      )
    )
  }

  const removeRow = (itemId) => {
    setIsConfirmed(false)
    setReviewError('')
    setRows((prev) => prev.filter((row) => row.item_id !== itemId))
  }

  const addManualRow = () => {
    setIsConfirmed(false)
    setReviewError('')
    const nextNum = rows.length + 1
    setRows((prev) => [
      ...prev,
      {
        item_id: `manual-${Date.now()}-${nextNum}`,
        service_name: '',
        quantity: '',
        unit_price: '',
        total_amount: '',
        original: {
          service_name: '',
          quantity: '',
          unit_price: '',
          total_amount: '',
        },
        isManualRow: true,
      },
    ])
  }

  const buildValidatedAuditPayload = () => {
    const parsedHeaderTotal = toOptionalFloat(header.total_amount)
    if (Number.isNaN(parsedHeaderTotal)) {
      return { error: 'Bill Total Amount must be a valid non-negative number.' }
    }

    if (rows.length === 0) {
      return { error: 'Add at least one line item before running the bill audit.' }
    }

    const validatedItems = []
    for (let idx = 0; idx < rows.length; idx += 1) {
      const r = rows[idx]
      const serviceName = r.service_name.trim()
      if (!serviceName) {
        return { error: `Row #${idx + 1} is missing a Medicine or Service Name.` }
      }

      const qty = toOptionalFloat(r.quantity)
      const unitPrice = toOptionalFloat(r.unit_price)
      const totalAmt = toOptionalFloat(r.total_amount)

      if (Number.isNaN(qty) || Number.isNaN(unitPrice) || Number.isNaN(totalAmt)) {
        return { error: `Row #${idx + 1} ("${serviceName}") contains an invalid negative or non-numeric amount.` }
      }

      validatedItems.push({
        item_id: r.item_id,
        service_name: serviceName,
        quantity: qty,
        unit_price: unitPrice,
        total_amount: totalAmt,
      })
    }

    return {
      payload: {
        header: {
          hospital_name: header.hospital_name.trim() || null,
          bill_number: header.bill_number.trim() || null,
          bill_date: header.bill_date.trim() || null,
          total_amount: parsedHeaderTotal,
        },
        line_items: validatedItems,
      },
    }
  }

  const handleConfirmReviewed = () => {
    const check = buildValidatedAuditPayload()
    if (check.error) {
      setReviewError(check.error)
      return
    }
    setReviewError('')
    setIsConfirmed(true)
    if (onBillReviewed) {
      onBillReviewed(check.payload)
    }
  }

  const handleRunAudit = async () => {
    const check = buildValidatedAuditPayload()
    if (check.error) {
      setReviewError(check.error)
      return
    }
    setReviewError('')
    setIsConfirmed(true)
    if (onBillReviewed) {
      onBillReviewed(check.payload)
    }
    setIsAuditing(true)
    try {
      const result = await runBillAudit(check.payload)
      onAuditComplete(result)
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : 'Failed to run hospital bill audit.')
    } finally {
      setIsAuditing(false)
    }
  }

  const headerCorrectionCount = Object.keys(HEADER_FIELD_LABELS).filter(
    (key) => getFieldOrigin(header[key], originalHeader[key]).key === 'corrected'
  ).length

  const correctedRowCount = rows.filter((r) => getRowOrigin(r).label === 'Corrected').length

  return (
    <section className="card review-card" aria-label="Extracted Bill Review">
      <div className="card-header">
        <div>
          <h2 className="card-title">Extracted Bill Review &amp; Correction</h2>
          <p className="card-subtitle">
            File: <strong>{extraction.file_name}</strong> ({extraction.page_count || 1} page
            {(extraction.page_count || 1) > 1 ? 's' : ''}) • Method:{' '}
            {METHOD_LABELS[extraction.extraction_method] || extraction.extraction_method}
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span className={`origin-pill ${statusMeta.className}`}>{statusMeta.label}</span>
          <button type="button" className="btn-secondary" onClick={onResetUpload}>
            Upload Another Bill
          </button>
        </div>
      </div>

      {/* Extraction Status & Unreadable Fields Notice */}
      <div
        className={`extraction-banner ${
          extraction.extraction_status === 'extracted'
            ? 'banner-success'
            : extraction.extraction_status === 'partial'
              ? 'banner-warning'
              : 'banner-danger'
        }`}
        role="status"
      >
        <div className="extraction-banner-main">
          {extraction.extraction_status === 'extracted' ? (
            <CheckCircle2 size={18} />
          ) : extraction.extraction_status === 'partial' ? (
            <AlertTriangle size={18} />
          ) : (
            <AlertCircle size={18} />
          )}
          <div>
            <strong>{extraction.extraction_message}</strong>
            {extraction.warnings?.length > 0 && (
              <ul className="extraction-warning-list">
                {extraction.warnings.map((warn, idx) => (
                  <li key={idx}>{warn}</li>
                ))}
              </ul>
            )}
            {extraction.unreadable_fields?.length > 0 && (
              <div className="unreadable-chip-row">
                <span className="unreadable-label">Unreadable / missing fields:</span>
                {extraction.unreadable_fields.map((field) => (
                  <span key={field} className="unreadable-chip">
                    {field.replace(/_/g, ' ')}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Editable Header Fields */}
      <div className="review-section-header">
        <h3>Bill Metadata</h3>
        <div className="origin-legend">
          <span className="origin-pill origin-extracted">Extracted</span>
          <span className="origin-pill origin-corrected">Manually Corrected</span>
          <span className="origin-pill origin-manual">Manual Entry</span>
          <span className="origin-pill origin-missing">Unreadable / Missing</span>
        </div>
      </div>

      <div className="bill-header-grid">
        {Object.entries(HEADER_FIELD_LABELS).map(([fieldKey, label]) => {
          const origin = getFieldOrigin(header[fieldKey], originalHeader[fieldKey])
          const isNumeric = fieldKey === 'total_amount'
          return (
            <div key={fieldKey} className="bill-field-card">
              <div className="bill-field-top">
                <label htmlFor={`header-${fieldKey}`} className="bill-field-label">
                  {label}
                </label>
                <span className={`origin-pill ${origin.className}`}>{origin.label}</span>
              </div>
              <div className="bill-field-input-row">
                <input
                  id={`header-${fieldKey}`}
                  type={isNumeric ? 'number' : 'text'}
                  step={isNumeric ? '0.01' : undefined}
                  min={isNumeric ? '0' : undefined}
                  className={`bill-input ${origin.key === 'corrected' ? 'input-corrected' : ''}`}
                  value={header[fieldKey]}
                  placeholder={`Enter ${label.toLowerCase()}...`}
                  disabled={isConfirmed || isAuditing}
                  onChange={(e) => updateHeaderField(fieldKey, e.target.value)}
                />
                {origin.key === 'corrected' && !isConfirmed && (
                  <button
                    type="button"
                    className="icon-reset-btn"
                    title="Revert to extracted value"
                    onClick={() => updateHeaderField(fieldKey, originalHeader[fieldKey])}
                    aria-label={`Revert ${label} to extracted value`}
                  >
                    <RotateCcw size={14} />
                  </button>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {/* Editable Line Items Table */}
      <div className="review-section-header" style={{ marginTop: 22 }}>
        <div>
          <h3>Extracted Line Items ({rows.length})</h3>
          <p className="card-subtitle">
            Review extracted medicines/services or add missing rows. Original extracted values remain tracked separately from corrections.
          </p>
        </div>
        {!isConfirmed && (
          <button type="button" className="btn-secondary" onClick={addManualRow}>
            <Plus size={15} />
            <span>Add Line Item</span>
          </button>
        )}
      </div>

      <div className="table-scroll">
        <table className="audit-table editable-table">
          <thead>
            <tr>
              <th>#</th>
              <th>Medicine or Service Name</th>
              <th>Quantity</th>
              <th>Unit Price (₹)</th>
              <th>Total Amount (₹)</th>
              <th>Source Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', padding: 26, color: '#64748b' }}>
                  No line items were extracted from this document. Click <strong>Add Line Item</strong> to enter rows manually.
                </td>
              </tr>
            ) : (
              rows.map((row, idx) => {
                const rowOrigin = getRowOrigin(row)
                const nameOrigin = getFieldOrigin(row.service_name, row.original.service_name, row.isManualRow)
                const qtyOrigin = getFieldOrigin(row.quantity, row.original.quantity, row.isManualRow)
                const unitOrigin = getFieldOrigin(row.unit_price, row.original.unit_price, row.isManualRow)
                const totalOrigin = getFieldOrigin(row.total_amount, row.original.total_amount, row.isManualRow)

                return (
                  <tr key={row.item_id}>
                    <td className="tabular-nums" style={{ color: '#64748b', fontWeight: 600 }}>
                      {idx + 1}
                    </td>
                    <td style={{ minWidth: 230 }}>
                      <input
                        type="text"
                        className={`table-input ${nameOrigin.key === 'corrected' ? 'input-corrected' : ''}`}
                        value={row.service_name}
                        placeholder="Enter medicine or service..."
                        disabled={isConfirmed || isAuditing}
                        aria-label={`Row ${idx + 1} medicine or service name`}
                        onChange={(e) => updateRowField(row.item_id, 'service_name', e.target.value)}
                      />
                    </td>
                    <td style={{ width: 110 }}>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        className={`table-input tabular-nums ${qtyOrigin.key === 'corrected' ? 'input-corrected' : ''}`}
                        value={row.quantity}
                        placeholder="Qty"
                        disabled={isConfirmed || isAuditing}
                        aria-label={`Row ${idx + 1} quantity`}
                        onChange={(e) => updateRowField(row.item_id, 'quantity', e.target.value)}
                      />
                    </td>
                    <td style={{ width: 130 }}>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        className={`table-input tabular-nums ${unitOrigin.key === 'corrected' ? 'input-corrected' : ''}`}
                        value={row.unit_price}
                        placeholder="Unit price"
                        disabled={isConfirmed || isAuditing}
                        aria-label={`Row ${idx + 1} unit price`}
                        onChange={(e) => updateRowField(row.item_id, 'unit_price', e.target.value)}
                      />
                    </td>
                    <td style={{ width: 135 }}>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        className={`table-input tabular-nums ${totalOrigin.key === 'corrected' ? 'input-corrected' : ''}`}
                        value={row.total_amount}
                        placeholder="Total"
                        disabled={isConfirmed || isAuditing}
                        aria-label={`Row ${idx + 1} total amount`}
                        onChange={(e) => updateRowField(row.item_id, 'total_amount', e.target.value)}
                      />
                    </td>
                    <td>
                      <span className={`origin-pill ${rowOrigin.className}`}>{rowOrigin.label}</span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        {!row.isManualRow && !isConfirmed && (
                          <button
                            type="button"
                            className="icon-reset-btn"
                            title="Reset row to original extracted values"
                            aria-label={`Reset row ${idx + 1}`}
                            onClick={() => resetRow(row.item_id)}
                          >
                            <RotateCcw size={14} />
                          </button>
                        )}
                        {!isConfirmed && (
                          <button
                            type="button"
                            className="icon-reset-btn"
                            title="Remove row"
                            aria-label={`Remove row ${idx + 1}`}
                            onClick={() => removeRow(row.item_id)}
                          >
                            <Trash2 size={14} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>

      {reviewError && (
        <div className="upload-error-note" style={{ marginTop: 14 }}>
          {reviewError}
        </div>
      )}

      {/* Confirmation & Audit Trigger Footer */}
      <div className="review-footer">
        <div className="privacy-note">
          <Shield size={15} color="#0d9488" />
          <span>
            Privacy: Reviewed bill data is audited in memory and not logged.{' '}
            {(headerCorrectionCount > 0 || correctedRowCount > 0) && (
              <strong>
                ({headerCorrectionCount} header field{headerCorrectionCount === 1 ? '' : 's'} &amp;{' '}
                {correctedRowCount} row{correctedRowCount === 1 ? '' : 's'} manually corrected)
              </strong>
            )}
          </span>
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          {isConfirmed ? (
            <>
              <span className="origin-pill origin-extracted">
                <Lock size={13} />
                Reviewed &amp; Locked
              </span>
              <button
                type="button"
                className="btn-secondary"
                disabled={isAuditing}
                onClick={() => setIsConfirmed(false)}
              >
                <Edit3 size={15} />
                <span>Edit Reviewed Fields</span>
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={isAuditing}
                onClick={handleRunAudit}
              >
                {isAuditing ? (
                  <>
                    <Loader2 size={16} className="spin-icon" />
                    <span>Auditing Bill...</span>
                  </>
                ) : (
                  <>
                    <ShieldAlert size={16} />
                    <span>Run Bill Audit</span>
                  </>
                )}
              </button>
              {onGoToInsurance && (
                <button type="button" className="btn-secondary" onClick={onGoToInsurance}>
                  <span>Check Insurance Coverage</span>
                </button>
              )}
            </>
          ) : (
            <>
              <button type="button" className="btn-secondary" onClick={handleConfirmReviewed}>
                <CheckCircle2 size={16} />
                <span>Confirm Reviewed Data</span>
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={isAuditing || rows.length === 0}
                onClick={handleRunAudit}
              >
                {isAuditing ? (
                  <>
                    <Loader2 size={16} className="spin-icon" />
                    <span>Auditing Bill...</span>
                  </>
                ) : (
                  <>
                    <ShieldAlert size={16} />
                    <span>Confirm &amp; Run Bill Audit</span>
                  </>
                )}
              </button>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
