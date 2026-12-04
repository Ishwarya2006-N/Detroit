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
  FLAGGED_CATEGORY_BREAKDOWN,
  MONTHLY_AUDIT_TREND,
} from '../../data/previewData'
import { formatINR } from '../../utils/currency'

function MonthlyTrendTooltip({ active, payload, label }) {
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
      <div style={{ fontWeight: 700, color: '#0b1f3a', marginBottom: 4 }}>{label} (Sample)</div>
      <div style={{ color: '#0b1f3a' }}>Bills Audited: {row?.billsAudited}</div>
      <div style={{ color: '#0d9488' }}>Items Flagged: {row?.itemsFlagged}</div>
      <div style={{ color: '#0284c7', fontWeight: 600, marginTop: 3 }}>
        Disputed Variance: {formatINR(row?.disputedAmountInr, { decimals: 0 })}
      </div>
    </div>
  )
}

export default function AuditSummaryCharts() {
  const latestTrend = MONTHLY_AUDIT_TREND[MONTHLY_AUDIT_TREND.length - 1]

  return (
    <section className="charts-grid" aria-label="Audit Summary Charts">
      <article className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Audit Volume &amp; Flagged Items Trend</h2>
            <p className="card-subtitle">
              Monthly bills audited, flagged items, and sample INR variance (latest:{' '}
              {formatINR(latestTrend?.disputedAmountInr, { decimals: 0 })})
            </p>
          </div>
          <span className="pill-tag">Sample Preview (INR)</span>
        </div>

        <div className="chart-container">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={MONTHLY_AUDIT_TREND} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
              <XAxis dataKey="month" stroke="#64748b" fontSize={12} tickLine={false} axisLine={false} />
              <YAxis stroke="#64748b" fontSize={12} tickLine={false} axisLine={false} />
              <Tooltip content={<MonthlyTrendTooltip />} />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
              <Bar
                dataKey="billsAudited"
                name="Bills Audited"
                fill="#0b1f3a"
                radius={[6, 6, 0, 0]}
                barSize={22}
              />
              <Bar
                dataKey="itemsFlagged"
                name="Items Flagged"
                fill="#0d9488"
                radius={[6, 6, 0, 0]}
                barSize={22}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </article>

      <article className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Flagged Issue Categories</h2>
            <p className="card-subtitle">Illustrative distribution across MediAudit AI checks</p>
          </div>
          <span className="pill-tag">Sample Preview</span>
        </div>

        <div className="chart-container" style={{ height: 220 }}>
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={FLAGGED_CATEGORY_BREAKDOWN}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                innerRadius={56}
                outerRadius={86}
                paddingAngle={3}
              >
                {FLAGGED_CATEGORY_BREAKDOWN.map((entry) => (
                  <Cell key={entry.name} fill={entry.color} />
                ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  backgroundColor: '#ffffff',
                  borderColor: '#bae6fd',
                  borderRadius: '10px',
                  fontSize: '13px',
                }}
              />
            </PieChart>
          </ResponsiveContainer>
        </div>

        <div className="legend-list">
          {FLAGGED_CATEGORY_BREAKDOWN.map((item) => (
            <div key={item.name} className="legend-item">
              <span className="legend-left">
                <span className="legend-swatch" style={{ backgroundColor: item.color }} />
                <span>{item.name}</span>
              </span>
              <span className="legend-value tabular-nums">{item.value}</span>
            </div>
          ))}
        </div>
      </article>
    </section>
  )
}
