import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileText,
  GitBranch,
  HelpCircle,
  IndianRupee,
  Loader2,
  PlayCircle,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  fetchAuditHistory,
  fetchGuardianAgentResults,
  fetchGuardianSession,
  startGuardianSession,
  submitGuardianReview,
} from '../../services/api'
import { formatINR } from '../../utils/currency'

const AGENT_STATUS_BADGE = {
  completed: { label: 'Completed', className: 'origin-extracted' },
  warning: { label: 'Review Advisories', className: 'origin-corrected' },
  skipped: { label: 'Skipped (Optional)', className: 'origin-dismissed' },
  awaiting_human_review: { label: 'Awaiting Human Approval', className: 'origin-manual' },
  failed: { label: 'Failed', className: 'severity-high' },
}

const SESSION_STATUS_LABEL = {
  awaiting_human_review: { label: 'Awaiting Mandatory Human Review', className: 'origin-corrected' },
  approved_for_dispute_prep: { label: 'Approved for Dispute Preparation', className: 'origin-extracted' },
  hold_for_clarification: { label: 'Hold Payment Pending Clarification', className: 'origin-manual' },
  approved_for_settlement: { label: 'Cleared by Human Reviewer', className: 'origin-extracted' },
  more_evidence_requested: { label: 'More Evidence Requested', className: 'origin-corrected' },
}

const GUARDIAN_ACTIVE_SESSION_KEY = 'mediaudit_guardian_active_session_id'
const GUARDIAN_BY_BILL_KEY = 'mediaudit_guardian_sessions_by_bill'

function readStoredActiveSessionId() {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return ''
    return window.localStorage.getItem(GUARDIAN_ACTIVE_SESSION_KEY) || ''
  } catch {
    return ''
  }
}

function readStoredSessionsByBill() {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return {}
    const raw = window.localStorage.getItem(GUARDIAN_BY_BILL_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}
  } catch {
    return {}
  }
}

function writeStoredGuardianSession(billId, sessionId) {
  try {
    if (typeof window === 'undefined' || !window.localStorage || !sessionId) return readStoredSessionsByBill()
    window.localStorage.setItem(GUARDIAN_ACTIVE_SESSION_KEY, sessionId)
    const map = readStoredSessionsByBill()
    if (billId && String(billId).trim()) {
      map[String(billId).trim()] = sessionId
      window.localStorage.setItem(GUARDIAN_BY_BILL_KEY, JSON.stringify(map))
    }
    return map
  } catch {
    return readStoredSessionsByBill()
  }
}

function removeStoredGuardianSession(sessionId) {
  try {
    if (typeof window === 'undefined' || !window.localStorage || !sessionId) return readStoredSessionsByBill()
    if (window.localStorage.getItem(GUARDIAN_ACTIVE_SESSION_KEY) === sessionId) {
      window.localStorage.removeItem(GUARDIAN_ACTIVE_SESSION_KEY)
    }
    const map = readStoredSessionsByBill()
    const next = {}
    Object.entries(map).forEach(([billKey, sessVal]) => {
      if (sessVal !== sessionId) next[billKey] = sessVal
    })
    window.localStorage.setItem(GUARDIAN_BY_BILL_KEY, JSON.stringify(next))
    return next
  } catch {
    return {}
  }
}

export default function PreBillGuardianPage({
  reviewedBill,
  auditResult,
  onNavigate,
}) {
  const [sessionsByBill, setSessionsByBill] = useState(() => readStoredSessionsByBill())
  const [selectedBillId, setSelectedBillId] = useState(() => auditResult?.audit_id || '')
  const [savedAudits, setSavedAudits] = useState([])
  const [generateDisputeDraft, setGenerateDisputeDraft] = useState(true)
  const [lookupSessionId, setLookupSessionId] = useState(() => readStoredActiveSessionId())

  const [sessionData, setSessionData] = useState(null)
  const [agentResults, setAgentResults] = useState([])
  const [running, setRunning] = useState(false)
  const [loadingSession, setLoadingSession] = useState(false)
  const [reviewSaving, setReviewSaving] = useState(false)
  const [reviewerNote, setReviewerNote] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const [statusBanner, setStatusBanner] = useState('')

  const applyLoadedSession = (sess, agents, bannerText = '') => {
    setSessionData(sess)
    setAgentResults(agents || sess.agent_results || [])
    setLookupSessionId(sess.session_id)
    if (sess.bill_id) {
      setSelectedBillId(sess.bill_id)
    }
    const latestNote = sess.reviews?.[0]?.reviewer_note || ''
    setReviewerNote(latestNote)
    const updatedMap = writeStoredGuardianSession(sess.bill_id, sess.session_id)
    setSessionsByBill(updatedMap)
    if (bannerText) setStatusBanner(bannerText)
  }

  useEffect(() => {
    let cancelled = false

    const storedMap = readStoredSessionsByBill()
    const storedActive = readStoredActiveSessionId()

    fetchAuditHistory()
      .then((res) => {
        if (cancelled) return null
        const records = res.records || []
        setSavedAudits(records)

        const initialBill = auditResult?.audit_id || ''
        if (!initialBill && !storedActive && records.length > 0) {
          setSelectedBillId((prev) => prev || records[0].audit_id)
        }

        const targetSessionId = initialBill
          ? storedMap[initialBill] || ''
          : storedActive || (records[0]?.audit_id ? storedMap[records[0].audit_id] || '' : '')

        if (!targetSessionId) return null

        return Promise.all([
          fetchGuardianSession(targetSessionId),
          fetchGuardianAgentResults(targetSessionId),
        ]).then(([sess, agentsRes]) => {
          if (cancelled) return
          setSessionData(sess)
          setAgentResults(agentsRes.agent_results || sess.agent_results || [])
          setLookupSessionId(sess.session_id)
          if (!initialBill && sess.bill_id) {
            setSelectedBillId(sess.bill_id)
          }
          setReviewerNote(sess.reviews?.[0]?.reviewer_note || '')
          setSessionsByBill(writeStoredGuardianSession(sess.bill_id, sess.session_id))
          setStatusBanner(
            `Restored persisted Guardian session ${sess.session_id} (${sess.reviews?.length || 0} recorded human review(s)).`
          )
        }).catch(() => {
          if (cancelled) return
          setSessionsByBill(removeStoredGuardianSession(targetSessionId))
        })
      })
      .catch(() => {
        if (cancelled || !storedActive) return
        Promise.all([
          fetchGuardianSession(storedActive),
          fetchGuardianAgentResults(storedActive),
        ]).then(([sess, agentsRes]) => {
          if (cancelled) return
          setSessionData(sess)
          setAgentResults(agentsRes.agent_results || sess.agent_results || [])
          setLookupSessionId(sess.session_id)
          if (sess.bill_id) setSelectedBillId(sess.bill_id)
          setReviewerNote(sess.reviews?.[0]?.reviewer_note || '')
          setSessionsByBill(writeStoredGuardianSession(sess.bill_id, sess.session_id))
          setStatusBanner(`Restored persisted Guardian session ${sess.session_id}.`)
        }).catch(() => {
          if (!cancelled) setSessionsByBill(removeStoredGuardianSession(storedActive))
        })
      })

    return () => {
      cancelled = true
    }
  }, [auditResult?.audit_id])

  const canStartWithActiveBill = Boolean(
    reviewedBill?.line_items?.length > 0 &&
      (!auditResult?.audit_id || auditResult.audit_id === selectedBillId)
  )

  const existingBillSessionId = selectedBillId.trim()
    ? sessionsByBill[selectedBillId.trim()] || null
    : null
  const isExistingSessionLoaded = Boolean(
    existingBillSessionId && sessionData?.session_id === existingBillSessionId
  )

  const resumeSessionById = async (targetSessionId, noticePrefix = 'Resumed') => {
    const trimmed = (targetSessionId || '').trim()
    if (!trimmed) return
    setErrorMsg('')
    setStatusBanner('')
    setLoadingSession(true)
    try {
      const [sess, agentsRes] = await Promise.all([
        fetchGuardianSession(trimmed),
        fetchGuardianAgentResults(trimmed),
      ])
      applyLoadedSession(
        sess,
        agentsRes.agent_results,
        `${noticePrefix} Guardian session ${sess.session_id} (${sess.reviews?.length || 0} recorded human review(s)).`
      )
    } catch (err) {
      setSessionsByBill(removeStoredGuardianSession(trimmed))
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load Guardian session.')
    } finally {
      setLoadingSession(false)
    }
  }

  const handleBillSelectChange = async (newBillId) => {
    setSelectedBillId(newBillId)
    setErrorMsg('')
    setStatusBanner('')
    const trimmed = newBillId.trim()
    const mappedSessionId = trimmed ? (sessionsByBill[trimmed] || readStoredSessionsByBill()[trimmed]) : ''

    if (mappedSessionId) {
      await resumeSessionById(mappedSessionId, 'Restored')
      return
    }

    setSessionData(null)
    setAgentResults([])
    setReviewerNote('')
    setLookupSessionId('')
  }

  const handleStartGuardian = async () => {
    setErrorMsg('')
    setStatusBanner('')
    if (!selectedBillId.trim() && !reviewedBill?.line_items?.length) {
      setErrorMsg('Select a saved Audit ID or upload and review a hospital bill first.')
      return
    }

    setRunning(true)
    try {
      const payload = {
        bill_id: selectedBillId.trim() || null,
        audit_id: selectedBillId.trim() || auditResult?.audit_id || null,
        header: canStartWithActiveBill ? reviewedBill.header : null,
        line_items: canStartWithActiveBill ? reviewedBill.line_items : null,
        generate_dispute_draft: generateDisputeDraft,
      }
      const started = await startGuardianSession(payload)
      const agentsRes = await fetchGuardianAgentResults(started.session_id)
      applyLoadedSession(
        started,
        agentsRes.agent_results,
        `Pre-Bill Guardian session ${started.session_id} completed 5-agent analysis and is paused for mandatory human review.`
      )
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start Pre-Bill Guardian.')
    } finally {
      setRunning(false)
    }
  }

  const handleLoadSession = async (e) => {
    e.preventDefault()
    await resumeSessionById(lookupSessionId, 'Loaded')
  }

  const handleHumanDecision = async (decision) => {
    if (!sessionData?.session_id || reviewSaving) return
    setErrorMsg('')
    setReviewSaving(true)
    try {
      const updated = await submitGuardianReview({
        session_id: sessionData.session_id,
        decision,
        reviewer_role: 'Billing Reviewer',
        reviewer_note: reviewerNote.trim() || null,
        approved_action_ids: (sessionData.action_checklist || []).map((a) => a.action_id),
      })
      applyLoadedSession(
        updated,
        updated.agent_results,
        `Human review decision '${decision.replace(/_/g, ' ')}' saved to database.`
      )
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save human review decision.')
    } finally {
      setReviewSaving(false)
    }
  }

  const fin = sessionData?.financial_impact
  const sessBadge = sessionData
    ? SESSION_STATUS_LABEL[sessionData.session_status] || SESSION_STATUS_LABEL.awaiting_human_review
    : null

  return (
    <div className="evidence-dashboard-stack">
      {/* Header & Launcher Card */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Bot size={20} color="#0d9488" />
              <span>Agentic AI Pre-Bill Guardian</span>
            </h2>
            <p className="card-subtitle">
              Deterministic 5-agent StateGraph orchestrator coordinating Clinical Evidence, Billing Validation, Insurance Analysis, Financial Impact separation, and Draft Documentation under mandatory human sign-off.
            </p>
          </div>
          <span className="pill-tag">Innovation 2 · 5-Agent StateGraph</span>
        </div>

        <div className="evidence-safeguard-banner" role="note">
          <ShieldCheck size={18} color="#0284c7" style={{ flexShrink: 0 }} />
          <span>
            <strong>Mandatory Human Approval Gate:</strong> Agents synthesize findings and draft clarification packets only. No dispute letter is auto-approved, no insurance claim or payment is automatically rejected, and zero external communication is sent to hospitals.
          </span>
        </div>

        <div className="guardian-controls-grid">
          <div className="form-field">
            <label htmlFor="guardian-bill-select">Target Audited Bill / Session Bill</label>
            <select
              id="guardian-bill-select"
              value={selectedBillId}
              onChange={(e) => handleBillSelectChange(e.target.value)}
            >
              <option value="">-- Select Audit ID or use active uploaded bill --</option>
              {auditResult?.audit_id &&
                !savedAudits.some((a) => a.audit_id === auditResult.audit_id) && (
                  <option value={auditResult.audit_id}>
                    {auditResult.audit_id} (Current Session Audit)
                  </option>
                )}
              {savedAudits.map((rec) => (
                <option key={rec.audit_id} value={rec.audit_id}>
                  {rec.audit_id} — {rec.hospital_name || 'Hospital'} ({rec.bill_number || 'No Bill #'}) ·{' '}
                  {formatINR(rec.total_bill_amount)}
                </option>
              ))}
            </select>
          </div>

          <div className="form-field" style={{ justifyContent: 'flex-end' }}>
            <label className="guardian-checkbox-label">
              <input
                type="checkbox"
                checked={generateDisputeDraft}
                onChange={(e) => setGenerateDisputeDraft(e.target.checked)}
              />
              <span>Generate Editable Draft Dispute Packet (never auto-approved)</span>
            </label>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 6 }}>
              {existingBillSessionId && (
                <button
                  type="button"
                  className={isExistingSessionLoaded ? 'btn-secondary' : 'btn-primary'}
                  onClick={() => resumeSessionById(existingBillSessionId, 'Resumed')}
                  disabled={loadingSession || running}
                >
                  <Clock size={16} />
                  <span>
                    {isExistingSessionLoaded
                      ? `Refresh Existing Session (${existingBillSessionId})`
                      : `Resume Existing Session (${existingBillSessionId})`}
                  </span>
                </button>
              )}
              <button
                type="button"
                className={existingBillSessionId && !isExistingSessionLoaded ? 'btn-secondary' : 'btn-primary'}
                onClick={handleStartGuardian}
                disabled={running || (!selectedBillId.trim() && !reviewedBill?.line_items?.length)}
              >
                {running ? <Loader2 size={16} className="spin" /> : <PlayCircle size={16} />}
                <span>
                  {running
                    ? 'Running 5 Agents...'
                    : existingBillSessionId
                      ? 'Start New Session'
                      : 'Start 5-Agent Guardian Check'}
                </span>
              </button>
              {!reviewedBill?.line_items?.length && savedAudits.length === 0 && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => onNavigate?.('upload-bill')}
                >
                  Upload Hospital Bill First
                </button>
              )}
            </div>
          </div>

          <form onSubmit={handleLoadSession} className="form-field">
            <label htmlFor="guardian-load-session">Load Existing Session ID</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <input
                id="guardian-load-session"
                type="text"
                placeholder="e.g. GRD-1A2B3C4D"
                value={lookupSessionId}
                onChange={(e) => setLookupSessionId(e.target.value)}
              />
              <button type="submit" className="btn-secondary" disabled={loadingSession}>
                {loadingSession ? 'Loading...' : 'Load'}
              </button>
            </div>
          </form>
        </div>

        {errorMsg && (
          <div className="upload-error-note" style={{ marginTop: 12 }}>
            {errorMsg}
          </div>
        )}
        {statusBanner && (
          <div className="evidence-success-banner" style={{ marginTop: 12 }}>
            <CheckCircle2 size={16} color="#0d9488" />
            <span>{statusBanner}</span>
          </div>
        )}
      </section>

      {sessionData && (
        <>
          {/* Separated Financial Impact Breakdown (Strict 3-Bucket Separation) */}
          <section className="card" aria-label="Financial Impact Agent Breakdown">
            <div className="card-header">
              <div>
                <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <IndianRupee size={18} color="#0d9488" />
                  <span>Financial Impact Separation (No Double-Counting)</span>
                </h3>
                <p className="card-subtitle">{fin?.methodology_note}</p>
              </div>
              {sessBadge && <span className={`origin-pill ${sessBadge.className}`}>{sessBadge.label}</span>}
            </div>

            <div className="kpi-grid">
              <article className="kpi-card tone-teal">
                <div className="kpi-top">
                  <span className="kpi-label">Confirmed Financial Amounts</span>
                  <CheckCircle2 size={18} color="#0d9488" />
                </div>
                <div className="kpi-value tabular-nums">
                  {formatINR(fin?.confirmed_financial_amounts ?? 0)}
                </div>
                <div className="kpi-helper">
                  {fin?.confirmed_items?.length ?? 0} reviewer-confirmed item(s)
                </div>
              </article>

              <article className="kpi-card tone-amber">
                <div className="kpi-top">
                  <span className="kpi-label">Potential Financial Impact</span>
                  <AlertTriangle size={18} color="#d97706" />
                </div>
                <div className="kpi-value tabular-nums">
                  {formatINR(fin?.potential_financial_impact ?? 0)}
                </div>
                <div className="kpi-helper">
                  {fin?.potential_items?.length ?? 0} active discrepancy/conflict item(s)
                </div>
              </article>

              <article className="kpi-card tone-blue">
                <div className="kpi-top">
                  <span className="kpi-label">Unverified Amounts</span>
                  <HelpCircle size={18} color="#0284c7" />
                </div>
                <div className="kpi-value tabular-nums">
                  {formatINR(fin?.unverified_amounts ?? 0)}
                </div>
                <div className="kpi-helper">
                  {fin?.unverified_items?.length ?? 0} missing-evidence or illustrative-rule item(s)
                </div>
              </article>

              <article className="kpi-card tone-navy">
                <div className="kpi-top">
                  <span className="kpi-label">Total Billed / Baseline</span>
                  <Sparkles size={18} color="#0b1f3a" />
                </div>
                <div className="kpi-value tabular-nums">
                  {formatINR(fin?.total_billed_amount ?? 0)}
                </div>
                <div className="kpi-helper">
                  Verified baseline: {formatINR(fin?.verified_baseline_amount ?? 0)}
                </div>
              </article>
            </div>
          </section>

          {/* 5-Agent StateGraph Pipeline Results */}
          <section className="card" aria-label="Five Specialist Agent Results">
            <div className="card-header">
              <div>
                <h3 className="card-title">
                  Deterministic 5-Agent StateGraph Execution ({agentResults.length} Agents)
                </h3>
                <p className="card-subtitle">
                  Session: <code>{sessionData.session_id}</code> · Target Bill: <code>{sessionData.bill_id}</code>
                  {sessionData.linked_audit_id && (
                    <>
                      {' '}
                      · Audit: <code>{sessionData.linked_audit_id}</code>
                    </>
                  )}
                  {sessionData.linked_dispute_id && (
                    <>
                      {' '}
                      · Draft Dispute: <code>{sessionData.linked_dispute_id}</code>
                    </>
                  )}
                </p>
              </div>
              <span className="pill-tag">Engine: {sessionData.orchestrator_engine}</span>
            </div>

            <div className="guardian-agents-grid">
              {agentResults.map((agent) => {
                const badge = AGENT_STATUS_BADGE[agent.status] || AGENT_STATUS_BADGE.completed
                return (
                  <article key={agent.agent_key} className="guardian-agent-card">
                    <div className="guardian-agent-top">
                      <div>
                        <span className="guardian-step-num">Agent #{agent.execution_order}</span>
                        <h4 className="guardian-agent-title">{agent.agent_name}</h4>
                      </div>
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
                        <span className={`origin-pill ${badge.className}`}>{badge.label}</span>
                        <span className="muted-note tabular-nums">{agent.duration_ms} ms</span>
                      </div>
                    </div>

                    <p className="guardian-agent-summary">{agent.summary}</p>

                    {agent.highlights?.length > 0 && (
                      <ul className="guardian-highlights-list">
                        {agent.highlights.map((h, i) => (
                          <li key={i}>{h}</li>
                        ))}
                      </ul>
                    )}

                    {agent.warnings?.length > 0 && (
                      <div className="evidence-doc-warnings" style={{ marginTop: 8 }}>
                        {agent.warnings.map((w, i) => (
                          <div key={i}>{w}</div>
                        ))}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>

            <div className="guardian-quick-links">
              <button type="button" className="btn-secondary btn-sm" onClick={() => onNavigate?.('evidence-graph')}>
                <GitBranch size={14} />
                <span>Open Clinical Evidence Graph</span>
              </button>
              <button type="button" className="btn-secondary btn-sm" onClick={() => onNavigate?.('bill-auditor')}>
                <ShieldAlert size={14} />
                <span>Open Bill Auditor</span>
              </button>
              <button type="button" className="btn-secondary btn-sm" onClick={() => onNavigate?.('dispute-letters')}>
                <FileText size={14} />
                <span>Open Dispute Letters</span>
              </button>
            </div>
          </section>

          {/* Action Checklist & Mandatory Human Review Gate */}
          <div className="evidence-two-col-grid">
            <section className="card" aria-label="Pre-Payment Action Checklist">
              <div className="card-header">
                <div>
                  <h3 className="card-title">
                    Pre-Payment Action Checklist ({sessionData.action_checklist?.length ?? 0})
                  </h3>
                  <p className="card-subtitle">
                    Consolidated items requiring human verification before settlement or dispute submission.
                  </p>
                </div>
              </div>

              {!sessionData.action_checklist?.length ? (
                <div className="empty-state-box">
                  No open anomalies or missing clinical records flagged.
                </div>
              ) : (
                <div className="guardian-checklist-stack">
                  {sessionData.action_checklist.map((item) => (
                    <div key={item.action_id} className="guardian-action-item">
                      <div className="guardian-action-head">
                        <span
                          className={`origin-pill ${
                            item.priority === 'high' ? 'severity-high' : 'origin-corrected'
                          }`}
                        >
                          {item.priority.toUpperCase()}
                        </span>
                        <strong>{item.title}</strong>
                        {item.amount_inr !== null && item.amount_inr !== undefined && (
                          <span className="tabular-nums guardian-action-amt">
                            {formatINR(item.amount_inr)}
                          </span>
                        )}
                      </div>
                      <div className="guardian-action-meta">Source: {item.source_agent}</div>
                      <p className="guardian-action-desc">{item.description}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="card" aria-label="Mandatory Human Review Controls">
              <div className="card-header">
                <div>
                  <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <ClipboardCheck size={18} color="#0d9488" />
                    <span>Mandatory Human Review &amp; Sign-Off</span>
                  </h3>
                  <p className="card-subtitle">
                    Explicit human approval is required. Submitting a review never transmits external messages or rejects claims automatically.
                  </p>
                </div>
              </div>

              <div className="form-field">
                <label htmlFor="guardian-reviewer-note">Reviewer Note (Non-PII Summary Only)</label>
                <textarea
                  id="guardian-reviewer-note"
                  rows={3}
                  placeholder="Record verification rationale or requested clarifications without patient personal info..."
                  value={reviewerNote}
                  onChange={(e) => setReviewerNote(e.target.value)}
                />
              </div>

              <div className="guardian-review-btn-grid">
                <button
                  type="button"
                  className="btn-primary"
                  disabled={reviewSaving}
                  onClick={() => handleHumanDecision('approved_for_dispute_prep')}
                >
                  <CheckCircle2 size={15} />
                  <span>Approve for Dispute Prep</span>
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={reviewSaving}
                  onClick={() => handleHumanDecision('hold_for_clarification')}
                >
                  <Clock size={15} />
                  <span>Hold for Clarification</span>
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={reviewSaving}
                  onClick={() => handleHumanDecision('request_more_evidence')}
                >
                  <HelpCircle size={15} />
                  <span>Request More Evidence</span>
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={reviewSaving}
                  onClick={() => handleHumanDecision('approved_for_settlement')}
                >
                  <ShieldCheck size={15} />
                  <span>Approve for Settlement</span>
                </button>
              </div>

              {sessionData.reviews?.length > 0 && (
                <div className="guardian-review-history">
                  <div className="inspector-links-title">Recorded Human Reviews</div>
                  {sessionData.reviews.map((rev) => (
                    <div key={rev.review_id} className="guardian-review-row">
                      <div>
                        <strong>{rev.decision.replace(/_/g, ' ')}</strong> · {rev.reviewer_role}
                      </div>
                      {rev.reviewer_note && <div className="muted-note">{rev.reviewer_note}</div>}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  )
}
