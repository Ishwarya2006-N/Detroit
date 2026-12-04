import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileText,
  Loader2,
  Shield,
  X,
} from 'lucide-react'

const DOC_TYPE_LABELS = {
  hospital_bill: 'Hospital Bill',
  doctor_prescription: 'Doctor Prescription',
  laboratory_report: 'Laboratory Reports',
  discharge_summary: 'Discharge Summary',
  medical_procedure_record: 'Medical Procedure Records',
}

function HighlightedText({ text, highlight }) {
  if (!text) return null
  const needle = (highlight || '').trim()
  if (!needle || needle.length < 2) {
    return <>{text}</>
  }

  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const regex = new RegExp(`(${escaped})`, 'gi')
  const parts = text.split(regex)

  return (
    <>
      {parts.map((part, idx) =>
        part.toLowerCase() === needle.toLowerCase() ? (
          <mark key={idx} className="preview-text-highlight">
            {part}
          </mark>
        ) : (
          <span key={idx}>{part}</span>
        )
      )}
    </>
  )
}

export default function SourceDocumentPreviewModal({
  documentData,
  localFileMeta = null,
  initialPage = 1,
  highlightTerm = '',
  loading = false,
  error = '',
  onClose,
}) {
  const totalPages = Math.max(1, documentData?.page_count || documentData?.pages?.length || 1)
  const clampedInitial = Math.min(Math.max(1, Number(initialPage || 1)), totalPages)
  const [activePage, setActivePage] = useState(clampedInitial)
  const [viewMode, setViewMode] = useState(() => (localFileMeta?.url ? 'original' : 'extracted'))

  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  const pageObj = useMemo(() => {
    const pages = documentData?.pages || []
    return pages.find((p) => p.page_number === activePage) || null
  }, [documentData?.pages, activePage])

  const entitiesOnPage = useMemo(() => {
    if (!documentData) return []
    const all = [
      ...(documentData.tests || []),
      ...(documentData.medicines || []),
      ...(documentData.procedures || []),
    ]
    return all.filter((item) => Number(item.page_number || 1) === activePage)
  }, [documentData, activePage])

  const refsOnPage = useMemo(() => {
    return (documentData?.clinical_references || []).filter(
      (r) => Number(r.page_number || 1) === activePage
    )
  }, [documentData?.clinical_references, activePage])

  const formattedSize = useMemo(() => {
    const bytes = Number(documentData?.file_size_bytes || 0)
    if (bytes < 1024) return `${bytes} B`
    return `${(bytes / 1024).toFixed(1)} KB`
  }, [documentData?.file_size_bytes])

  return (
    <div
      className="doc-preview-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <section
        className="doc-preview-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="source-preview-modal-title"
      >
        <header className="doc-preview-header">
          <div className="doc-preview-title-wrap">
            <div className="doc-preview-title-row">
              <FileText size={19} color="#0284c7" />
              <h3 id="source-preview-modal-title" className="doc-preview-title">
                {documentData?.file_name || 'Source Document Preview'}
              </h3>
              <span className="origin-pill origin-extracted">Read-Only Preview</span>
            </div>
            {documentData && (
              <div className="doc-preview-meta-strip">
                <span>
                  <strong>Doc ID:</strong> <code>{documentData.document_id}</code>
                </span>
                <span>·</span>
                <span>
                  <strong>Type:</strong>{' '}
                  {DOC_TYPE_LABELS[documentData.document_type] || documentData.document_type}
                </span>
                <span>·</span>
                <span>
                  <strong>Method:</strong> {documentData.extraction_method}
                </span>
                <span>·</span>
                <span>
                  <strong>Size:</strong> {formattedSize}
                </span>
                <span>·</span>
                <span>
                  <strong>Pages:</strong> {totalPages}
                </span>
              </div>
            )}
          </div>

          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={onClose}
            aria-label="Close document preview"
          >
            <X size={16} />
            <span>Close</span>
          </button>
        </header>

        <div className="doc-preview-privacy-bar">
          <Shield size={15} color="#0d9488" style={{ flexShrink: 0 }} />
          <span>
            {documentData?.privacy_notice ||
              'Read-only preview displays the uploaded file in-session or PII-scrubbed extracted page text stored safely in PostgreSQL. Missing text is never fabricated.'}
          </span>
        </div>

        {loading && (
          <div className="doc-preview-loading">
            <Loader2 size={18} className="spin" />
            <span>Loading source document preview...</span>
          </div>
        )}

        {error && <div className="upload-error-note">{error}</div>}

        {documentData && (
          <div className="doc-preview-body">
            <div className="doc-preview-controls">
              <div className="doc-preview-mode-tabs" role="tablist" aria-label="Preview view mode">
                <button
                  type="button"
                  role="tab"
                  aria-selected={viewMode === 'extracted'}
                  className={`filter-pill-btn ${viewMode === 'extracted' ? 'active' : ''}`}
                  onClick={() => setViewMode('extracted')}
                >
                  <Eye size={13} style={{ marginRight: 5, verticalAlign: '-2px' }} />
                  Safely Stored Extracted Text
                </button>
                {localFileMeta?.url && (
                  <button
                    type="button"
                    role="tab"
                    aria-selected={viewMode === 'original'}
                    className={`filter-pill-btn ${viewMode === 'original' ? 'active' : ''}`}
                    onClick={() => setViewMode('original')}
                  >
                    Original Uploaded File
                  </button>
                )}
              </div>

              <div className="doc-preview-pager" aria-label="Document page navigation">
                <button
                  type="button"
                  className="btn-secondary btn-xs"
                  disabled={activePage <= 1}
                  onClick={() => setActivePage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft size={14} />
                  <span>Prev</span>
                </button>
                <span className="tabular-nums doc-page-indicator">
                  Page {activePage} of {totalPages}
                </span>
                <button
                  type="button"
                  className="btn-secondary btn-xs"
                  disabled={activePage >= totalPages}
                  onClick={() => setActivePage((p) => Math.min(totalPages, p + 1))}
                >
                  <span>Next</span>
                  <ChevronRight size={14} />
                </button>
              </div>
            </div>

            {viewMode === 'original' && localFileMeta?.url ? (
              <div className="doc-preview-original-frame-wrap">
                {localFileMeta.fileType === 'pdf' ? (
                  <iframe
                    key={`${documentData.document_id}-p${activePage}`}
                    title={`Original PDF preview of ${documentData.file_name}`}
                    src={`${localFileMeta.url}#page=${activePage}`}
                    className="doc-preview-iframe"
                  />
                ) : (
                  <div className="doc-preview-img-wrap">
                    <img
                      src={localFileMeta.url}
                      alt={`Uploaded document ${documentData.file_name}`}
                      className="doc-preview-img"
                    />
                  </div>
                )}
              </div>
            ) : (
              <div className="doc-preview-extracted-grid">
                <div className="doc-preview-text-pane">
                  <div className="doc-preview-pane-title">
                    <span>Page {activePage} — Extracted Content</span>
                    {highlightTerm && (
                      <span className="preview-highlight-badge">
                        Highlighting: {highlightTerm}
                      </span>
                    )}
                  </div>

                  {pageObj?.is_reconstructed_from_entities && (
                    <div className="evidence-doc-warnings" style={{ marginBottom: 8 }}>
                      Displayed from stored clinical entities/references for this earlier upload.
                    </div>
                  )}

                  {pageObj?.has_readable_text && pageObj.safe_text ? (
                    <pre className="preview-safe-text-pre">
                      <HighlightedText text={pageObj.safe_text} highlight={highlightTerm} />
                    </pre>
                  ) : (
                    <div className="doc-preview-empty-page">
                      <AlertTriangle size={18} color="#d97706" />
                      <div>
                        <strong>No readable text extracted on Page {activePage}.</strong>
                        <p className="muted-note" style={{ marginTop: 4 }}>
                          {documentData.extraction_status === 'ocr_unavailable'
                            ? 'Automatic OCR was unavailable on the server for this scanned/image content. No content has been fabricated.'
                            : 'No extractable text was present on this page. No content has been fabricated.'}
                        </p>
                      </div>
                    </div>
                  )}
                </div>

                <aside className="doc-preview-entities-pane">
                  <div className="doc-preview-pane-title">
                    Extracted Items on Page {activePage}
                  </div>
                  {entitiesOnPage.length === 0 && refsOnPage.length === 0 ? (
                    <p className="muted-note">No clinical entities extracted specifically from page {activePage}.</p>
                  ) : (
                    <div className="preview-entity-list">
                      {entitiesOnPage.map((ent) => (
                        <div key={ent.entity_id} className="preview-entity-card">
                          <div className="preview-entity-top">
                            <span className="preview-cat-tag">{ent.category}</span>
                            <strong>{ent.name}</strong>
                          </div>
                          <div className="preview-entity-meta">
                            {ent.quantity !== null && ent.quantity !== undefined && (
                              <span>
                                Qty: {ent.quantity} {ent.unit || ''}
                              </span>
                            )}
                            {ent.date && <span>Date: {ent.date}</span>}
                            {ent.conflict_markers?.length > 0 && (
                              <span style={{ color: '#b91c1c', fontWeight: 600 }}>
                                Conflicts: {ent.conflict_markers.join(', ')}
                              </span>
                            )}
                          </div>
                        </div>
                      ))}

                      {refsOnPage.map((ref) => (
                        <div key={ref.reference_id} className="preview-entity-card">
                          <div className="preview-entity-top">
                            <span className="preview-cat-tag">clinical reference</span>
                          </div>
                          <div className="preview-entity-meta">{ref.summary}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </aside>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  )
}
