import { useState } from 'react'
import { KeyRound, Link2, ShieldAlert, ShieldCheck } from 'lucide-react'
import { formatINR } from '../../utils/currency'

function parseCsvIds(text) {
  return String(text || '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

export default function FinancialProfileBuilder({
  activePatientId,
  availableHistoryBills,
  currentAuditResult,
  currentCoverageResult,
  loading,
  onCreateOrLink,
  onLoadExisting,
}) {
  const [lookupPatientId, setLookupPatientId] = useState(activePatientId || '')
  const [patientIdInput, setPatientIdInput] = useState(activePatientId || '')
  const [profileLabel, setProfileLabel] = useState('')
  const [providerName, setProviderName] = useState('')
  const [policyType, setPolicyType] = useState('')
  const [networkStatus, setNetworkStatus] = useState('unknown')
  const [policyYearLabel, setPolicyYearLabel] = useState('')
  const [policyYearStart, setPolicyYearStart] = useState('')
  const [policyYearEnd, setPolicyYearEnd] = useState('')
  const [annualSumInsured, setAnnualSumInsured] = useState('')
  const [annualDeductible, setAnnualDeductible] = useState('')
  const [copayPercentage, setCopayPercentage] = useState('')
  const [roomRentLimit, setRoomRentLimit] = useState('')

  const [selectedAuditIds, setSelectedAuditIds] = useState([])
  const [manualAuditIds, setManualAuditIds] = useState('')
  const [manualEvaluationIds, setManualEvaluationIds] = useState('')
  const [manualSessionIds, setManualSessionIds] = useState('')
  const [authorizationConfirmed, setAuthorizationConfirmed] = useState(false)
  const [authorizationReference, setAuthorizationReference] = useState('')
  const [formError, setFormError] = useState('')

  const toggleAuditId = (auditId) => {
    setSelectedAuditIds((prev) =>
      prev.includes(auditId) ? prev.filter((id) => id !== auditId) : [...prev, auditId]
    )
  }

  const combinedAuditIds = Array.from(
    new Set([...selectedAuditIds, ...parseCsvIds(manualAuditIds)])
  )
  const combinedEvaluationIds = Array.from(new Set(parseCsvIds(manualEvaluationIds)))
  const combinedSessionIds = Array.from(new Set(parseCsvIds(manualSessionIds)))
  const hasAnyLinksRequested =
    combinedAuditIds.length > 0 ||
    combinedEvaluationIds.length > 0 ||
    combinedSessionIds.length > 0

  const handleLoadSubmit = (e) => {
    e.preventDefault()
    if (!lookupPatientId.trim()) return
    onLoadExisting(lookupPatientId.trim())
  }

  const handleSaveSubmit = (e) => {
    e.preventDefault()
    setFormError('')

    if (hasAnyLinksRequested && !authorizationConfirmed) {
      setFormError(
        'Explicit authorisation confirmation is required before linking any hospital bill, insurance evaluation, or Guardian session.'
      )
      return
    }

    const payload = {
      authorization_confirmed: authorizationConfirmed,
    }

    if (patientIdInput.trim()) payload.patient_id = patientIdInput.trim()
    if (profileLabel.trim()) payload.profile_label = profileLabel.trim()
    if (providerName.trim()) payload.provider_name = providerName.trim()
    if (policyType.trim()) payload.policy_type = policyType.trim()
    if (networkStatus) payload.network_status = networkStatus
    if (policyYearLabel.trim()) payload.policy_year_label = policyYearLabel.trim()
    if (policyYearStart.trim()) payload.policy_year_start = policyYearStart.trim()
    if (policyYearEnd.trim()) payload.policy_year_end = policyYearEnd.trim()
    if (annualSumInsured !== '') payload.annual_sum_insured = Number(annualSumInsured)
    if (annualDeductible !== '') payload.annual_deductible = Number(annualDeductible)
    if (copayPercentage !== '') payload.copay_percentage = Number(copayPercentage)
    if (roomRentLimit !== '') payload.room_rent_limit_per_day = Number(roomRentLimit)
    if (authorizationReference.trim()) {
      payload.authorization_reference = authorizationReference.trim()
    }
    if (hasAnyLinksRequested) {
      payload.audit_ids = combinedAuditIds
      payload.evaluation_ids = combinedEvaluationIds
      payload.session_ids = combinedSessionIds
    }

    onCreateOrLink(payload)
  }

  return (
    <article className="card" style={{ marginBottom: 16 }}>
      <div className="card-header">
        <div>
          <h2 className="card-title">Pseudonymous Twin Profile &amp; Authorised Record Linking</h2>
          <p className="card-subtitle">
            Leave policy limits blank if unknown — missing policy inputs are flagged explicitly and
            never invented. Do not enter PII or raw policy numbers.
          </p>
        </div>
        <span className="pill-tag">Pseudonymous Only · Zero PII</span>
      </div>

      <form
        onSubmit={handleLoadSubmit}
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 10,
          alignItems: 'center',
          padding: '10px 12px',
          background: '#f8fafc',
          borderRadius: 10,
          border: '1px solid #e2e8f0',
          marginBottom: 14,
        }}
      >
        <KeyRound size={16} color="#0b1f3a" />
        <span style={{ fontSize: 13, fontWeight: 600, color: '#0b1f3a' }}>
          Load Existing Twin:
        </span>
        <input
          type="text"
          value={lookupPatientId}
          onChange={(e) => setLookupPatientId(e.target.value)}
          placeholder="Pseudonymous patient_id (e.g. PTW-...)"
          style={{
            flex: '1 1 220px',
            padding: '6px 10px',
            borderRadius: 8,
            border: '1px solid #cbd5e1',
            fontSize: 13,
          }}
        />
        <button type="submit" className="btn btn-secondary" disabled={loading || !lookupPatientId.trim()}>
          Load Profile &amp; Scenarios
        </button>
      </form>

      <form onSubmit={handleSaveSubmit} style={{ display: 'grid', gap: 14 }}>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
            gap: 10,
          }}
        >
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Pseudonymous ID (blank = auto PTW-...)
            <input
              type="text"
              value={patientIdInput}
              onChange={(e) => setPatientIdInput(e.target.value)}
              placeholder="Optional pseudonym"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Non-PII Profile Label
            <input
              type="text"
              value={profileLabel}
              onChange={(e) => setProfileLabel(e.target.value)}
              placeholder="e.g. FY 2026-27 Coverage Twin"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Insurer Provider Name
            <input
              type="text"
              value={providerName}
              onChange={(e) => setProviderName(e.target.value)}
              placeholder="e.g. Star / HDFC / Synthetic"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Policy Type
            <input
              type="text"
              value={policyType}
              onChange={(e) => setPolicyType(e.target.value)}
              placeholder="e.g. Family Floater"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Network Status
            <select
              value={networkStatus}
              onChange={(e) => setNetworkStatus(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            >
              <option value="unknown">Unknown / Missing</option>
              <option value="in_network">In-Network</option>
              <option value="out_of_network">Out-of-Network</option>
            </select>
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Policy Year Label
            <input
              type="text"
              value={policyYearLabel}
              onChange={(e) => setPolicyYearLabel(e.target.value)}
              placeholder="e.g. FY 2026-27"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Policy Year Start (YYYY-MM-DD)
            <input
              type="date"
              value={policyYearStart}
              onChange={(e) => setPolicyYearStart(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Policy Year End (YYYY-MM-DD)
            <input
              type="date"
              value={policyYearEnd}
              onChange={(e) => setPolicyYearEnd(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Annual Sum Insured (INR)
            <input
              type="number"
              min="0"
              step="1"
              value={annualSumInsured}
              onChange={(e) => setAnnualSumInsured(e.target.value)}
              placeholder="Leave blank if unknown"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Annual Deductible (INR)
            <input
              type="number"
              min="0"
              step="1"
              value={annualDeductible}
              onChange={(e) => setAnnualDeductible(e.target.value)}
              placeholder="Leave blank if unknown"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Co-pay %
            <input
              type="number"
              min="0"
              max="100"
              step="0.5"
              value={copayPercentage}
              onChange={(e) => setCopayPercentage(e.target.value)}
              placeholder="Leave blank if unknown"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
          <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
            Room Rent Limit / Day (INR)
            <input
              type="number"
              min="0"
              step="1"
              value={roomRentLimit}
              onChange={(e) => setRoomRentLimit(e.target.value)}
              placeholder="Optional"
              style={{ padding: '7px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13 }}
            />
          </label>
        </div>

        <div
          style={{
            padding: 12,
            borderRadius: 10,
            border: '1px solid #cbd5e1',
            background: '#f8fafc',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <Link2 size={16} color="#0d9488" />
            <strong style={{ fontSize: 13, color: '#0b1f3a' }}>
              Select Records to Explicitly Authorise &amp; Link
            </strong>
          </div>

          {currentAuditResult?.audit_id || currentCoverageResult?.evaluation_id ? (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
              {currentAuditResult?.audit_id && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ fontSize: 12, padding: '4px 10px' }}
                  onClick={() => toggleAuditId(currentAuditResult.audit_id)}
                >
                  {selectedAuditIds.includes(currentAuditResult.audit_id) ? '✓ ' : '+ '}
                  Active Session Audit ({currentAuditResult.audit_id})
                </button>
              )}
              {currentCoverageResult?.evaluation_id && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ fontSize: 12, padding: '4px 10px' }}
                  onClick={() =>
                    setManualEvaluationIds((prev) =>
                      prev.includes(currentCoverageResult.evaluation_id)
                        ? prev
                        : prev
                          ? `${prev}, ${currentCoverageResult.evaluation_id}`
                          : currentCoverageResult.evaluation_id
                    )
                  }
                >
                  + Active Evaluation ({currentCoverageResult.evaluation_id})
                </button>
              )}
            </div>
          ) : null}

          {availableHistoryBills?.length > 0 ? (
            <div style={{ display: 'grid', gap: 6, maxHeight: 150, overflowY: 'auto', marginBottom: 10 }}>
              {availableHistoryBills.map((item) => (
                <label
                  key={item.audit_id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    fontSize: 12,
                    color: '#1e293b',
                    padding: '4px 6px',
                    borderRadius: 6,
                    background: '#ffffff',
                    border: '1px solid #e2e8f0',
                    cursor: 'pointer',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={selectedAuditIds.includes(item.audit_id)}
                    onChange={() => toggleAuditId(item.audit_id)}
                  />
                  <span style={{ fontWeight: 600 }}>{item.audit_id}</span>
                  <span>· {item.hospital_name || 'Hospital'}</span>
                  <span>· {item.bill_date || 'Undated'}</span>
                  <span style={{ marginLeft: 'auto', fontWeight: 600 }}>
                    {formatINR(item.total_bill_amount)}
                  </span>
                </label>
              ))}
            </div>
          ) : (
            <p style={{ fontSize: 12, color: '#64748b', marginBottom: 8 }}>
              No persisted audit bills returned from Audit History yet, or enter record IDs manually below.
            </p>
          )}

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
              gap: 10,
            }}
          >
            <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
              Additional Audit IDs (comma-separated)
              <input
                type="text"
                value={manualAuditIds}
                onChange={(e) => setManualAuditIds(e.target.value)}
                placeholder="e.g. AUD-001, AUD-002"
                style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 12 }}
              />
            </label>
            <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
              Insurance Evaluation IDs (max 1 per bill)
              <input
                type="text"
                value={manualEvaluationIds}
                onChange={(e) => setManualEvaluationIds(e.target.value)}
                placeholder="e.g. EVAL-001"
                style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 12 }}
              />
            </label>
            <label style={{ fontSize: 12, color: '#334155', display: 'grid', gap: 4 }}>
              Guardian Session IDs
              <input
                type="text"
                value={manualSessionIds}
                onChange={(e) => setManualSessionIds(e.target.value)}
                placeholder="e.g. GRD-001"
                style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 12 }}
              />
            </label>
          </div>
        </div>

        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
            padding: 12,
            borderRadius: 10,
            border: authorizationConfirmed ? '1px solid #0d9488' : '1px solid #f59e0b',
            background: authorizationConfirmed ? '#f0fdfa' : '#fffbeb',
          }}
        >
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600, color: '#0b1f3a', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={authorizationConfirmed}
              onChange={(e) => setAuthorizationConfirmed(e.target.checked)}
            />
            {authorizationConfirmed ? (
              <ShieldCheck size={16} color="#0d9488" />
            ) : (
              <ShieldAlert size={16} color="#d97706" />
            )}
            Explicitly authorise linking selected billing, insurance, and Guardian records to this pseudonym
          </label>

          <input
            type="text"
            value={authorizationReference}
            onChange={(e) => setAuthorizationReference(e.target.value)}
            placeholder="Optional consent reference ID"
            style={{
              minWidth: 200,
              padding: '6px 10px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              fontSize: 12,
            }}
          />
        </div>

        {formError && (
          <div style={{ color: '#b91c1c', fontSize: 13, fontWeight: 600 }}>{formError}</div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? 'Saving Digital Twin...' : 'Create / Update & Link Digital Twin'}
          </button>
        </div>
      </form>
    </article>
  )
}
