import { useCallback, useEffect, useState } from 'react'
import { Info, Layers, RefreshCw } from 'lucide-react'
import {
  createDigitalTwinProfile,
  fetchAuditHistory,
  fetchDigitalTwinProfile,
  fetchDigitalTwinScenarios,
  simulateDigitalTwinScenario,
} from '../../services/api'
import FinancialProfileBuilder from './FinancialProfileBuilder'
import HistoricalUtilisationSummary from './HistoricalUtilisationSummary'
import ScenarioComparisonCharts from './ScenarioComparisonCharts'
import WhatIfSimulatorPanel from './WhatIfSimulatorPanel'

const ACTIVE_TWIN_STORAGE_KEY = 'mediAudit.digitalTwin.activePatientId'

function readStoredPatientId() {
  try {
    return window.localStorage.getItem(ACTIVE_TWIN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

function saveStoredPatientId(patientId) {
  try {
    if (patientId) {
      window.localStorage.setItem(ACTIVE_TWIN_STORAGE_KEY, patientId)
    } else {
      window.localStorage.removeItem(ACTIVE_TWIN_STORAGE_KEY)
    }
  } catch {
    // Ignore localStorage quota/privacy errors
  }
}

export default function DigitalTwinPage({ auditResult, coverageResult }) {
  const [activePatientId, setActivePatientId] = useState(() => readStoredPatientId())
  const [profile, setProfile] = useState(null)
  const [scenarios, setScenarios] = useState([])
  const [historyBills, setHistoryBills] = useState([])
  const [loadingProfile, setLoadingProfile] = useState(false)
  const [loadingSim, setLoadingSim] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')

  const loadTwinAndScenarios = useCallback(async (patientId) => {
    if (!patientId) return
    setLoadingProfile(true)
    setErrorMessage('')
    try {
      const [twinRes, scenariosRes] = await Promise.all([
        fetchDigitalTwinProfile(patientId),
        fetchDigitalTwinScenarios(patientId),
      ])
      setProfile(twinRes)
      setScenarios(scenariosRes?.hypothetical_projections || [])
      setActivePatientId(twinRes.patient_id)
      saveStoredPatientId(twinRes.patient_id)
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Unable to load Digital Twin profile')
    } finally {
      setLoadingProfile(false)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    fetchAuditHistory()
      .then((res) => {
        if (cancelled) return
        setHistoryBills(Array.isArray(res?.items) ? res.items : Array.isArray(res) ? res : [])
      })
      .catch(() => {
        if (!cancelled) setHistoryBills([])
      })

    const storedId = readStoredPatientId()
    if (storedId) {
      Promise.all([fetchDigitalTwinProfile(storedId), fetchDigitalTwinScenarios(storedId)])
        .then(([twinRes, scenariosRes]) => {
          if (cancelled) return
          setProfile(twinRes)
          setScenarios(scenariosRes?.hypothetical_projections || [])
          setActivePatientId(twinRes.patient_id)
        })
        .catch(() => {
          if (!cancelled) {
            setProfile(null)
            setScenarios([])
          }
        })
    }

    return () => {
      cancelled = true
    }
  }, [])

  const handleCreateOrLink = async (payload) => {
    setLoadingProfile(true)
    setErrorMessage('')
    try {
      const created = await createDigitalTwinProfile(payload)
      setProfile(created)
      setActivePatientId(created.patient_id)
      saveStoredPatientId(created.patient_id)
      const scenariosRes = await fetchDigitalTwinScenarios(created.patient_id)
      setScenarios(scenariosRes?.hypothetical_projections || [])
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Failed to create or update Digital Twin')
    } finally {
      setLoadingProfile(false)
    }
  }

  const handleSimulate = async (payload) => {
    setLoadingSim(true)
    setErrorMessage('')
    try {
      await simulateDigitalTwinScenario(payload)
      const scenariosRes = await fetchDigitalTwinScenarios(payload.patient_id)
      setScenarios(scenariosRes?.hypothetical_projections || [])
      if (scenariosRes?.actual_verified_financials && scenariosRes?.insurance_estimates) {
        setProfile((prev) =>
          prev
            ? {
                ...prev,
                actual_verified_financials: scenariosRes.actual_verified_financials,
                insurance_estimates: scenariosRes.insurance_estimates,
              }
            : prev
        )
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Failed to run scenario simulation')
    } finally {
      setLoadingSim(false)
    }
  }

  return (
    <div className="dashboard-content">
      <div
        className="card"
        style={{
          marginBottom: 16,
          background: 'linear-gradient(135deg, #0b1f3a 0%, #0f3d5e 100%)',
          color: '#ffffff',
        }}
      >
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <Layers size={22} color="#5eead4" />
              <h1 style={{ margin: 0, fontSize: 20, fontWeight: 700 }}>
                Patient Financial Digital Twin
              </h1>
            </div>
            <p style={{ margin: '6px 0 0', fontSize: 13, color: '#cbd5e1' }}>
              Pseudonymous longitudinal financial modeling with strict separation of Actual Verified
              Records, Insurance Coverage Estimates (not guaranteed payouts), and Hypothetical What-If
              Projections. Non-clinical tool only.
            </p>
          </div>
          {profile?.patient_id && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span
                style={{
                  padding: '6px 12px',
                  borderRadius: 999,
                  background: 'rgba(255,255,255,0.14)',
                  fontSize: 12,
                  fontWeight: 600,
                }}
              >
                Active Pseudonym: {profile.patient_id}
              </span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => loadTwinAndScenarios(profile.patient_id)}
                disabled={loadingProfile}
              >
                <RefreshCw size={14} />
                Refresh
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="info-banner" style={{ marginBottom: 16 }}>
        <Info size={16} />
        <span>
          <strong>Guardrails:</strong> Linking existing records requires explicit authorisation.
          Duplicate links and duplicate evaluations for the same underlying bill are automatically
          deduplicated. Missing policy fields are never invented with defaults.
        </span>
      </div>

      {errorMessage && (
        <div
          style={{
            padding: '10px 14px',
            borderRadius: 10,
            background: '#fef2f2',
            border: '1px solid #fecaca',
            color: '#991b1b',
            fontSize: 13,
            fontWeight: 600,
            marginBottom: 16,
          }}
        >
          {errorMessage}
        </div>
      )}

      <FinancialProfileBuilder
        activePatientId={activePatientId}
        availableHistoryBills={historyBills}
        currentAuditResult={auditResult}
        currentCoverageResult={coverageResult}
        loading={loadingProfile}
        onCreateOrLink={handleCreateOrLink}
        onLoadExisting={loadTwinAndScenarios}
      />

      {profile && (
        <>
          <HistoricalUtilisationSummary profile={profile} />
          <WhatIfSimulatorPanel
            patientId={profile.patient_id}
            scenarios={scenarios}
            loading={loadingSim}
            onSimulate={handleSimulate}
          />
          <ScenarioComparisonCharts profile={profile} scenarios={scenarios} />
        </>
      )}
    </div>
  )
}
