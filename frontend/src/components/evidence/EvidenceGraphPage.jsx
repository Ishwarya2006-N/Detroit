import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  Eye,
  FilePlus2,
  FileText,
  GitBranch,
  HelpCircle,
  Info,
  Loader2,
  Search,
  ShieldAlert,
  UploadCloud,
  XCircle,
} from 'lucide-react'
import {
  analyzeClinicalEvidence,
  fetchAuditHistory,
  fetchEvidenceDocumentPreview,
  fetchEvidenceResults,
  submitEvidenceReviewActions,
  uploadClinicalEvidenceDocument,
} from '../../services/api'
import { formatINR } from '../../utils/currency'
import EvidenceGraphCanvas from './EvidenceGraphCanvas'
import SourceDocumentPreviewModal from './SourceDocumentPreviewModal'

const DOCUMENT_TYPE_OPTIONS = [
  { value: 'hospital_bill', label: 'Hospital Bill' },
  { value: 'doctor_prescription', label: 'Doctor Prescription' },
  { value: 'laboratory_report', label: 'Laboratory Reports' },
  { value: 'discharge_summary', label: 'Discharge Summary' },
  { value: 'medical_procedure_record', label: 'Medical Procedure Records' },
]

const DOC_TYPE_LABELS = Object.fromEntries(DOCUMENT_TYPE_OPTIONS.map((o) => [o.value, o.label]))

const EXTRACTION_BADGE = {
  extracted: { label: 'Extracted', className: 'origin-extracted' },
  partial: { label: 'Partial Extraction', className: 'origin-corrected' },
  manual_text: { label: 'Manual Text', className: 'origin-manual' },
  ocr_unavailable: { label: 'OCR Unavailable (Use Manual Text)', className: 'origin-missing' },
  failed: { label: 'Extraction Failed', className: 'origin-missing' },
}

const CLASSIFICATION_BADGE = {
  'Evidence Matched': { label: 'Evidence Matched', className: 'origin-extracted' },
  'Supporting Evidence Missing': { label: 'Supporting Evidence Missing', className: 'origin-corrected' },
  'Conflicting Information': { label: 'Conflicting Information', className: 'severity-high' },
  'Needs Human Review': { label: 'Needs Human Review', className: 'origin-manual' },
}

const REVIEWER_DECISION_BADGE = {
  pending: { label: 'Pending Review', className: 'origin-corrected' },
  confirmed: { label: 'Confirmed', className: 'origin-extracted' },
  dismissed: { label: 'Dismissed', className: 'origin-dismissed' },
  additional_evidence_requested: { label: 'Evidence Requested', className: 'origin-manual' },
}

export default function EvidenceGraphPage({
  reviewedBill,
  auditResult,
  searchQuery = '',
  onGoToUpload,
}) {
  const [billId, setBillId] = useState(() => auditResult?.audit_id || '')
  const [savedAudits, setSavedAudits] = useState([])
  const [docType, setDocType] = useState('doctor_prescription')
  const [selectedFile, setSelectedFile] = useState(null)
  const [manualText, setManualText] = useState('')
  const [uploadedDocs, setUploadedDocs] = useState([])
  const [expandedDocIds, setExpandedDocIds] = useState(() => new Set())
  const [evidenceData, setEvidenceData] = useState(null)
  const [classificationFilter, setClassificationFilter] = useState('all')
  const [noteDrafts, setNoteDrafts] = useState({})

  const [uploading, setUploading] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
  const [loadedForBillId, setLoadedForBillId] = useState(null)
  const [reviewSavingId, setReviewSavingId] = useState(null)
  const [errorMsg, setErrorMsg] = useState('')
  const [statusBanner, setStatusBanner] = useState('')

  const [localFileMap, setLocalFileMap] = useState({})
  const createdObjectUrlsRef = useRef([])
  const [previewState, setPreviewState] = useState(null)

  useEffect(() => {
    const urls = createdObjectUrlsRef.current
    return () => {
      urls.forEach((u) => window.URL.revokeObjectURL(u))
    }
  }, [])

  // Load saved audit IDs so historical PostgreSQL audits can be selected for Clinical Evidence analysis
  useEffect(() => {
    let cancelled = false
    fetchAuditHistory()
      .then((res) => {
        if (cancelled) return
        const records = res.records || []
        setSavedAudits(records)
        if (!auditResult?.audit_id && records.length > 0) {
          setBillId((prev) => prev || records[0].audit_id)
        }
      })
      .catch(() => {
        // Ignore silently when history endpoint unavailable
      })
    return () => {
      cancelled = true
    }
  }, [auditResult?.audit_id])

  const trimmedBillId = billId.trim()
  const loadingExisting = Boolean(trimmedBillId && loadedForBillId !== trimmedBillId)

  // Auto-load persisted evidence results/documents when switching to an existing bill_id
  useEffect(() => {
    if (!trimmedBillId) return
    let cancelled = false
    fetchEvidenceResults(trimmedBillId)
      .then((data) => {
        if (cancelled) return
        setEvidenceData(data)
        setUploadedDocs(data.documents || [])
      })
      .catch(() => {
        if (cancelled) return
        setEvidenceData(null)
      })
      .finally(() => {
        if (!cancelled) setLoadedForBillId(trimmedBillId)
      })
    return () => {
      cancelled = true
    }
  }, [trimmedBillId])

  const effectiveBillId = billId.trim() || auditResult?.audit_id || 'BILL-SESSION-001'

  const handleUploadDocument = async (e) => {
    e.preventDefault()
    if (!selectedFile && !manualText.trim()) {
      setErrorMsg('Select a PDF/image file or enter manual clinical text before uploading.')
      return
    }
    setErrorMsg('')
    setStatusBanner('')
    setUploading(true)
    try {
      const targetBillId = billId.trim() || auditResult?.audit_id || effectiveBillId
      if (!billId.trim()) setBillId(targetBillId)

      const doc = await uploadClinicalEvidenceDocument({
        document_type: docType,
        bill_id: targetBillId,
        file: selectedFile,
        manual_text: manualText,
      })

      if (selectedFile) {
        const objUrl = window.URL.createObjectURL(selectedFile)
        createdObjectUrlsRef.current.push(objUrl)
        setLocalFileMap((prev) => ({
          ...prev,
          [doc.document_id]: { url: objUrl, fileType: doc.file_type, fileName: doc.file_name },
        }))
      }

      setUploadedDocs((prev) => [...prev, doc])
      setExpandedDocIds((prev) => new Set([...prev, doc.document_id]))
      setSelectedFile(null)
      setManualText('')
      setStatusBanner(`Uploaded "${doc.file_name}" (${doc.extraction_status.replace(/_/g, ' ')}).`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Document upload failed.')
    } finally {
      setUploading(false)
    }
  }

  const handleRunAnalysis = async () => {
    setErrorMsg('')
    setStatusBanner('')
    const targetBillId = billId.trim() || auditResult?.audit_id || ''
    if (!targetBillId) {
      setErrorMsg('Select an audited bill ID or run a bill audit first.')
      return
    }

    const canSendReviewedItems =
      reviewedBill?.line_items?.length > 0 &&
      (!auditResult?.audit_id || auditResult.audit_id === targetBillId)

    setAnalyzing(true)
    try {
      const payload = {
        bill_id: targetBillId,
        document_ids: uploadedDocs.map((d) => d.document_id),
        header: canSendReviewedItems ? reviewedBill.header : null,
        line_items: canSendReviewedItems ? reviewedBill.line_items : null,
        findings:
          auditResult?.audit_id === targetBillId ? auditResult.findings : null,
      }
      const res = await analyzeClinicalEvidence(payload)
      setEvidenceData(res)
      setUploadedDocs(res.documents || uploadedDocs)
      setStatusBanner(
        `Clinical Evidence Graph built via NetworkX (${res.graph?.metrics?.total_nodes ?? 0} nodes, ${res.graph?.metrics?.total_edges ?? 0} edges).`
      )
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Evidence analysis failed.')
    } finally {
      setAnalyzing(false)
    }
  }

  const handleReviewerAction = async (resultId, decision) => {
    setErrorMsg('')
    setReviewSavingId(resultId)
    try {
      const updated = await submitEvidenceReviewActions(effectiveBillId, [
        {
          result_id: resultId,
          reviewer_decision: decision,
          reviewer_note: noteDrafts[resultId] || null,
        },
      ])
      setEvidenceData(updated)
      setStatusBanner(`Saved reviewer action (${decision.replace(/_/g, ' ')}).`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save reviewer decision.')
    } finally {
      setReviewSavingId(null)
    }
  }

  const toggleDocInspect = (docId) => {
    setExpandedDocIds((prev) => {
      const next = new Set(prev)
      if (next.has(docId)) next.delete(docId)
      else next.add(docId)
      return next
    })
  }

  const openDocumentPreview = async (documentId, pageNumber = 1, highlightTerm = '') => {
    if (!documentId) return
    const cachedDoc = uploadedDocs.find((d) => d.document_id === documentId) || null
    const requestKey = `${documentId}:${pageNumber}:${Date.now()}`

    setPreviewState({
      requestKey,
      documentId,
      initialPage: pageNumber || 1,
      highlightTerm: highlightTerm || '',
      documentData: cachedDoc,
      loading: true,
      error: '',
    })

    try {
      const freshDoc = await fetchEvidenceDocumentPreview(documentId, pageNumber || 1)
      setPreviewState((prev) =>
        prev && prev.requestKey === requestKey
          ? { ...prev, documentData: freshDoc, loading: false, error: '' }
          : prev
      )
    } catch (err) {
      setPreviewState((prev) =>
        prev && prev.requestKey === requestKey
          ? {
              ...prev,
              loading: false,
              error: err instanceof Error ? err.message : 'Unable to load source document preview.',
            }
          : prev
      )
    }
  }

  const filteredResults = useMemo(() => {
    const rows = evidenceData?.results || []
    const q = searchQuery.trim().toLowerCase()
    return rows.filter((r) => {
      if (classificationFilter !== 'all' && r.classification !== classificationFilter) return false
      if (!q) return true
      return (
        r.service_name.toLowerCase().includes(q) ||
        r.classification.toLowerCase().includes(q) ||
        r.explanation.toLowerCase().includes(q)
      )
    })
  }, [evidenceData?.results, classificationFilter, searchQuery])

  const summary = evidenceData?.summary

  return (
    <div className="evidence-dashboard-stack">
      {/* Context & Notice Banner */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <GitBranch size={19} color="#0d9488" />
              <span>Clinical Evidence Intelligence Graph</span>
            </h2>
            <p className="card-subtitle">
              Cross-verify billed hospital line items against doctor prescriptions, laboratory reports, discharge summaries, and procedure records using NetworkX and custom SVG graph exploration.
            </p>
          </div>
          <span className="pill-tag">Innovation 1 · Additive Module</span>
        </div>

        <div className="evidence-safeguard-banner" role="note">
          <Info size={17} color="#0284c7" style={{ flexShrink: 0 }} />
          <span>
            <strong>Clinical Safeguard:</strong> Missing supporting documentation highlights records to obtain or clarify and{' '}
            <strong>never proves a service was not performed or was medically unnecessary</strong>. OCR-unavailable documents never fabricate clinical items.
          </span>
        </div>

        <div className="evidence-bill-selector-row">
          <div className="form-field" style={{ flex: '1 1 280px' }}>
            <label htmlFor="evidence-bill-select">Target Audited Bill Context</label>
            <select
              id="evidence-bill-select"
              value={billId}
              onChange={(e) => setBillId(e.target.value)}
            >
              <option value="">-- Select saved Audit ID or active session bill --</option>
              {auditResult?.audit_id &&
                !savedAudits.some((a) => a.audit_id === auditResult.audit_id) && (
                  <option value={auditResult.audit_id}>
                    {auditResult.audit_id} (Current Session Audit)
                  </option>
                )}
              {savedAudits.map((rec) => (
                <option key={rec.audit_id} value={rec.audit_id}>
                  {rec.audit_id} — {rec.hospital_name || 'Hospital'} ({rec.bill_number || 'No Bill #'}) ·{' '}
                  {formatINR(rec.total_bill_amount)}
                </option>
              ))}
            </select>
          </div>

          <div className="form-field" style={{ flex: '0 1 220px' }}>
            <label htmlFor="evidence-bill-id-input">Or Enter Audit / Bill ID</label>
            <input
              id="evidence-bill-id-input"
              type="text"
              placeholder="e.g. AUD-8AFB3567"
              value={billId}
              onChange={(e) => setBillId(e.target.value)}
            />
          </div>

          <div className="evidence-selector-actions">
            <button
              type="button"
              className="btn-primary"
              onClick={handleRunAnalysis}
              disabled={analyzing || (!billId.trim() && !reviewedBill?.line_items?.length)}
            >
              {analyzing ? <Loader2 size={16} className="spin" /> : <GitBranch size={16} />}
              <span>{analyzing ? 'Building Graph...' : 'Analyze Evidence & Build Graph'}</span>
            </button>

            {!reviewedBill?.line_items?.length && savedAudits.length === 0 && (
              <button type="button" className="btn-secondary" onClick={onGoToUpload}>
                Upload Hospital Bill First
              </button>
            )}
          </div>
        </div>

        {loadingExisting && (
          <p className="muted-note" style={{ marginTop: 10 }}>
            Checking PostgreSQL for saved clinical evidence records...
          </p>
        )}
        {errorMsg && (
          <div className="upload-error-note" style={{ marginTop: 12 }}>
            {errorMsg}
          </div>
        )}
        {statusBanner && (
          <div className="evidence-success-banner" style={{ marginTop: 12 }}>
            <CheckCircle2 size={16} color="#0d9488" />
            <span>{statusBanner}</span>
          </div>
        )}
      </section>

      {/* Multi-Document Upload & Manual Text Fallback */}
      <div className="evidence-two-col-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Upload Supporting Medical Documents</h3>
              <p className="card-subtitle">
                Supports PDF, PNG, JPG, JPEG (up to 20 MB) or direct manual text fallback when OCR is unavailable.
              </p>
            </div>
          </div>

          <form onSubmit={handleUploadDocument} className="evidence-upload-form">
            <div className="form-field">
              <label htmlFor="evidence-doc-type">Document Category</label>
              <select
                id="evidence-doc-type"
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
              >
                {DOCUMENT_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="evidence-file-input">Document File (PDF / PNG / JPG / JPEG)</label>
              <input
                id="evidence-file-input"
                type="file"
                accept=".pdf,.png,.jpg,.jpeg"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              />
              {selectedFile && (
                <span className="muted-note">
                  Selected: <strong>{selectedFile.name}</strong> (
                  {(selectedFile.size / 1024).toFixed(1)} KB)
                </span>
              )}
            </div>

            <div className="form-field">
              <label htmlFor="evidence-manual-text">
                Manual Clinical Text Entry (OCR Fallback / Clinical Notes)
              </label>
              <textarea
                id="evidence-manual-text"
                rows={4}
                placeholder="Paste non-sensitive test orders, prescriptions, quantities, dates, or procedure notes (e.g. Tab Paracetamol 500mg Qty: 10 | 2026-11-28)..."
                value={manualText}
                onChange={(e) => setManualText(e.target.value)}
              />
            </div>

            <button type="submit" className="btn-primary" disabled={uploading}>
              {uploading ? <Loader2 size={16} className="spin" /> : <UploadCloud size={16} />}
              <span>{uploading ? 'Extracting Evidence...' : 'Upload & Extract Clinical Evidence'}</span>
            </button>
          </form>
        </section>

        {/* Uploaded Documents & Source Inspection */}
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Source Documents ({uploadedDocs.length})</h3>
              <p className="card-subtitle">
                Inspect extracted tests, medicines, procedures, dates, quantities, and page citations.
              </p>
            </div>
          </div>

          {uploadedDocs.length === 0 ? (
            <div className="empty-state-box">
              <FilePlus2 size={24} color="#64748b" />
              <p>No clinical evidence documents uploaded yet for this bill context.</p>
            </div>
          ) : (
            <div className="evidence-doc-list">
              {uploadedDocs.map((doc) => {
                const badge = EXTRACTION_BADGE[doc.extraction_status] || EXTRACTION_BADGE.extracted
                const isExpanded = expandedDocIds.has(doc.document_id)
                const totalEntities =
                  (doc.tests?.length || 0) + (doc.medicines?.length || 0) + (doc.procedures?.length || 0)

                return (
                  <article key={doc.document_id} className="evidence-doc-card">
                    <div className="evidence-doc-top">
                      <div>
                        <div className="evidence-doc-name">
                          <FileText size={15} color="#0284c7" />
                          <button
                            type="button"
                            className="source-doc-title-link"
                            onClick={() => openDocumentPreview(doc.document_id, 1, '')}
                            title="Open read-only document preview"
                          >
                            <span>{doc.file_name}</span>
                            <ExternalLink size={13} />
                          </button>
                        </div>
                        <div className="evidence-doc-meta">
                          <span>{DOC_TYPE_LABELS[doc.document_type] || doc.document_type}</span>
                          <span>·</span>
                          <span>{doc.page_count} page(s)</span>
                          <span>·</span>
                          <span>{totalEntities} entities</span>
                        </div>
                      </div>
                      <div className="evidence-doc-actions">
                        <span className={`origin-pill ${badge.className}`}>{badge.label}</span>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={() => openDocumentPreview(doc.document_id, 1, '')}
                        >
                          <Eye size={14} />
                          <span>Preview</span>
                        </button>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={() => toggleDocInspect(doc.document_id)}
                        >
                          {isExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                          <span>{isExpanded ? 'Hide' : 'Inspect'}</span>
                        </button>
                      </div>
                    </div>

                    {doc.warnings?.length > 0 && (
                      <div className="evidence-doc-warnings">
                        {doc.warnings.map((w, idx) => (
                          <div key={idx}>{w}</div>
                        ))}
                      </div>
                    )}

                    {isExpanded && (
                      <div className="evidence-doc-inspector">
                        <div className="doc-inspector-grid">
                          <div>
                            <strong>Tests ({doc.tests?.length || 0}):</strong>
                            <ul>
                              {(doc.tests || []).map((t) => (
                                <li key={t.entity_id}>
                                  {t.name} (
                                  <button
                                    type="button"
                                    className="inline-page-link"
                                    onClick={() => openDocumentPreview(doc.document_id, t.page_number, t.name)}
                                  >
                                    p.{t.page_number}
                                  </button>
                                  {t.quantity !== null ? `, Qty ${t.quantity}` : ''}
                                  {t.date ? `, ${t.date}` : ''}
                                  {t.conflict_markers?.length ? `, [${t.conflict_markers.join(', ')}]` : ''})
                                </li>
                              ))}
                              {(!doc.tests || doc.tests.length === 0) && <li className="muted-note">None extracted</li>}
                            </ul>
                          </div>

                          <div>
                            <strong>Medicines ({doc.medicines?.length || 0}):</strong>
                            <ul>
                              {(doc.medicines || []).map((m) => (
                                <li key={m.entity_id}>
                                  {m.name} (
                                  <button
                                    type="button"
                                    className="inline-page-link"
                                    onClick={() => openDocumentPreview(doc.document_id, m.page_number, m.name)}
                                  >
                                    p.{m.page_number}
                                  </button>
                                  {m.quantity !== null ? `, Qty ${m.quantity}` : ''}
                                  {m.date ? `, ${m.date}` : ''})
                                </li>
                              ))}
                              {(!doc.medicines || doc.medicines.length === 0) && (
                                <li className="muted-note">None extracted</li>
                              )}
                            </ul>
                          </div>

                          <div>
                            <strong>Procedures ({doc.procedures?.length || 0}):</strong>
                            <ul>
                              {(doc.procedures || []).map((p) => (
                                <li key={p.entity_id}>
                                  {p.name} (
                                  <button
                                    type="button"
                                    className="inline-page-link"
                                    onClick={() => openDocumentPreview(doc.document_id, p.page_number, p.name)}
                                  >
                                    p.{p.page_number}
                                  </button>
                                  {p.quantity !== null ? `, Qty ${p.quantity}` : ''}
                                  {p.conflict_markers?.length ? `, [${p.conflict_markers.join(', ')}]` : ''})
                                </li>
                              ))}
                              {(!doc.procedures || doc.procedures.length === 0) && (
                                <li className="muted-note">None extracted</li>
                              )}
                            </ul>
                          </div>
                        </div>

                        {doc.dates?.length > 0 && (
                          <div className="doc-inspector-dates">
                            <strong>Dates Identified:</strong> {doc.dates.join(', ')}
                          </div>
                        )}

                        {doc.clinical_references?.length > 0 && (
                          <div className="doc-inspector-refs">
                            <strong>Clinical References:</strong>
                            <ul>
                              {doc.clinical_references.map((r) => (
                                <li key={r.reference_id}>
                                  <button
                                    type="button"
                                    className="inline-page-link"
                                    onClick={() => openDocumentPreview(doc.document_id, r.page_number, '')}
                                  >
                                    <strong>p.{r.page_number}:</strong>
                                  </button>{' '}
                                  {r.summary}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>
          )}
        </section>
      </div>

      {/* Analysis Results, Missing-Document Alerts, Graph & Reviewer Table */}
      {evidenceData && (
        <>
          {/* 4 Evidence Status Cards */}
          <section className="kpi-grid" aria-label="Evidence Verification Status Summary">
            <article className="kpi-card tone-teal">
              <div className="kpi-top">
                <span className="kpi-label">Evidence Matched</span>
                <CheckCircle2 size={18} color="#0d9488" />
              </div>
              <div className="kpi-value">{summary?.evidence_matched_count ?? 0}</div>
              <div className="kpi-helper">Supported by clinical documentation</div>
            </article>

            <article className="kpi-card tone-amber">
              <div className="kpi-top">
                <span className="kpi-label">Supporting Evidence Missing</span>
                <Clock size={18} color="#d97706" />
              </div>
              <div className="kpi-value">{summary?.supporting_evidence_missing_count ?? 0}</div>
              <div className="kpi-helper">Needs supporting clinical records</div>
            </article>

            <article className="kpi-card tone-navy">
              <div className="kpi-top">
                <span className="kpi-label">Conflicting Information</span>
                <ShieldAlert size={18} color="#dc2626" />
              </div>
              <div className="kpi-value">{summary?.conflicting_information_count ?? 0}</div>
              <div className="kpi-helper">Quantity, status, or duplicate conflicts</div>
            </article>

            <article className="kpi-card tone-blue">
              <div className="kpi-top">
                <span className="kpi-label">Needs Human Review</span>
                <HelpCircle size={18} color="#0284c7" />
              </div>
              <div className="kpi-value">{summary?.needs_human_review_count ?? 0}</div>
              <div className="kpi-helper">Partial match or OCR unavailability</div>
            </article>
          </section>

          {/* Missing-Document Alerts */}
          {evidenceData.missing_document_alerts?.length > 0 && (
            <section className="card evidence-alerts-card" aria-label="Missing Document Alerts">
              <div className="card-header" style={{ marginBottom: 10 }}>
                <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <AlertTriangle size={18} color="#d97706" />
                  <span>Missing-Document Alerts ({evidenceData.missing_document_alerts.length})</span>
                </h3>
              </div>
              <div className="evidence-alerts-list">
                {evidenceData.missing_document_alerts.map((alert) => (
                  <div key={alert.alert_id} className="evidence-alert-row">
                    <div>
                      <strong>{DOC_TYPE_LABELS[alert.missing_document_type] || alert.missing_document_type}:</strong>{' '}
                      {alert.message}
                    </div>
                    {alert.affected_items?.length > 0 && (
                      <div className="affected-items-line">
                        Affected items: {alert.affected_items.join(', ')}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Interactive NetworkX + React SVG Graph */}
          <section className="card" aria-label="Interactive Evidence Graph">
            <div className="card-header">
              <div>
                <h3 className="card-title">Interactive Evidence Intelligence Graph (NetworkX + SVG)</h3>
                <p className="card-subtitle">
                  {evidenceData.graph?.metrics?.total_nodes ?? 0} nodes ·{' '}
                  {evidenceData.graph?.metrics?.total_edges ?? 0} relationships ·{' '}
                  {evidenceData.graph?.metrics?.weakly_connected_components ?? 0} connected clusters ·{' '}
                  {evidenceData.graph?.metrics?.corroborated_bill_items ?? 0} corroborated bill items
                </p>
              </div>
              <span className="pill-tag">Click Any Node to Inspect</span>
            </div>

            <EvidenceGraphCanvas
              graph={evidenceData.graph}
              onInspectDocument={(docId, pageNum, term) => openDocumentPreview(docId, pageNum, term)}
            />
          </section>

          {/* Line-Item Verification & Human Reviewer Controls */}
          <section className="card" aria-label="Evidence Verification Results Table">
            <div className="card-header">
              <div>
                <h3 className="card-title">Bill Line-Item Evidence Verification &amp; Human Review</h3>
                <p className="card-subtitle">
                  Confirm matched items, dismiss non-issues, or request additional clinical records from the provider.
                </p>
              </div>
              <div className="evidence-filter-row">
                <div className="inline-search-box">
                  <Search size={14} color="#64748b" />
                  <span>Filter:</span>
                </div>
                <select
                  aria-label="Filter evidence classification"
                  value={classificationFilter}
                  onChange={(e) => setClassificationFilter(e.target.value)}
                >
                  <option value="all">All Statuses</option>
                  <option value="Evidence Matched">Evidence Matched</option>
                  <option value="Supporting Evidence Missing">Supporting Evidence Missing</option>
                  <option value="Conflicting Information">Conflicting Information</option>
                  <option value="Needs Human Review">Needs Human Review</option>
                </select>
              </div>
            </div>

            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Billed Item</th>
                    <th>Qty / Amount (₹)</th>
                    <th>Classification</th>
                    <th>Source Document &amp; Explanation</th>
                    <th>Reviewer Status</th>
                    <th>Human Reviewer Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredResults.map((item) => {
                    const clsBadge =
                      CLASSIFICATION_BADGE[item.classification] || CLASSIFICATION_BADGE['Needs Human Review']
                    const revBadge =
                      REVIEWER_DECISION_BADGE[item.reviewer_decision] || REVIEWER_DECISION_BADGE.pending
                    const isSaving = reviewSavingId === item.result_id

                    return (
                      <tr key={item.result_id}>
                        <td>
                          <div style={{ fontWeight: 700, color: '#0b1f3a' }}>{item.service_name}</div>
                          {item.linked_finding_ids?.length > 0 && (
                            <div className="muted-note">
                              Audit Findings: {item.linked_finding_ids.join(', ')}
                            </div>
                          )}
                        </td>
                        <td className="tabular-nums">
                          <div>Qty: {item.billed_quantity ?? '—'}</div>
                          <div>
                            {item.billed_total_amount !== null && item.billed_total_amount !== undefined
                              ? formatINR(item.billed_total_amount)
                              : '—'}
                          </div>
                        </td>
                        <td>
                          <span className={`origin-pill ${clsBadge.className}`}>{clsBadge.label}</span>
                        </td>
                        <td style={{ maxWidth: 360 }}>
                          <div style={{ fontSize: '0.84rem', color: '#1e293b' }}>{item.explanation}</div>
                          {item.matched_sources?.length > 0 && (
                            <div className="matched-source-chips">
                              {item.matched_sources.map((src, idx) => (
                                <button
                                  key={idx}
                                  type="button"
                                  className="source-ref-btn"
                                  onClick={() =>
                                    openDocumentPreview(
                                      src.document_id,
                                      src.page_number,
                                      src.entity_name
                                    )
                                  }
                                  title={`Open ${src.file_name} at page ${src.page_number}`}
                                >
                                  <span>
                                    {src.file_name} · p.{src.page_number}
                                    {src.extracted_quantity !== null
                                      ? ` · Qty ${src.extracted_quantity}`
                                      : ''}
                                  </span>
                                  <ExternalLink size={11} />
                                </button>
                              ))}
                            </div>
                          )}
                        </td>
                        <td>
                          <span className={`origin-pill ${revBadge.className}`}>{revBadge.label}</span>
                          {item.reviewer_note && (
                            <div className="muted-note" style={{ marginTop: 4 }}>
                              Note: {item.reviewer_note}
                            </div>
                          )}
                        </td>
                        <td>
                          <div className="reviewer-controls-stack">
                            <input
                              type="text"
                              className="reviewer-note-input"
                              placeholder="Optional note..."
                              value={noteDrafts[item.result_id] ?? item.reviewer_note ?? ''}
                              onChange={(e) =>
                                setNoteDrafts((prev) => ({
                                  ...prev,
                                  [item.result_id]: e.target.value,
                                }))
                              }
                            />
                            <div className="reviewer-btn-row">
                              <button
                                type="button"
                                className="btn-secondary btn-xs"
                                disabled={isSaving}
                                onClick={() => handleReviewerAction(item.result_id, 'confirmed')}
                              >
                                <CheckCircle2 size={13} color="#0d9488" />
                                <span>Confirm</span>
                              </button>
                              <button
                                type="button"
                                className="btn-secondary btn-xs"
                                disabled={isSaving}
                                onClick={() => handleReviewerAction(item.result_id, 'dismissed')}
                              >
                                <XCircle size={13} color="#64748b" />
                                <span>Dismiss</span>
                              </button>
                              <button
                                type="button"
                                className="btn-secondary btn-xs"
                                disabled={isSaving}
                                onClick={() =>
                                  handleReviewerAction(item.result_id, 'additional_evidence_requested')
                                }
                              >
                                <FilePlus2 size={13} color="#0284c7" />
                                <span>Request Evidence</span>
                              </button>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {previewState && (
        <SourceDocumentPreviewModal
          key={`${previewState.documentId}-${previewState.initialPage}`}
          documentData={previewState.documentData}
          localFileMeta={localFileMap[previewState.documentId] || null}
          initialPage={previewState.initialPage}
          highlightTerm={previewState.highlightTerm}
          loading={previewState.loading}
          error={previewState.error}
          onClose={() => setPreviewState(null)}
        />
      )}
    </div>
  )
}
