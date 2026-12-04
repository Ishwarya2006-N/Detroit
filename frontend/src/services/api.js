const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api'

async function parseErrorResponse(response, fallbackMessage) {
  let errorDetail = `${fallbackMessage} (HTTP ${response.status})`
  try {
    const payload = await response.json()
    if (payload?.detail) {
      errorDetail = typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail)
    }
  } catch {
    // Keep fallback HTTP error message when response is not JSON
  }
  return errorDetail
}

/**
 * Fetch the backend health-check status from FastAPI.
 * @returns {Promise<{status: string, service: string, version: string, environment: string, timestamp: string}>}
 */
export async function fetchBackendHealth() {
  const response = await fetch(`${API_BASE_URL}/health`, {
    headers: { Accept: 'application/json' },
  })

  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`)
  }

  return response.json()
}

/**
 * Upload a hospital bill file (PDF, PNG, JPG, JPEG) to FastAPI for text/OCR extraction.
 * @param {File} file
 */
export async function uploadHospitalBill(file) {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(`${API_BASE_URL}/bills/upload`, {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Upload failed'))
  }

  return response.json()
}

/**
 * Fetch active configurable audit rules (reference prices, quantity limits, coverage rules).
 */
export async function fetchAuditRules() {
  const response = await fetch(`${API_BASE_URL}/audit/rules`, {
    headers: { Accept: 'application/json' },
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load audit rules'))
  }

  return response.json()
}

/**
 * Run duplicate, price, quantity, and coverage audit checks on reviewed bill data.
 * @param {{header: object, line_items: Array, rule_overrides?: object}} payload
 */
export async function runBillAudit(payload) {
  const response = await fetch(`${API_BASE_URL}/audit/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Audit execution failed'))
  }

  return response.json()
}

/**
 * Recalculate reviewer decision totals on the backend.
 * @param {Array<{finding_id: string, potential_disputed_amount: number, reviewer_status: string}>} findings
 */
export async function recalculateAuditReviewSummary(findings, auditId = null) {
  const response = await fetch(`${API_BASE_URL}/audit/review-summary`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ audit_id: auditId, findings }),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to update review summary'))
  }

  return response.json()
}

/**
 * Fetch illustrative insurance providers, policy types, and network options.
 */
export async function fetchInsuranceProviders() {
  const response = await fetch(`${API_BASE_URL}/insurance/providers`, {
    headers: { Accept: 'application/json' },
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load insurance providers'))
  }

  return response.json()
}

/**
 * Validate insurance policy details on FastAPI.
 * @param {object} policy
 */
export async function validateInsurancePolicy(policy) {
  const response = await fetch(`${API_BASE_URL}/insurance/policy`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(policy),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Policy validation failed'))
  }

  return response.json()
}

/**
 * Verify reviewed hospital bill against entered insurance policy details.
 * @param {{policy: object, header: object, line_items: Array}} payload
 */
export async function runInsuranceCheck(payload) {
  const response = await fetch(`${API_BASE_URL}/insurance/check`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Insurance coverage check failed'))
  }

  return response.json()
}

/**
 * Apply manual reviewer coverage overrides and recalculate INR totals.
 * @param {{policy: object, header: object, breakdown: Array, overrides: Array}} payload
 */
export async function submitInsuranceReviewOverrides(payload) {
  const response = await fetch(`${API_BASE_URL}/insurance/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to update coverage review'))
  }

  return response.json()
}

/**
 * Generate a structured dispute letter draft from reviewed audit and insurance data.
 * @param {object} payload
 */
export async function generateDisputeLetter(payload) {
  const response = await fetch(`${API_BASE_URL}/disputes/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Dispute letter generation failed'))
  }

  return response.json()
}

/**
 * Fetch an existing dispute letter draft or approved record.
 * @param {string} disputeId
 */
export async function fetchDisputeLetter(disputeId) {
  const response = await fetch(`${API_BASE_URL}/disputes/${encodeURIComponent(disputeId)}`, {
    headers: { Accept: 'application/json' },
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load dispute letter'))
  }

  return response.json()
}

/**
 * Edit a Draft dispute letter before approval.
 * @param {string} disputeId
 * @param {object} payload
 */
export async function updateDisputeLetter(disputeId, payload) {
  const response = await fetch(`${API_BASE_URL}/disputes/${encodeURIComponent(disputeId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to save dispute letter draft'))
  }

  return response.json()
}

/**
 * Approve a Draft dispute letter.
 * @param {string} disputeId
 * @param {object} [payload]
 */
export async function approveDisputeLetter(disputeId, payload = {}) {
  const response = await fetch(`${API_BASE_URL}/disputes/${encodeURIComponent(disputeId)}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to approve dispute letter'))
  }

  return response.json()
}

/**
 * Download formatted PDF for a dispute letter.
 * @param {string} disputeId
 */
export async function downloadDisputeLetterPdf(disputeId) {
  const response = await fetch(`${API_BASE_URL}/disputes/${encodeURIComponent(disputeId)}/download`)

  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to download dispute PDF'))
  }

  const blob = await response.blob()
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `MediAudit_Dispute_${disputeId}.pdf`
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

function buildQueryParams(params = {}) {
  const qs = new URLSearchParams()
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && String(val).trim() !== '' && val !== 'all') {
      qs.set(key, String(val).trim())
    }
  })
  const str = qs.toString()
  return str ? `?${str}` : ''
}

/**
 * Fetch in-memory audit history records with optional search/date/status filters.
 */
export async function fetchAuditHistory(filters = {}) {
  const query = buildQueryParams(filters)
  const response = await fetch(`${API_BASE_URL}/history${query}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load audit history'))
  }
  return response.json()
}

/**
 * Fetch aggregate audit history summary.
 */
export async function fetchHistorySummary(filters = {}) {
  const query = buildQueryParams(filters)
  const response = await fetch(`${API_BASE_URL}/history/summary${query}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load history summary'))
  }
  return response.json()
}

/**
 * Fetch detailed audit history record including findings.
 */
export async function fetchAuditHistoryDetail(auditId) {
  const response = await fetch(`${API_BASE_URL}/history/${encodeURIComponent(auditId)}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load audit details'))
  }
  return response.json()
}

/**
 * Fetch audit reports aggregate summary.
 */
export async function fetchReportsSummary(filters = {}) {
  const query = buildQueryParams(filters)
  const response = await fetch(`${API_BASE_URL}/reports/summary${query}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load audit reports summary'))
  }
  return response.json()
}

/**
 * Fetch audit records for reporting.
 */
export async function fetchReportsAudits(filters = {}) {
  const query = buildQueryParams(filters)
  const response = await fetch(`${API_BASE_URL}/reports/audits${query}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load report records'))
  }
  return response.json()
}

/**
 * Download Audit Report as PDF or CSV.
 * @param {'pdf'|'csv'} format
 * @param {object} filters
 */
export async function downloadAuditReportExport(format, filters = {}) {
  const query = buildQueryParams(filters)
  const endpoint = format === 'csv' ? 'csv' : 'pdf'
  const response = await fetch(`${API_BASE_URL}/reports/export/${endpoint}${query}`)
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, `Failed to export ${format.toUpperCase()} report`))
  }
  const blob = await response.blob()
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `MediAudit_AI_Audit_Report.${endpoint}`
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

/**
 * Upload a clinical document or submit manual text fallback to extract non-PII clinical evidence.
 * @param {{document_type: string, bill_id?: string | null, file?: File | null, manual_text?: string}} params
 */
export async function uploadClinicalEvidenceDocument({
  document_type,
  bill_id = null,
  file = null,
  manual_text = '',
}) {
  const formData = new FormData()
  formData.append('document_type', document_type)
  if (bill_id) formData.append('bill_id', bill_id)
  if (manual_text && manual_text.trim()) formData.append('manual_text', manual_text.trim())
  if (file) formData.append('file', file)

  const response = await fetch(`${API_BASE_URL}/evidence/upload`, {
    method: 'POST',
    body: formData,
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Clinical evidence upload failed'))
  }
  return response.json()
}

/**
 * Match uploaded clinical evidence against reviewed hospital bill items and build NetworkX graph.
 * @param {object} payload
 */
export async function analyzeClinicalEvidence(payload) {
  const response = await fetch(`${API_BASE_URL}/evidence/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Clinical evidence analysis failed'))
  }
  return response.json()
}

/**
 * Fetch persisted NetworkX Clinical Evidence Intelligence Graph for a bill_id.
 * @param {string} billId
 */
export async function fetchEvidenceGraph(billId) {
  const response = await fetch(`${API_BASE_URL}/evidence/graph/${encodeURIComponent(billId)}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load evidence graph'))
  }
  return response.json()
}

/**
 * Fetch persisted clinical evidence verification results and documents for a bill_id.
 * @param {string} billId
 */
export async function fetchEvidenceResults(billId) {
  const response = await fetch(`${API_BASE_URL}/evidence/results/${encodeURIComponent(billId)}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load evidence verification results'))
  }
  return response.json()
}

/**
 * Submit human reviewer decision (confirm, dismiss, or request additional evidence).
 * @param {string} billId
 * @param {Array<{result_id: string, reviewer_decision: string, reviewer_note?: string | null}>} updates
 */
export async function submitEvidenceReviewActions(billId, updates) {
  const response = await fetch(
    `${API_BASE_URL}/evidence/results/${encodeURIComponent(billId)}/review`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ updates }),
    }
  )
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to save reviewer decision'))
  }
  return response.json()
}

/**
 * Fetch read-only clinical document metadata and safely sanitized page text for preview.
 * @param {string} documentId
 * @param {number | null} [page]
 */
export async function fetchEvidenceDocumentPreview(documentId, page = null) {
  const query = page ? `?page=${encodeURIComponent(page)}` : ''
  const response = await fetch(
    `${API_BASE_URL}/evidence/documents/${encodeURIComponent(documentId)}${query}`,
    {
      headers: { Accept: 'application/json' },
    }
  )
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load document preview'))
  }
  return response.json()
}

/**
 * Start a 5-agent Pre-Bill Guardian StateGraph workflow session.
 * @param {object} payload
 */
export async function startGuardianSession(payload) {
  const response = await fetch(`${API_BASE_URL}/guardian/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to start Pre-Bill Guardian session'))
  }
  return response.json()
}

/**
 * Fetch persisted Pre-Bill Guardian session summary and separated INR financial impact.
 * @param {string} sessionId
 */
export async function fetchGuardianSession(sessionId) {
  const response = await fetch(`${API_BASE_URL}/guardian/${encodeURIComponent(sessionId)}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load Guardian session'))
  }
  return response.json()
}

/**
 * Fetch detailed results from all 5 specialist agents for a Guardian session.
 * @param {string} sessionId
 */
export async function fetchGuardianAgentResults(sessionId) {
  const response = await fetch(
    `${API_BASE_URL}/guardian/agent-results/${encodeURIComponent(sessionId)}`,
    {
      headers: { Accept: 'application/json' },
    }
  )
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load Guardian agent results'))
  }
  return response.json()
}

/**
 * Submit mandatory human reviewer decision for a Guardian session.
 * @param {object} payload
 */
export async function submitGuardianReview(payload) {
  const response = await fetch(`${API_BASE_URL}/guardian/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to save Guardian human review decision'))
  }
  return response.json()
}

/**
 * Create or link authorised records to a pseudonymous Patient Financial Digital Twin.
 * @param {object} payload
 */
export async function createDigitalTwinProfile(payload) {
  const response = await fetch(`${API_BASE_URL}/digital-twin/create`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to create or update Digital Twin profile'))
  }
  return response.json()
}

/**
 * Fetch actual verified baseline, insurance estimates, and linked records for a Digital Twin.
 * @param {string} patientId
 */
export async function fetchDigitalTwinProfile(patientId) {
  const response = await fetch(`${API_BASE_URL}/digital-twin/${encodeURIComponent(patientId)}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load Digital Twin profile'))
  }
  return response.json()
}

/**
 * Run a non-destructive hypothetical What-If financial simulation.
 * @param {object} payload
 */
export async function simulateDigitalTwinScenario(payload) {
  const response = await fetch(`${API_BASE_URL}/digital-twin/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to run financial scenario simulation'))
  }
  return response.json()
}

/**
 * Fetch persisted What-If scenarios and baseline comparison metrics for a Digital Twin.
 * @param {string} patientId
 */
export async function fetchDigitalTwinScenarios(patientId) {
  const response = await fetch(
    `${API_BASE_URL}/digital-twin/scenarios/${encodeURIComponent(patientId)}`,
    {
      headers: { Accept: 'application/json' },
    }
  )
  if (!response.ok) {
    throw new Error(await parseErrorResponse(response, 'Failed to load Digital Twin scenarios'))
  }
  return response.json()
}
