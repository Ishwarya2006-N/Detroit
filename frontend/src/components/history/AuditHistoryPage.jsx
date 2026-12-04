import { useCallback, useEffect, useState } from 'react'
import {
  Clock,
  Eye,
  FileText,
  Info,
  RefreshCw,
  Search,
  UploadCloud,
  X,
} from 'lucide-react'
import {
  fetchAuditHistory,
  fetchAuditHistoryDetail,
  fetchHistorySummary,
} from '../../services/api'
import { formatINR } from '../../utils/currency'

const AUDIT_STATUS_OPTIONS = [
  { value: 'all', label: 'All Audit Statuses' },
  { value: 'Pending Review', label: 'Pending Review' },
  { value: 'Reviewed - Discrepancies Confirmed', label: 'Reviewed - Discrepancies Confirmed' },
  { value: 'Reviewed - All Dismissed', label: 'Reviewed - All Dismissed' },
  { value: 'Completed - No Issues', label: 'Completed - No Issues' },
]

function getAuditStatusPillClass(statusText) {
  if (statusText === 'Completed - No Issues') return 'origin-extracted'
  if (statusText === 'Pending Review') return 'origin-corrected'
  if (statusText.includes('Confirmed')) return 'origin-missing'
  return 'origin-manual'
}

function getDisputeStatusPillClass(statusText) {
  if (statusText === 'Approved') return 'origin-extracted'
  if (statusText === 'Draft') return 'origin-corrected'
  return 'origin-dismissed'
}

export default function AuditHistoryPage({
  globalSearchQuery = '',
  onGoToUpload,
  onGoToDispute,
}) {
  const [search, setSearch] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')

  const [historyData, setHistoryData] = useState(null)
  const [summaryData, setSummaryData] = useState(null)
  const [selectedDetail, setSelectedDetail] = useState(null)

  const [loading, setLoading] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const effectiveSearch = search.trim() || globalSearchQuery.trim()

  const fetchAndSetHistory = useCallback(async () => {
    const filters = {
      search: effectiveSearch,
      start_date: startDate,
      end_date: endDate,
      audit_status: statusFilter,
    }
    const [listRes, sumRes] = await Promise.all([
      fetchAuditHistory(filters),
      fetchHistorySummary({ start_date: startDate, end_date: endDate, audit_status: statusFilter }),
    ])
    return { listRes, sumRes }
  }, [effectiveSearch, startDate, endDate, statusFilter])

  useEffect(() => {
    let cancelled = false
    fetchAndSetHistory()
      .then(({ listRes, sumRes }) => {
        if (cancelled) return
        setHistoryData(listRes)
        setSummaryData(sumRes)
        setErrorMsg('')
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setErrorMsg(err instanceof Error ? err.message : 'Unable to load audit history.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [fetchAndSetHistory])

  const loadHistory = async () => {
    setLoading(true)
    setErrorMsg('')
    try {
      const { listRes, sumRes } = await fetchAndSetHistory()
      setHistoryData(listRes)
      setSummaryData(sumRes)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load audit history.')
    } finally {
      setLoading(false)
    }
  }

  const handleViewDetails = async (auditId) => {
    setLoadingDetail(true)
    setErrorMsg('')
    try {
      const detail = await fetchAuditHistoryDetail(auditId)
      setSelectedDetail(detail)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load audit details.')
    } finally {
      setLoadingDetail(false)
    }
  }

  const handleResetFilters = () => {
    setSearch('')
    setStartDate('')
    setEndDate('')
    setStatusFilter('all')
  }

  const records = historyData?.records || []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      {/* Storage Honesty Banner */}
      <div className="extraction-banner banner-warning" role="note" style={{ marginBottom: 0 }}>
        <div className="extraction-banner-main">
          <Info size={18} style={{ flexShrink: 0 }} />
          <div>
            <strong>Session In-Memory Audit History:</strong>{' '}
            {historyData?.storage_notice ||
              'Records reflect real audits executed in the current backend session and reset when the backend restarts (no permanent database storage yet).'}
          </div>
        </div>
      </div>

      {/* History Summary Strip */}
      {summaryData && (
        <section className="audit-kpi-strip" aria-label="Audit History Summary" style={{ marginBottom: 0 }}>
          <div className="audit-stat-box">
            <span className="audit-stat-label">Session Bills Audited</span>
            <strong className="audit-stat-value tabular-nums">{summaryData.total_bills_audited}</strong>
            <span className="audit-stat-sub">Real audited records only</span>
          </div>
          <div className="audit-stat-box">
            <span className="audit-stat-label">Total Billed Amount (₹)</span>
            <strong className="audit-stat-value tabular-nums">{formatINR(summaryData.total_billed_amount)}</strong>
            <span className="audit-stat-sub">{summaryData.total_flagged_findings} total finding(s)</span>
          </div>
          <div className="audit-stat-box">
            <span className="audit-stat-label">Potential Disputed (₹)</span>
            <strong className="audit-stat-value tabular-nums" style={{ color: '#0f766e' }}>
              {formatINR(summaryData.total_potential_disputed_amount)}
            </strong>
            <span className="audit-stat-sub">
              Confirmed: {formatINR(summaryData.total_confirmed_disputed_amount)}
            </span>
          </div>
          <div className="audit-stat-box">
            <span className="audit-stat-label">Findings Breakdown</span>
            <strong className="audit-stat-value tabular-nums">
              {summaryData.confirmed_findings} / {summaryData.pending_review_findings}
            </strong>
            <span className="audit-stat-sub">
              Confirmed / Pending ({summaryData.dismissed_findings} dismissed)
            </span>
          </div>
        </section>
      )}

      {/* Search & Filters */}
      <section className="card" aria-label="Audit History Controls">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Clock size={18} color="#0d9488" />
              <span>Audit History</span>
            </h2>
            <p className="card-subtitle">
              Search by hospital or bill number, filter by audit date or status, and inspect line-item findings.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn-secondary" onClick={loadHistory} disabled={loading}>
              <RefreshCw size={14} className={loading ? 'spin-icon' : ''} />
              <span>Refresh</span>
            </button>
            <button type="button" className="btn-primary" onClick={onGoToUpload}>
              <UploadCloud size={15} />
              <span>Audit New Bill</span>
            </button>
          </div>
        </div>

        <div className="history-filter-grid">
          <div className="bill-field-card">
            <label htmlFor="hist-search" className="bill-field-label">
              Search Hospital / Bill # / ID
            </label>
            <div style={{ position: 'relative' }}>
              <Search
                size={14}
                style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: '#64748b' }}
              />
              <input
                id="hist-search"
                type="search"
                className="bill-input"
                style={{ paddingLeft: 30 }}
                placeholder="e.g. Apollo or ACH-101..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          </div>

          <div className="bill-field-card">
            <label htmlFor="hist-start-date" className="bill-field-label">
              Audit Date From
            </label>
            <input
              id="hist-start-date"
              type="date"
              className="bill-input"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="hist-end-date" className="bill-field-label">
              Audit Date To
            </label>
            <input
              id="hist-end-date"
              type="date"
              className="bill-input"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="hist-status" className="bill-field-label">
              Audit Status
            </label>
            <select
              id="hist-status"
              className="bill-input"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              {AUDIT_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {(search || startDate || endDate || statusFilter !== 'all') && (
          <div style={{ marginTop: 10 }}>
            <button type="button" className="btn-secondary" onClick={handleResetFilters}>
              Clear Filters
            </button>
          </div>
        )}

        {errorMsg && (
          <div className="upload-error-note" style={{ marginTop: 14 }}>
            {errorMsg}
          </div>
        )}

        {/* Table or Empty State */}
        <div className="table-scroll" style={{ marginTop: 18 }}>
          <table className="audit-table">
            <thead>
              <tr>
                <th>Audit ID</th>
                <th>Hospital Name</th>
                <th>Bill Number</th>
                <th>Audit Date</th>
                <th>Bill Amount (₹)</th>
                <th>Findings</th>
                <th>Disputed (₹)</th>
                <th>Audit Status</th>
                <th>Dispute Letter</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={10} style={{ textAlign: 'center', padding: 28, color: '#64748b' }}>
                    Loading audit history...
                  </td>
                </tr>
              ) : records.length === 0 ? (
                <tr>
                  <td colSpan={10} style={{ textAlign: 'center', padding: 32, color: '#64748b' }}>
                    <strong>No audit history records found.</strong>
                    <div style={{ marginTop: 6, fontSize: '0.84rem' }}>
                      Upload and audit a hospital bill to record real session audit history, or adjust your active filters.
                    </div>
                  </td>
                </tr>
              ) : (
                records.map((rec) => (
                  <tr key={rec.audit_id}>
                    <td className="case-id">{rec.audit_id}</td>
                    <td>{rec.hospital_name || <span className="case-sub">Not specified</span>}</td>
                    <td>{rec.bill_number || <span className="case-sub">Not specified</span>}</td>
                    <td className="tabular-nums">
                      {new Date(rec.audit_timestamp).toLocaleDateString('en-IN')}
                    </td>
                    <td className="tabular-nums" style={{ fontWeight: 600 }}>
                      {formatINR(rec.total_bill_amount)}
                    </td>
                    <td className="tabular-nums">
                      <strong>{rec.flagged_findings_count}</strong>
                      <div className="case-sub">
                        {rec.confirmed_findings_count}C / {rec.needs_review_findings_count}R /{' '}
                        {rec.dismissed_findings_count}D
                      </div>
                    </td>
                    <td className="tabular-nums" style={{ fontWeight: 700, color: '#0f766e' }}>
                      {formatINR(rec.potential_disputed_amount)}
                    </td>
                    <td>
                      <span className={`origin-pill ${getAuditStatusPillClass(rec.audit_status)}`}>
                        {rec.audit_status}
                      </span>
                    </td>
                    <td>
                      <span className={`origin-pill ${getDisputeStatusPillClass(rec.dispute_status)}`}>
                        {rec.dispute_status}
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn-secondary"
                        style={{ padding: '6px 10px', fontSize: '0.78rem' }}
                        disabled={loadingDetail}
                        onClick={() => handleViewDetails(rec.audit_id)}
                      >
                        <Eye size={13} />
                        <span>View Details</span>
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Audit Detail Drawer / Card */}
      {selectedDetail && (
        <section className="card audit-results-card" aria-label="Audit Record Details">
          <div className="card-header">
            <div>
              <h2 className="card-title">
                Audit Details: {selectedDetail.audit_id}
              </h2>
              <p className="card-subtitle">
                {selectedDetail.hospital_name || 'Hospital Not Specified'} • Bill #
                {selectedDetail.bill_number || 'N/A'} • Bill Date: {selectedDetail.bill_date || 'N/A'} • Audited:{' '}
                {new Date(selectedDetail.audit_timestamp).toLocaleString('en-IN')}
              </p>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              {onGoToDispute && (
                <button type="button" className="btn-secondary" onClick={onGoToDispute}>
                  <FileText size={14} />
                  <span>Dispute Letters</span>
                </button>
              )}
              <button
                type="button"
                className="icon-reset-btn"
                onClick={() => setSelectedDetail(null)}
                aria-label="Close audit details"
              >
                <X size={15} />
              </button>
            </div>
          </div>

          <div className="audit-kpi-strip" style={{ marginBottom: 16 }}>
            <div className="audit-stat-box">
              <span className="audit-stat-label">Bill Total</span>
              <strong className="audit-stat-value tabular-nums">
                {formatINR(selectedDetail.total_bill_amount)}
              </strong>
              <span className="audit-stat-sub">
                {selectedDetail.audited_line_items_count} line items audited
              </span>
            </div>
            <div className="audit-stat-box">
              <span className="audit-stat-label">Potential Disputed</span>
              <strong className="audit-stat-value tabular-nums" style={{ color: '#0f766e' }}>
                {formatINR(selectedDetail.potential_disputed_amount)}
              </strong>
              <span className="audit-stat-sub">
                Confirmed: {formatINR(selectedDetail.confirmed_disputed_amount)}
              </span>
            </div>
            <div className="audit-stat-box">
              <span className="audit-stat-label">Audit Status</span>
              <div style={{ marginTop: 4 }}>
                <span className={`origin-pill ${getAuditStatusPillClass(selectedDetail.audit_status)}`}>
                  {selectedDetail.audit_status}
                </span>
              </div>
            </div>
            <div className="audit-stat-box">
              <span className="audit-stat-label">Dispute Status</span>
              <div style={{ marginTop: 4 }}>
                <span className={`origin-pill ${getDisputeStatusPillClass(selectedDetail.dispute_status)}`}>
                  {selectedDetail.dispute_status}
                  {selectedDetail.dispute_id ? ` (${selectedDetail.dispute_id})` : ''}
                </span>
              </div>
            </div>
          </div>

          {selectedDetail.findings.length === 0 ? (
            <div className="upload-status-note">No findings flagged in this audit record.</div>
          ) : (
            <div className="table-scroll">
              <table className="audit-table">
                <thead>
                  <tr>
                    <th>Service / Medicine</th>
                    <th>Category</th>
                    <th>Severity</th>
                    <th>Original (₹)</th>
                    <th>Disputed (₹)</th>
                    <th>Reviewer Status</th>
                    <th>Explanation</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedDetail.findings.map((f) => (
                    <tr key={f.finding_id}>
                      <td className="case-id">{f.service_name}</td>
                      <td>
                        <span className="pill-tag">{f.issue_category.replace(/_/g, ' ')}</span>
                      </td>
                      <td>{f.severity.toUpperCase()}</td>
                      <td className="tabular-nums">{formatINR(f.original_amount)}</td>
                      <td className="tabular-nums" style={{ fontWeight: 700, color: '#0f766e' }}>
                        {formatINR(f.potential_disputed_amount)}
                      </td>
                      <td>{f.reviewer_status.replace(/_/g, ' ')}</td>
                      <td style={{ fontSize: '0.82rem', color: '#334155', minWidth: 220 }}>{f.explanation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
