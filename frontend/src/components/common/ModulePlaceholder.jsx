import { RefreshCw, Server, Sparkles } from 'lucide-react'

const MODULE_META = {
  'bill-auditor': {
    title: 'Bill Auditor',
    subtitle: 'Line-by-line duplicate, pricing, and quantity anomaly analysis',
    plannedStack: 'PyMuPDF + Tesseract/EasyOCR + LLM Audit Engine',
    description:
      'This module will parse itemized medical statements into structured CPT/HCPCS line items and flag billing anomalies prior to payment.',
  },
  'insurance-check': {
    title: 'Insurance Check',
    subtitle: 'Policy coverage cross-verification & non-covered item screening',
    plannedStack: 'PostgreSQL Policy Rules + LLM Reasoning',
    description:
      'This module will compare billed line items against insurance plan benefits and EOB exclusions to highlight potentially non-covered charges.',
  },
  'audit-reports': {
    title: 'Audit Reports',
    subtitle: 'Downloadable pre-payment variance summaries & breakdowns',
    plannedStack: 'FastAPI Reporting + Recharts Analytics',
    description:
      'Structured audit summaries with total billed vs. verified amounts and category-level variance charts will appear here once backend auditing is active.',
  },
  'dispute-letters': {
    title: 'Dispute Letters',
    subtitle: 'Evidence-backed hospital billing dispute drafts',
    plannedStack: 'LLM Structured Drafting + Audit Findings',
    description:
      'Generate formal billing inquiry and dispute letters referencing exact flagged line items and billing discrepancies.',
  },
  'audit-history': {
    title: 'Audit History',
    subtitle: 'Persistent archive of audited hospital bills',
    plannedStack: 'PostgreSQL + SQLAlchemy',
    description:
      'Historical audit logs, uploaded bill references, and resolution statuses will be persisted in PostgreSQL in upcoming milestones.',
  },
  settings: {
    title: 'Settings & Backend Diagnostics',
    subtitle: 'API connectivity, environment status, and workspace preferences',
    plannedStack: 'FastAPI /api/health + Vite Proxy',
    description:
      'Monitor real-time communication between the React frontend and FastAPI backend.',
  },
}

export default function ModulePlaceholder({
  viewId,
  apiStatus,
  apiHealth,
  apiError,
  onRefreshHealth,
  onReturnDashboard,
}) {
  const info = MODULE_META[viewId] || MODULE_META.settings

  return (
    <section className="module-panel" aria-label={info.title}>
      <article className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">{info.title}</h2>
            <p className="card-subtitle">{info.subtitle}</p>
          </div>
          <span className="pill-tag">
            <Sparkles size={13} />
            {viewId === 'settings' ? 'Active Diagnostics' : 'Roadmap Ready'}
          </span>
        </div>

        <p style={{ fontSize: '0.92rem', color: '#475569', lineHeight: 1.65 }}>
          {info.description}
        </p>

        <div className="health-details-grid" style={{ marginTop: 18 }}>
          <div className="health-detail-box full">
            <div className="health-detail-label">Planned / Active Integration</div>
            <div className="health-detail-value">{info.plannedStack}</div>
          </div>
        </div>

        <button type="button" className="btn-secondary" onClick={onReturnDashboard}>
          Back to Dashboard Overview
        </button>
      </article>

      <article className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Server size={18} color="#0d9488" />
              <span>Live Backend Health</span>
            </h2>
            <p className="card-subtitle">
              Endpoint: <code>GET /api/health</code>
            </p>
          </div>
          <span className={`api-status-pill ${apiStatus}`} style={{ cursor: 'default' }}>
            <span className="status-dot" />
            <span>
              {apiStatus === 'connected'
                ? 'Connected'
                : apiStatus === 'checking'
                  ? 'Checking...'
                  : 'Disconnected'}
            </span>
          </span>
        </div>

        {apiStatus === 'connected' && apiHealth && (
          <div className="health-details-grid">
            <div className="health-detail-box">
              <div className="health-detail-label">Status</div>
              <div className="health-detail-value">{apiHealth.status}</div>
            </div>
            <div className="health-detail-box">
              <div className="health-detail-label">Version</div>
              <div className="health-detail-value">{apiHealth.version}</div>
            </div>
            <div className="health-detail-box">
              <div className="health-detail-label">Service</div>
              <div className="health-detail-value">{apiHealth.service}</div>
            </div>
            <div className="health-detail-box">
              <div className="health-detail-label">Environment</div>
              <div className="health-detail-value">{apiHealth.environment}</div>
            </div>
            {apiHealth.database_status && (
              <div className="health-detail-box">
                <div className="health-detail-label">Database</div>
                <div className="health-detail-value">
                  {apiHealth.database_status} ({apiHealth.database_dialect || 'unknown'})
                </div>
              </div>
            )}
            {apiHealth.storage_mode && (
              <div className="health-detail-box">
                <div className="health-detail-label">Storage Mode</div>
                <div className="health-detail-value">{apiHealth.storage_mode}</div>
              </div>
            )}
            <div className="health-detail-box full">
              <div className="health-detail-label">Timestamp (UTC)</div>
              <div className="health-detail-value tabular-nums">{apiHealth.timestamp}</div>
            </div>
          </div>
        )}

        {apiStatus === 'error' && (
          <div className="upload-error-note" style={{ marginBottom: 16 }}>
            {apiError || 'Unable to reach FastAPI backend'}. Ensure FastAPI is running on{' '}
            <code>http://localhost:8000</code>.
          </div>
        )}

        <button
          type="button"
          className="btn-primary"
          onClick={onRefreshHealth}
          disabled={apiStatus === 'checking'}
        >
          <RefreshCw size={15} />
          <span>{apiStatus === 'checking' ? 'Checking...' : 'Re-check Backend Health'}</span>
        </button>
      </article>
    </section>
  )
}
