import { AlertTriangle, CheckCircle2, FileSpreadsheet, Shield } from 'lucide-react'
import { formatINR } from '../../utils/currency'

function MetricTile({ label, value, sublabel, accent = '#0b1f3a' }) {
  return (
    <div
      style={{
        padding: '10px 12px',
        borderRadius: 10,
        border: '1px solid #e2e8f0',
        background: '#ffffff',
      }}
    >
      <div style={{ fontSize: 11, fontWeight: 600, color: '#64748b', textTransform: 'uppercase' }}>
        {label}
      </div>
      <div style={{ fontSize: 18, fontWeight: 700, color: accent, marginTop: 4 }}>{value}</div>
      {sublabel && <div style={{ fontSize: 11, color: '#475569', marginTop: 2 }}>{sublabel}</div>}
    </div>
  )
}

export default function HistoricalUtilisationSummary({ profile }) {
  if (!profile) return null

  const actual = profile.actual_verified_financials
  const est = profile.insurance_estimates
  const linkingReport = profile.linking_report

  return (
    <div style={{ display: 'grid', gap: 16, marginBottom: 16 }}>
      {linkingReport &&
        (linkingReport.duplicate_links_skipped.length > 0 ||
          linkingReport.duplicate_bill_evaluations_skipped.length > 0 ||
          linkingReport.duplicate_bill_sessions_skipped.length > 0) && (
          <div
            style={{
              padding: '10px 14px',
              borderRadius: 10,
              background: '#fffbeb',
              border: '1px solid #fcd34d',
              fontSize: 13,
              color: '#92400e',
            }}
          >
            <strong>Duplicate Prevention Active:</strong> Skipped duplicate links/evaluations to prevent
            expense or utilisation inflation (
            {[
              ...linkingReport.duplicate_links_skipped,
              ...linkingReport.duplicate_bill_evaluations_skipped,
              ...linkingReport.duplicate_bill_sessions_skipped,
            ].join(', ')}
            ).
          </div>
        )}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: 16,
        }}
      >
        <article className="card" style={{ borderTop: '4px solid #0b1f3a' }}>
          <div className="card-header">
            <div>
              <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <CheckCircle2 size={18} color="#0b1f3a" />
                Actual Verified Financial Records
              </h2>
              <p className="card-subtitle">
                Derived strictly from {actual.linked_bills_count} explicitly linked hospital bill(s) and{' '}
                {actual.guardian_linked_sessions_count} Guardian session(s). Zero fabricated entries.
              </p>
            </div>
            <span className="pill-tag">ACTUAL RECORDS</span>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
              gap: 10,
            }}
          >
            <MetricTile
              label="Active Policy-Year Billed"
              value={formatINR(actual.total_billed_active_policy_year)}
              sublabel={`${actual.active_policy_year_bills_count} bill(s) in window`}
            />
            <MetricTile
              label="All Linked Billed Total"
              value={formatINR(actual.total_billed_all_linked)}
              sublabel={`${actual.outside_policy_year_bills_count} outside window · ${actual.undated_bills_count} undated`}
            />
            <MetricTile
              label="Potential Audit Disputed"
              value={formatINR(actual.total_potential_disputed_amount)}
              sublabel={`Confirmed: ${formatINR(actual.total_confirmed_disputed_amount)}`}
              accent="#0284c7"
            />
            <MetricTile
              label="Guardian Confirmed / Potential"
              value={formatINR(actual.guardian_confirmed_financial_amount)}
              sublabel={`Potential impact: ${formatINR(actual.guardian_potential_financial_impact)}`}
              accent="#0d9488"
            />
          </div>

          {actual.notes?.length > 0 && (
            <ul style={{ margin: '10px 0 0', paddingLeft: 18, fontSize: 12, color: '#475569' }}>
              {actual.notes.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          )}
        </article>

        <article className="card" style={{ borderTop: '4px solid #0d9488' }}>
          <div className="card-header">
            <div>
              <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Shield size={18} color="#0d9488" />
                Insurance Coverage Estimates &amp; Capacity
              </h2>
              <p className="card-subtitle">
                {est.policy_boundary_status === 'bounded_policy_year'
                  ? `Policy Window: ${profile.policy_year_start} to ${profile.policy_year_end}`
                  : 'Unbounded: policy-year dates not configured'}
              </p>
            </div>
            <span
              className="pill-tag"
              style={{ background: '#f0fdfa', color: '#0f766e', borderColor: '#99f6e4' }}
            >
              ESTIMATE ONLY · NOT GUARANTEED
            </span>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
              gap: 10,
            }}
          >
            <MetricTile
              label="Utilised Sum Insured (Est.)"
              value={
                est.utilised_sum_insured !== null
                  ? formatINR(est.utilised_sum_insured)
                  : 'Missing Limit'
              }
              sublabel={
                est.utilisation_percentage !== null
                  ? `${est.utilisation_percentage}% of ${formatINR(est.annual_sum_insured)}`
                  : 'Provide annual_sum_insured'
              }
              accent="#0d9488"
            />
            <MetricTile
              label="Remaining Sum Insured (Est.)"
              value={
                est.remaining_sum_insured !== null
                  ? formatINR(est.remaining_sum_insured)
                  : 'Unknown (Missing Limit)'
              }
              sublabel={`Shortfall in year: ${formatINR(est.sum_insured_shortfall_in_year)}`}
              accent="#0b1f3a"
            />
            <MetricTile
              label="Remaining Annual Deductible"
              value={
                est.remaining_annual_deductible !== null
                  ? formatINR(est.remaining_annual_deductible)
                  : 'Unknown (Missing Limit)'
              }
              sublabel={`Absorbed: ${formatINR(est.deductible_absorbed_in_year)}`}
            />
            <MetricTile
              label="Patient Payable (In-Year Est.)"
              value={formatINR(est.cumulative_estimated_patient_payable_in_year)}
              sublabel={`Co-pay recorded: ${formatINR(est.cumulative_copay_recorded_in_year)}`}
              accent="#0284c7"
            />
          </div>

          {!est.policy_complete && (
            <div
              style={{
                marginTop: 10,
                padding: '8px 10px',
                borderRadius: 8,
                background: '#fff7ed',
                border: '1px solid #fed7aa',
                fontSize: 12,
                color: '#9a3412',
                display: 'flex',
                alignItems: 'flex-start',
                gap: 8,
              }}
            >
              <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 1 }} />
              <div>
                <strong>Missing Policy Fields (not invented):</strong>{' '}
                {est.missing_policy_fields.join(', ')}
              </div>
            </div>
          )}

          {est.warnings?.length > 0 && (
            <ul style={{ margin: '8px 0 0', paddingLeft: 18, fontSize: 12, color: '#475569' }}>
              {est.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          )}
        </article>
      </div>

      {(profile.linked_bills.length > 0 || profile.linked_evaluations.length > 0) && (
        <article className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <FileSpreadsheet size={18} color="#0b1f3a" />
                Authorised Linked Records ({profile.linked_bills.length} Bills ·{' '}
                {profile.linked_evaluations.length} Evaluations ·{' '}
                {profile.linked_guardian_sessions.length} Guardian)
              </h2>
            </div>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b' }}>
                  <th style={{ padding: '6px 8px' }}>Type</th>
                  <th style={{ padding: '6px 8px' }}>Reference</th>
                  <th style={{ padding: '6px 8px' }}>Effective Date</th>
                  <th style={{ padding: '6px 8px' }}>Policy-Year Classification</th>
                  <th style={{ padding: '6px 8px', textAlign: 'right' }}>Total / Covered Est.</th>
                  <th style={{ padding: '6px 8px' }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {profile.linked_bills.map((bill) => (
                  <tr key={bill.audit_id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '6px 8px', fontWeight: 600 }}>Actual Bill</td>
                    <td style={{ padding: '6px 8px' }}>
                      {bill.audit_id} ({bill.hospital_name || 'Hospital'})
                    </td>
                    <td style={{ padding: '6px 8px' }}>{bill.effective_date || 'Missing'}</td>
                    <td style={{ padding: '6px 8px' }}>{bill.policy_year_classification}</td>
                    <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 600 }}>
                      {formatINR(bill.total_bill_amount)}
                    </td>
                    <td style={{ padding: '6px 8px' }}>{bill.audit_status}</td>
                  </tr>
                ))}
                {profile.linked_evaluations.map((ev) => (
                  <tr key={ev.evaluation_id} style={{ borderBottom: '1px solid #f1f5f9', background: '#f8fafc' }}>
                    <td style={{ padding: '6px 8px', fontWeight: 600, color: '#0f766e' }}>
                      Insurance Estimate
                    </td>
                    <td style={{ padding: '6px 8px' }}>
                      {ev.evaluation_id}
                      {ev.linked_audit_id ? ` → ${ev.linked_audit_id}` : ''}
                    </td>
                    <td style={{ padding: '6px 8px' }}>{ev.effective_date || 'Missing'}</td>
                    <td style={{ padding: '6px 8px' }}>{ev.policy_year_classification}</td>
                    <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 600 }}>
                      {formatINR(ev.estimated_covered_amount)} est.
                    </td>
                    <td style={{ padding: '6px 8px' }}>{ev.coverage_status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      )}
    </div>
  )
}
