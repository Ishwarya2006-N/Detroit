import { AlertTriangle, CheckSquare, FileSpreadsheet, IndianRupee } from 'lucide-react'
import { DASHBOARD_KPIS } from '../../data/previewData'
import { formatINR } from '../../utils/currency'

const KPI_ICON_MAP = {
  'total-bills': FileSpreadsheet,
  'items-flagged': AlertTriangle,
  'disputed-amount': IndianRupee,
  'pending-approvals': CheckSquare,
}

export default function KpiOverview() {
  return (
    <section aria-label="Dashboard Overview Metrics">
      <div className="kpi-grid">
        {DASHBOARD_KPIS.map((metric) => {
          const Icon = KPI_ICON_MAP[metric.id] || FileSpreadsheet
          const displayValue =
            metric.amountInr !== undefined
              ? formatINR(metric.amountInr, { decimals: 0 })
              : metric.value

          return (
            <article key={metric.id} className="kpi-card">
              <div className="kpi-top">
                <span className="kpi-label">{metric.label}</span>
                <span className={`kpi-icon-box kpi-icon-${metric.tone}`} aria-hidden="true">
                  <Icon size={20} />
                </span>
              </div>
              <div className="kpi-value tabular-nums">{displayValue}</div>
              <div className="kpi-meta">
                <span>{metric.helper}</span>
                <span className="kpi-pill">Sample</span>
              </div>
            </article>
          )
        })}
      </div>
    </section>
  )
}
