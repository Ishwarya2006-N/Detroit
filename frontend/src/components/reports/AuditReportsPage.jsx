import { useCallback, useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  AlertTriangle,
  Download,
  FileBarChart2,
  FileSpreadsheet,
  IndianRupee,
  Info,
  RefreshCw,
  UploadCloud,
} from 'lucide-react'
import {
  downloadAuditReportExport,
  fetchReportsAudits,
  fetchReportsSummary,
} from '../../services/api'
import { formatINR } from '../../utils/currency'

const CATEGORY_COLORS = {
  duplicate_charge: { label: 'Duplicate Charges', color: '#0b1f3a' },
  unusual_price: { label: 'Unusual Prices', color: '#0d9488' },
  excess_quantity: { label: 'Excess Quantities', color: '#0284c7' },
  non_covered_item: { label: 'Non-Covered Items', color: '#38bdf8' },
}

const AUDIT_STATUS_OPTIONS = [
  { value: 'all', label: 'All Audit Statuses' },
  { value: 'Pending Review', label: 'Pending Review' },
  { value: 'Reviewed - Discrepancies Confirmed', label: 'Reviewed - Discrepancies Confirmed' },
  { value: 'Reviewed - All Dismissed', label: 'Reviewed - All Dismissed' },
  { value: 'Completed - No Issues', label: 'Completed - No Issues' },
]

function ReportActivityTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  const row = payload[0]?.payload
  return (
    <div
      style={{
        backgroundColor: '#ffffff',
        border: '1px solid #bae6fd',
        borderRadius: '10px',
        padding: '10px 12px',
        boxShadow: '0 8px 20px rgba(11, 31, 58, 0.1)',
        fontSize: '13px',
      }}
    >
      <div style={{ fontWeight: 700, color: '#0b1f3a', marginBottom: 4 }}>{label}</div>
      <div>Bills Audited: {row?.bills_audited}</div>
      <div style={{ color: '#0d9488' }}>Flagged Findings: {row?.flagged_findings}</div>
      <div style={{ color: '#0b1f3a', marginTop: 3 }}>Billed: {formatINR(row?.billed_amount)}</div>
      <div style={{ color: '#0284c7', fontWeight: 600 }}>Disputed: {formatINR(row?.disputed_amount)}</div>
    </div>
  )
}

export default function AuditReportsPage({ onGoToUpload }) {
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')

  const [summary, setSummary] = useState(null)
  const [auditsResp, setAuditsResp] = useState(null)
  const [loading, setLoading] = useState(true)
  const [exportingFormat, setExportingFormat] = useState('')
  const [errorMsg, setErrorMsg] = useState('')

  const fetchReportsPayload = useCallback(async () => {
    const filters = {
      start_date: startDate,
      end_date: endDate,
      audit_status: statusFilter,
    }
    const [sumRes, listRes] = await Promise.all([
      fetchReportsSummary(filters),
      fetchReportsAudits(filters),
    ])
    return { sumRes, listRes }
  }, [startDate, endDate, statusFilter])

  useEffect(() => {
    let cancelled = false
    fetchReportsPayload()
      .then(({ sumRes, listRes }) => {
        if (cancelled) return
        setSummary(sumRes)
        setAuditsResp(listRes)
        setErrorMsg('')
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setErrorMsg(err instanceof Error ? err.message : 'Unable to load audit reports.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [fetchReportsPayload])

  const loadReports = async () => {
    setLoading(true)
    setErrorMsg('')
    try {
      const { sumRes, listRes } = await fetchReportsPayload()
      setSummary(sumRes)
      setAuditsResp(listRes)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load audit reports.')
    } finally {
      setLoading(false)
    }
  }

  const handleExport = async (format) => {
    setExportingFormat(format)
    setErrorMsg('')
    try {
      await downloadAuditReportExport(format, {
        start_date: startDate,
        end_date: endDate,
        audit_status: statusFilter,
      })
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : `Failed to export ${format.toUpperCase()}.`)
    } finally {
      setExportingFormat('')
    }
  }

  const categoryChartData = Object.entries(CATEGORY_COLORS).map(([key, meta]) => ({
    key,
    name: meta.label,
    value: summary?.category_distribution?.[key] || 0,
    color: meta.color,
  }))

  const hasCategoryData = categoryChartData.some((item) => item.value > 0)
  const statusDistribution = Object.entries(summary?.audit_status_distribution || {})
  const records = auditsResp?.records || []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      {/* Accuracy & Session Storage Notice */}
      <div className="extraction-banner banner-warning" role="note" style={{ marginBottom: 0 }}>
        <div className="extraction-banner-main">
          <Info size={18} style={{ flexShrink: 0 }} />
          <div>
            <strong>Live Audit Reports (Actual Records Only):</strong>{' '}
            {summary?.storage_notice ||
              'Reports aggregate only actual audited bills from this backend session (preview sample figures are excluded) and reset when the backend restarts.'}
          </div>
        </div>
      </div>

      {/* Filters & Export Header */}
      <section className="card" aria-label="Report Filters and Export">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <FileBarChart2 size={18} color="#0d9488" />
              <span>Audit Reports &amp; Exports</span>
            </h2>
            <p className="card-subtitle">
              Filter session audit records by date range or status and export formatted INR PDF or CSV reports.
            </p>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn-secondary" onClick={loadReports} disabled={loading}>
              <RefreshCw size={14} className={loading ? 'spin-icon' : ''} />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={Boolean(exportingFormat)}
              onClick={() => handleExport('csv')}
            >
              <Download size={14} />
              <span>{exportingFormat === 'csv' ? 'Exporting CSV...' : 'Export CSV'}</span>
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={Boolean(exportingFormat)}
              onClick={() => handleExport('pdf')}
            >
              <Download size={14} />
              <span>{exportingFormat === 'pdf' ? 'Exporting PDF...' : 'Export PDF'}</span>
            </button>
          </div>
        </div>

        <div className="report-filter-grid">
          <div className="bill-field-card">
            <label htmlFor="rep-start-date" className="bill-field-label">
              Date From
            </label>
            <input
              id="rep-start-date"
              type="date"
              className="bill-input"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="rep-end-date" className="bill-field-label">
              Date To
            </label>
            <input
              id="rep-end-date"
              type="date"
              className="bill-input"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>

          <div className="bill-field-card">
            <label htmlFor="rep-status" className="bill-field-label">
              Audit Status
            </label>
            <select
              id="rep-status"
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

        {errorMsg && (
          <div className="upload-error-note" style={{ marginTop: 14 }}>
            {errorMsg}
          </div>
        )}
      </section>

      {/* KPI Cards */}
      <section className="kpi-grid" aria-label="Report KPI Cards">
        <article className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">Total Bills Audited</span>
            <span className="kpi-icon-box kpi-icon-navy">
              <FileSpreadsheet size={20} />
            </span>
          </div>
          <div className="kpi-value tabular-nums">{summary?.total_bills_audited ?? 0}</div>
          <div className="kpi-meta">
            <span>Billed: {formatINR(summary?.total_billed_amount ?? 0)}</span>
          </div>
        </article>

        <article className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">Total Flagged Findings</span>
            <span className="kpi-icon-box kpi-icon-teal">
              <AlertTriangle size={20} />
            </span>
          </div>
          <div className="kpi-value tabular-nums">{summary?.total_flagged_findings ?? 0}</div>
          <div className="kpi-meta">
            <span>
              {summary?.confirmed_findings ?? 0} confirmed • {summary?.pending_review_findings ?? 0} pending •{' '}
              {summary?.dismissed_findings ?? 0} dismissed
            </span>
          </div>
        </article>

        <article className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">Potential Disputed (₹)</span>
            <span className="kpi-icon-box kpi-icon-blue">
              <IndianRupee size={20} />
            </span>
          </div>
          <div className="kpi-value tabular-nums">
            {formatINR(summary?.total_potential_disputed_amount ?? 0)}
          </div>
          <div className="kpi-meta">
            <span>Active potential variances</span>
          </div>
        </article>

        <article className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">Confirmed Disputed (₹)</span>
            <span className="kpi-icon-box kpi-icon-amber">
              <IndianRupee size={20} />
            </span>
          </div>
          <div className="kpi-value tabular-nums">
            {formatINR(summary?.total_confirmed_disputed_amount ?? 0)}
          </div>
          <div className="kpi-meta">
            <span>Reviewer-confirmed total</span>
          </div>
        </article>
      </section>

      {/* Recharts Visualizations + Status Distribution */}
      <section className="charts-grid" aria-label="Audit Report Charts">
        <article className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Audit Activity by Date</h2>
              <p className="card-subtitle">Bills audited vs. flagged findings across session dates</p>
            </div>
            <span className="pill-tag pill-tag-teal">Actual Records</span>
          </div>

          {!summary?.daily_activity?.length ? (
            <div className="upload-status-note" style={{ marginTop: 24 }}>
              No audited bills recorded for the selected date range yet.
              <div style={{ marginTop: 10 }}>
                <button type="button" className="btn-secondary" onClick={onGoToUpload}>
                  <UploadCloud size={14} />
                  <span>Upload &amp; Audit a Bill</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="chart-container">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={summary.daily_activity} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="date" stroke="#64748b" fontSize={12} tickLine={false} axisLine={false} />
                  <YAxis stroke="#64748b" fontSize={12} tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip content={<ReportActivityTooltip />} />
                  <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
                  <Bar dataKey="bills_audited" name="Bills Audited" fill="#0b1f3a" radius={[6, 6, 0, 0]} barSize={24} />
                  <Bar dataKey="flagged_findings" name="Flagged Findings" fill="#0d9488" radius={[6, 6, 0, 0]} barSize={24} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </article>

        <article className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Findings Category &amp; Status Distribution</h2>
              <p className="card-subtitle">Breakdown across real audited bills</p>
            </div>
            <span className="pill-tag">INR Summary</span>
          </div>

          {hasCategoryData ? (
            <div className="chart-container" style={{ height: 210 }}>
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={categoryChartData.filter((d) => d.value > 0)}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={82}
                    paddingAngle={3}
                  >
                    {categoryChartData
                      .filter((d) => d.value > 0)
                      .map((entry) => (
                        <Cell key={entry.key} fill={entry.color} />
                      ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="upload-status-note">No flagged findings in the current filter scope.</div>
          )}

          <div className="legend-list">
            {categoryChartData.map((item) => (
              <div key={item.key} className="legend-item">
                <span className="legend-left">
                  <span className="legend-swatch" style={{ backgroundColor: item.color }} />
                  <span>{item.name}</span>
                </span>
                <span className="legend-value tabular-nums">{item.value}</span>
              </div>
            ))}
          </div>

          <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #e2e8f0' }}>
            <div className="bill-field-label" style={{ marginBottom: 8 }}>
              Audit Status Distribution
            </div>
            {statusDistribution.length === 0 ? (
              <span className="case-sub">No audit statuses recorded yet.</span>
            ) : (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {statusDistribution.map(([st, cnt]) => (
                  <span key={st} className="pill-tag">
                    {st}: {cnt}
                  </span>
                ))}
              </div>
            )}
          </div>
        </article>
      </section>

      {/* Recent Audit Records Table */}
      <section className="card" aria-label="Report Audit Records">
        <div className="card-header">
          <div>
            <h2 className="card-title">Recent Audit Records ({records.length})</h2>
            <p className="card-subtitle">Included in PDF and CSV report exports</p>
          </div>
        </div>

        <div className="table-scroll">
          <table className="audit-table">
            <thead>
              <tr>
                <th>Audit ID</th>
                <th>Hospital</th>
                <th>Bill #</th>
                <th>Audit Date</th>
                <th>Bill Amount (₹)</th>
                <th>Flags (C / R / D)</th>
                <th>Potential Disputed (₹)</th>
                <th>Status</th>
                <th>Dispute Letter</th>
              </tr>
            </thead>
            <tbody>
              {records.length === 0 ? (
                <tr>
                  <td colSpan={9} style={{ textAlign: 'center', padding: 26, color: '#64748b' }}>
                    No audit records match the selected filters.
                  </td>
                </tr>
              ) : (
                records.map((rec) => (
                  <tr key={rec.audit_id}>
                    <td className="case-id">{rec.audit_id}</td>
                    <td>{rec.hospital_name || 'Not specified'}</td>
                    <td>{rec.bill_number || '-'}</td>
                    <td className="tabular-nums">{new Date(rec.audit_timestamp).toLocaleDateString('en-IN')}</td>
                    <td className="tabular-nums">{formatINR(rec.total_bill_amount)}</td>
                    <td className="tabular-nums">
                      {rec.flagged_findings_count} ({rec.confirmed_findings_count}/{rec.needs_review_findings_count}/
                      {rec.dismissed_findings_count})
                    </td>
                    <td className="tabular-nums" style={{ fontWeight: 700, color: '#0f766e' }}>
                      {formatINR(rec.potential_disputed_amount)}
                    </td>
                    <td>{rec.audit_status}</td>
                    <td>{rec.dispute_status}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
