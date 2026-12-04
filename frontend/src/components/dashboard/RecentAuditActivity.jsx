import { RECENT_AUDIT_ACTIVITY } from '../../data/previewData'
import { formatINR } from '../../utils/currency'

export default function RecentAuditActivity({ searchQuery }) {
  const normalizedQuery = searchQuery.trim().toLowerCase()

  const filteredRows = RECENT_AUDIT_ACTIVITY.filter((row) => {
    if (!normalizedQuery) return true
    return (
      row.id.toLowerCase().includes(normalizedQuery) ||
      row.facility.toLowerCase().includes(normalizedQuery) ||
      row.billType.toLowerCase().includes(normalizedQuery) ||
      row.status.toLowerCase().includes(normalizedQuery)
    )
  })

  return (
    <section className="card" aria-label="Recent Audit Activity">
      <div className="card-header">
        <div>
          <h2 className="card-title">Recent Audit Activity</h2>
          <p className="card-subtitle">
            Illustrative preview queue in INR (₹) showing how completed bill reviews will appear
          </p>
        </div>
        <span className="pill-tag">Sample Preview Data • Not Real Patient Records</span>
      </div>

      <div className="table-scroll">
        <table className="audit-table">
          <thead>
            <tr>
              <th>Audit ID</th>
              <th>Facility &amp; Statement Type</th>
              <th>Date</th>
              <th>Billed Total (₹)</th>
              <th>Flagged</th>
              <th>Disputed Variance (₹)</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {filteredRows.length === 0 ? (
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', color: '#64748b', padding: 28 }}>
                  No preview entries match &ldquo;{searchQuery}&rdquo;.
                </td>
              </tr>
            ) : (
              filteredRows.map((row) => (
                <tr key={row.id}>
                  <td>
                    <span className="case-id">{row.id}</span>
                  </td>
                  <td>
                    <div className="case-id">{row.facility}</div>
                    <div className="case-sub">{row.billType}</div>
                  </td>
                  <td className="tabular-nums">{row.uploadedDate}</td>
                  <td className="tabular-nums">{formatINR(row.billedTotal)}</td>
                  <td className="tabular-nums">{row.flaggedItems} items</td>
                  <td className="tabular-nums" style={{ fontWeight: 700, color: '#0f766e' }}>
                    {formatINR(row.potentialSavings)}
                  </td>
                  <td>
                    <span className={`status-badge ${row.statusTone}`}>{row.status}</span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}
