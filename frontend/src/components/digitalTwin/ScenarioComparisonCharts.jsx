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
import { formatINR } from '../../utils/currency'

function CurrencyTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div
      style={{
        backgroundColor: '#ffffff',
        border: '1px solid #bae6fd',
        borderRadius: 10,
        padding: '10px 12px',
        boxShadow: '0 8px 20px rgba(11, 31, 58, 0.1)',
        fontSize: 12,
      }}
    >
      {label && <div style={{ fontWeight: 700, color: '#0b1f3a', marginBottom: 4 }}>{label}</div>}
      {payload.map((entry) => (
        <div key={entry.name} style={{ color: entry.color || '#0b1f3a', fontWeight: 600 }}>
          {entry.name}: {formatINR(entry.value)}
        </div>
      ))}
    </div>
  )
}

export default function ScenarioComparisonCharts({ profile, scenarios }) {
  if (!profile) return null

  const est = profile.insurance_estimates
  const capacityData =
    est.annual_sum_insured !== null
      ? [
          {
            name: 'Utilised (Est.)',
            value: est.utilised_sum_insured || 0,
            color: '#0d9488',
          },
          {
            name: 'Remaining Balance',
            value: est.remaining_sum_insured || 0,
            color: '#0284c7',
          },
        ]
      : []

  const completeScenarios = scenarios.filter((s) => s.calculation_complete)

  const comparisonData = [
    {
      label: 'Actual Baseline (In-Year)',
      covered: est.cumulative_estimated_covered_in_year,
      outOfPocket: est.cumulative_estimated_patient_payable_in_year,
      shortfall: est.sum_insured_shortfall_in_year,
    },
    ...completeScenarios
      .slice()
      .reverse()
      .map((s) => ({
        label: `${s.scenario_name.slice(0, 18)} (Sim)`,
        covered: s.projected_estimated_covered || 0,
        outOfPocket: s.projected_patient_out_of_pocket || 0,
        shortfall: s.projected_shortfall || 0,
      })),
  ]

  const trajectoryData = [
    ...profile.linked_bills.map((bill) => ({
      stage: `${bill.audit_id} (Actual)`,
      billedOrProjected: bill.total_bill_amount,
      coveredShare: 0,
    })),
    ...completeScenarios
      .slice()
      .reverse()
      .map((s) => ({
        stage: `${s.scenario_name.slice(0, 14)} (Hypothetical)`,
        billedOrProjected: s.projected_patient_out_of_pocket || 0,
        coveredShare: s.projected_estimated_covered || 0,
      })),
  ]

  return (
    <section className="charts-grid" aria-label="Digital Twin Financial Projection Charts">
      <article className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Policy-Year Sum Insured Utilisation</h2>
            <p className="card-subtitle">
              Active policy-year estimated usage vs remaining coverage capacity
            </p>
          </div>
          <span className="pill-tag">Insurance Estimate</span>
        </div>

        {capacityData.length > 0 ? (
          <div className="chart-container" style={{ height: 240 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={capacityData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={56}
                  outerRadius={86}
                  paddingAngle={3}
                >
                  {capacityData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip content={<CurrencyTooltip />} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div style={{ padding: 28, textAlign: 'center', fontSize: 13, color: '#64748b' }}>
            Enter Annual Sum Insured on the profile to visualise remaining coverage capacity.
          </div>
        )}
      </article>

      <article className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Actual Baseline vs. What-If Scenarios</h2>
            <p className="card-subtitle">
              Side-by-side comparison of estimated insurer share, patient out-of-pocket, and shortfall
            </p>
          </div>
          <span className="pill-tag">Actual vs Hypothetical</span>
        </div>

        <div className="chart-container" style={{ height: 240 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={comparisonData} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
              <XAxis dataKey="label" stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
              <YAxis stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
              <Tooltip content={<CurrencyTooltip />} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="covered" name="Est. Covered" fill="#0d9488" radius={[6, 6, 0, 0]} />
              <Bar dataKey="outOfPocket" name="Patient Out-of-Pocket" fill="#0b1f3a" radius={[6, 6, 0, 0]} />
              <Bar dataKey="shortfall" name="Shortfall Risk" fill="#dc2626" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </article>

      {trajectoryData.length > 0 && (
        <article className="card" style={{ gridColumn: '1 / -1' }}>
          <div className="card-header">
            <div>
              <h2 className="card-title">Historical Actual Bills &amp; Hypothetical Projection Timeline</h2>
              <p className="card-subtitle">
                Chronological linked bills (Actual) shown before simulated scenarios (Hypothetical)
              </p>
            </div>
            <span className="pill-tag">Non-Destructive Trajectory</span>
          </div>

          <div className="chart-container" style={{ height: 240 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={trajectoryData} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                <XAxis dataKey="stage" stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <YAxis stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip content={<CurrencyTooltip />} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar
                  dataKey="billedOrProjected"
                  name="Actual Billed / Hypothetical Out-of-Pocket"
                  fill="#0b1f3a"
                  radius={[6, 6, 0, 0]}
                />
                <Bar
                  dataKey="coveredShare"
                  name="Hypothetical Insurance Estimate"
                  fill="#38bdf8"
                  radius={[6, 6, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </article>
      )}
    </section>
  )
}
