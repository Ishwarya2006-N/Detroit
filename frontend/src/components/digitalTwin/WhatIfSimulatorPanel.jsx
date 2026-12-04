import { useState } from 'react'
import { Calculator, Sparkles } from 'lucide-react'
import { formatINR } from '../../utils/currency'

const PRESET_SCENARIOS = [
  {
    key: 'planned_procedure',
    label: 'Planned Procedure',
    scenario_type: 'planned_procedure',
    scenario_name: 'Planned Elective Procedure',
    projected_bill_amount: 75000,
    projected_non_covered_amount: 5000,
    network_status_override: '',
    out_of_network_penalty_pct: 0,
    override_annual_sum_insured: '',
    assumed_dispute_recovery_amount: 0,
  },
  {
    key: 'out_of_network_impact',
    label: 'Out-of-Network Impact',
    scenario_type: 'out_of_network_impact',
    scenario_name: 'Out-of-Network Hospital Care (15% Penalty)',
    projected_bill_amount: 75000,
    projected_non_covered_amount: 5000,
    network_status_override: 'out_of_network',
    out_of_network_penalty_pct: 15,
    override_annual_sum_insured: '',
    assumed_dispute_recovery_amount: 0,
  },
  {
    key: 'policy_tier_upgrade',
    label: 'Top-Up Sum Insured',
    scenario_type: 'policy_tier_upgrade',
    scenario_name: 'Top-Up Policy Limit (INR 3,00,000)',
    projected_bill_amount: 75000,
    projected_non_covered_amount: 5000,
    network_status_override: 'in_network',
    out_of_network_penalty_pct: 0,
    override_annual_sum_insured: 300000,
    assumed_dispute_recovery_amount: 0,
  },
  {
    key: 'post_dispute_recovery',
    label: 'Post-Dispute Reduction',
    scenario_type: 'post_dispute_recovery',
    scenario_name: 'After Billing Error Dispute Reduction',
    projected_bill_amount: 75000,
    projected_non_covered_amount: 5000,
    network_status_override: '',
    out_of_network_penalty_pct: 0,
    override_annual_sum_insured: '',
    assumed_dispute_recovery_amount: 8000,
  },
]

export default function WhatIfSimulatorPanel({
  patientId,
  scenarios,
  loading,
  onSimulate,
}) {
  const [scenarioName, setScenarioName] = useState('Planned Elective Procedure')
  const [scenarioType, setScenarioType] = useState('planned_procedure')
  const [projectedBillAmount, setProjectedBillAmount] = useState('75000')
  const [nonCoveredAmount, setNonCoveredAmount] = useState('5000')
  const [networkOverride, setNetworkOverride] = useState('')
  const [oonPenaltyPct, setOonPenaltyPct] = useState('0')
  const [overrideSumInsured, setOverrideSumInsured] = useState('')
  const [overrideDeductible, setOverrideDeductible] = useState('')
  const [overrideCopayPct, setOverrideCopayPct] = useState('')
  const [disputeRecovery, setDisputeRecovery] = useState('0')
  const [notes, setNotes] = useState('')

  if (!patientId) return null

  const applyPreset = (preset) => {
    setScenarioName(preset.scenario_name)
    setScenarioType(preset.scenario_type)
    setProjectedBillAmount(String(preset.projected_bill_amount))
    setNonCoveredAmount(String(preset.projected_non_covered_amount))
    setNetworkOverride(preset.network_status_override)
    setOonPenaltyPct(String(preset.out_of_network_penalty_pct))
    setOverrideSumInsured(
      preset.override_annual_sum_insured ? String(preset.override_annual_sum_insured) : ''
    )
    setDisputeRecovery(String(preset.assumed_dispute_recovery_amount))
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    const payload = {
      patient_id: patientId,
      scenario_name: scenarioName.trim() || 'Custom What-If Scenario',
      scenario_type: scenarioType,
      projected_bill_amount: Number(projectedBillAmount),
      projected_non_covered_amount: Number(nonCoveredAmount || 0),
      out_of_network_penalty_pct: Number(oonPenaltyPct || 0),
      assumed_dispute_recovery_amount: Number(disputeRecovery || 0),
    }
    if (networkOverride) payload.network_status_override = networkOverride
    if (overrideSumInsured !== '') payload.override_annual_sum_insured = Number(overrideSumInsured)
    if (overrideDeductible !== '') payload.override_annual_deductible = Number(overrideDeductible)
    if (overrideCopayPct !== '') payload.override_copay_percentage = Number(overrideCopayPct)
    if (notes.trim()) payload.notes = notes.trim()
    onSimulate(payload)
  }

  return (
    <article className="card" style={{ marginBottom: 16, borderTop: '4px solid #0284c7' }}>
      <div className="card-header">
        <div>
          <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Calculator size={18} color="#0284c7" />
            Financial What-If Scenario Simulator
          </h2>
          <p className="card-subtitle">
            Non-destructive hypothetical cost modeling. Simulations never alter hospital bills,
            insurance evaluations, or Guardian sessions.
          </p>
        </div>
        <span
          className="pill-tag"
          style={{ background: '#eff6ff', color: '#0369a1', borderColor: '#bae6fd' }}
        >
          HYPOTHETICAL SIMULATION ONLY
        </span>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
        {PRESET_SCENARIOS.map((preset) => (
          <button
            key={preset.key}
            type="button"
            className="btn btn-secondary"
            style={{ fontSize: 12, padding: '5px 10px' }}
            onClick={() => applyPreset(preset)}
          >
            <Sparkles size={13} />
            {preset.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} style={{ display: 'grid', gap: 12 }}>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))',
            gap: 10,
          }}
        >
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Scenario Name
            <input
              type="text"
              required
              value={scenarioName}
              onChange={(e) => setScenarioName(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Scenario Type
            <select
              value={scenarioType}
              onChange={(e) => setScenarioType(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            >
              <option value="planned_procedure">Planned Procedure</option>
              <option value="out_of_network_impact">Out-of-Network Impact</option>
              <option value="policy_tier_upgrade">Policy Tier Upgrade</option>
              <option value="post_dispute_recovery">Post-Dispute Recovery</option>
              <option value="custom_what_if">Custom What-If</option>
            </select>
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Projected Gross Bill (INR)
            <input
              type="number"
              required
              min="1"
              step="1"
              value={projectedBillAmount}
              onChange={(e) => setProjectedBillAmount(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Projected Non-Covered Exclusions (INR)
            <input
              type="number"
              min="0"
              step="1"
              value={nonCoveredAmount}
              onChange={(e) => setNonCoveredAmount(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Network Override (optional)
            <select
              value={networkOverride}
              onChange={(e) => setNetworkOverride(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            >
              <option value="">Use Profile Setting</option>
              <option value="in_network">In-Network</option>
              <option value="out_of_network">Out-of-Network</option>
            </select>
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Out-of-Network Penalty %
            <input
              type="number"
              min="0"
              max="100"
              step="1"
              value={oonPenaltyPct}
              onChange={(e) => setOonPenaltyPct(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Override Sum Insured (optional)
            <input
              type="number"
              min="0"
              step="1"
              value={overrideSumInsured}
              onChange={(e) => setOverrideSumInsured(e.target.value)}
              placeholder="Profile default"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Override Deductible (optional)
            <input
              type="number"
              min="0"
              step="1"
              value={overrideDeductible}
              onChange={(e) => setOverrideDeductible(e.target.value)}
              placeholder="Profile default"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Override Co-pay % (optional)
            <input
              type="number"
              min="0"
              max="100"
              step="1"
              value={overrideCopayPct}
              onChange={(e) => setOverrideCopayPct(e.target.value)}
              placeholder="Profile default"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Assumed Dispute Reduction (INR)
            <input
              type="number"
              min="0"
              step="1"
              value={disputeRecovery}
              onChange={(e) => setDisputeRecovery(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4, gridColumn: 'span 2' }}>
            Scenario Notes (Non-PII)
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional modeling assumptions"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? 'Running Simulation...' : 'Run What-If Projection'}
          </button>
        </div>
      </form>

      {scenarios.length > 0 && (
        <div style={{ marginTop: 16, overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b' }}>
                <th style={{ padding: '6px 8px' }}>Hypothetical Scenario</th>
                <th style={{ padding: '6px 8px', textAlign: 'right' }}>Effective Bill</th>
                <th style={{ padding: '6px 8px', textAlign: 'right' }}>Est. Covered</th>
                <th style={{ padding: '6px 8px', textAlign: 'right' }}>Patient Out-of-Pocket</th>
                <th style={{ padding: '6px 8px', textAlign: 'right' }}>Shortfall</th>
                <th style={{ padding: '6px 8px', textAlign: 'right' }}>Remaining Balance</th>
                <th style={{ padding: '6px 8px' }}>Risk / Status</th>
              </tr>
            </thead>
            <tbody>
              {scenarios.map((s) => (
                <tr key={s.scenario_id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                  <td style={{ padding: '7px 8px' }}>
                    <div style={{ fontWeight: 600, color: '#0b1f3a' }}>{s.scenario_name}</div>
                    <div style={{ fontSize: 11, color: '#64748b' }}>
                      {s.scenario_id} · {s.network_status_used}
                    </div>
                  </td>
                  <td style={{ padding: '7px 8px', textAlign: 'right' }}>
                    {formatINR(s.effective_bill_after_dispute)}
                  </td>
                  <td style={{ padding: '7px 8px', textAlign: 'right', color: '#0d9488', fontWeight: 600 }}>
                    {s.calculation_complete ? formatINR(s.projected_estimated_covered) : 'Incomplete'}
                  </td>
                  <td style={{ padding: '7px 8px', textAlign: 'right', color: '#0b1f3a', fontWeight: 700 }}>
                    {s.calculation_complete ? formatINR(s.projected_patient_out_of_pocket) : 'Incomplete'}
                  </td>
                  <td style={{ padding: '7px 8px', textAlign: 'right', color: s.projected_shortfall > 0 ? '#dc2626' : '#475569' }}>
                    {s.calculation_complete ? formatINR(s.projected_shortfall) : '—'}
                  </td>
                  <td style={{ padding: '7px 8px', textAlign: 'right' }}>
                    {s.calculation_complete ? formatINR(s.post_scenario_remaining_balance) : '—'}
                  </td>
                  <td style={{ padding: '7px 8px' }}>
                    {s.calculation_complete ? (
                      <span
                        style={{
                          padding: '2px 8px',
                          borderRadius: 999,
                          fontSize: 11,
                          fontWeight: 600,
                          background:
                            s.risk_level === 'high_shortfall_risk'
                              ? '#fee2e2'
                              : s.risk_level === 'moderate'
                                ? '#fef3c7'
                                : '#dcfce7',
                          color:
                            s.risk_level === 'high_shortfall_risk'
                              ? '#991b1b'
                              : s.risk_level === 'moderate'
                                ? '#92400e'
                                : '#166534',
                        }}
                      >
                        {s.risk_level}
                      </span>
                    ) : (
                      <span style={{ color: '#b45309', fontSize: 11 }}>
                        Missing: {s.missing_policy_fields_for_simulation.join(', ')}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  )
}
