import { useRef, useState } from 'react'
import { CheckCircle2, FileText, Info, Loader2, Trash2, UploadCloud } from 'lucide-react'
import { uploadHospitalBill } from '../../services/api'

const ACCEPTED_TYPES = ['application/pdf', 'image/png', 'image/jpeg']
const ACCEPTED_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg']
const MAX_FILE_SIZE_MB = 20

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function UploadBillCard({ onExtractionComplete, onOpenAuditorInfo }) {
  const inputRef = useRef(null)
  const [dragActive, setDragActive] = useState(false)
  const [selectedFile, setSelectedFile] = useState(null)
  const [validationError, setValidationError] = useState('')
  const [isUploading, setIsUploading] = useState(false)

  const validateAndSelectFile = (file) => {
    if (!file) return
    setValidationError('')

    const lowerName = file.name.toLowerCase()
    const hasValidExt = ACCEPTED_EXTENSIONS.some((ext) => lowerName.endsWith(ext))
    const hasValidMime = ACCEPTED_TYPES.includes(file.type)

    if (!hasValidExt && !hasValidMime) {
      setSelectedFile(null)
      setValidationError('Unsupported format. Please select a PDF, PNG, or JPG/JPEG hospital bill.')
      return
    }

    if (file.size === 0) {
      setSelectedFile(null)
      setValidationError('The selected file is empty.')
      return
    }

    if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
      setSelectedFile(null)
      setValidationError(`File exceeds the ${MAX_FILE_SIZE_MB} MB limit.`)
      return
    }

    setSelectedFile(file)
  }

  const handleDrop = (event) => {
    event.preventDefault()
    event.stopPropagation()
    setDragActive(false)
    const droppedFile = event.dataTransfer.files?.[0]
    validateAndSelectFile(droppedFile)
  }

  const handleUploadAndExtract = async () => {
    if (!selectedFile || isUploading) return
    setValidationError('')
    setIsUploading(true)
    try {
      const result = await uploadHospitalBill(selectedFile)
      onExtractionComplete(result)
    } catch (err) {
      setValidationError(err instanceof Error ? err.message : 'Failed to upload and extract bill.')
    } finally {
      setIsUploading(false)
    }
  }

  const clearSelection = () => {
    setSelectedFile(null)
    setValidationError('')
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <section className="card upload-hero-card" aria-label="Upload Hospital Bill">
      <div className="card-header">
        <div>
          <h2 className="card-title">Upload Hospital Bill</h2>
          <p className="card-subtitle">
            Upload an itemized hospital bill (PDF, PNG, JPG, JPEG up to 20 MB) to extract structured line items for review.
          </p>
        </div>
        <span className="pill-tag pill-tag-teal">PyMuPDF &amp; Tesseract OCR</span>
      </div>

      <div className="upload-layout">
        <div
          className={`dropzone ${dragActive ? 'drag-active' : ''}`}
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault()
              inputRef.current?.click()
            }
          }}
          onDragEnter={(e) => {
            e.preventDefault()
            setDragActive(true)
          }}
          onDragOver={(e) => {
            e.preventDefault()
            setDragActive(true)
          }}
          onDragLeave={(e) => {
            e.preventDefault()
            setDragActive(false)
          }}
          onDrop={handleDrop}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.png,.jpg,.jpeg"
            hidden
            onChange={(e) => validateAndSelectFile(e.target.files?.[0])}
          />
          <div className="dropzone-icon-wrap" aria-hidden="true">
            <UploadCloud size={26} />
          </div>
          <div className="dropzone-title">Drag &amp; drop your hospital bill here</div>
          <p className="dropzone-desc">
            Or click to browse from your device. Digital PDFs extract via PyMuPDF; scanned PDFs and images use Tesseract OCR when available.
          </p>
          <div className="dropzone-formats">
            <span className="format-chip">PDF (Digital &amp; Scanned)</span>
            <span className="format-chip">PNG / JPG / JPEG</span>
            <span className="format-chip">Max {MAX_FILE_SIZE_MB} MB</span>
          </div>
        </div>

        <div className="upload-side-panel">
          <div className="upload-checklist">
            <div className="upload-check-item">
              <CheckCircle2 size={16} className="upload-check-icon" />
              <span>Extracts hospital name, bill number, date &amp; total</span>
            </div>
            <div className="upload-check-item">
              <CheckCircle2 size={16} className="upload-check-icon" />
              <span>Extracts service/medicine, qty, unit price &amp; line total</span>
            </div>
            <div className="upload-check-item">
              <CheckCircle2 size={16} className="upload-check-icon" />
              <span>Editable review table highlights missing or corrected fields</span>
            </div>
          </div>

          {validationError && <div className="upload-error-note">{validationError}</div>}

          {selectedFile ? (
            <div className="selected-file-box">
              <div className="selected-file-row">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <FileText size={16} color="#0284c7" />
                  <span className="selected-file-name">{selectedFile.name}</span>
                </span>
                <button
                  type="button"
                  className="topnav-search-clear"
                  style={{ position: 'static', transform: 'none' }}
                  onClick={clearSelection}
                  disabled={isUploading}
                  aria-label="Remove selected file"
                >
                  <Trash2 size={15} />
                </button>
              </div>
              <div className="case-sub">
                Size: {formatFileSize(selectedFile.size)} • Type: {selectedFile.type || 'Document'}
              </div>
            </div>
          ) : (
            <div className="upload-status-note">
              <Info size={14} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />
              Select a bill to upload and extract fields. Uploaded contents are processed in memory and never logged.
            </div>
          )}

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-primary"
              style={{ flex: 1 }}
              disabled={!selectedFile || isUploading}
              onClick={handleUploadAndExtract}
            >
              {isUploading ? (
                <>
                  <Loader2 size={16} className="spin-icon" />
                  <span>Extracting Bill...</span>
                </>
              ) : (
                <span>Upload &amp; Extract Bill</span>
              )}
            </button>
            <button type="button" className="btn-secondary" onClick={onOpenAuditorInfo}>
              Pipeline Status
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}
