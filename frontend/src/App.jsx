import { useEffect, useState } from 'react'
import { Info, UploadCloud } from 'lucide-react'
import { fetchBackendHealth } from './services/api'
import Sidebar from './components/layout/Sidebar'
import TopNav from './components/layout/TopNav'
import KpiOverview from './components/dashboard/KpiOverview'
import UploadBillCard from './components/dashboard/UploadBillCard'
import BillExtractionReview from './components/dashboard/BillExtractionReview'
import BillAuditResults from './components/dashboard/BillAuditResults'
import InsuranceCheckPage from './components/insurance/InsuranceCheckPage'
import DisputeLettersPage from './components/disputes/DisputeLettersPage'
import AuditReportsPage from './components/reports/AuditReportsPage'
import AuditHistoryPage from './components/history/AuditHistoryPage'
import EvidenceGraphPage from './components/evidence/EvidenceGraphPage'
import PreBillGuardianPage from './components/guardian/PreBillGuardianPage'
import DigitalTwinPage from './components/digitalTwin/DigitalTwinPage'
import AuditSummaryCharts from './components/dashboard/AuditSummaryCharts'
import RecentAuditActivity from './components/dashboard/RecentAuditActivity'
import ModulePlaceholder from './components/common/ModulePlaceholder'
import './App.css'

function App() {
  const [activeView, setActiveView] = useState('dashboard')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [extractionResult, setExtractionResult] = useState(null)
  const [reviewedBill, setReviewedBill] = useState(null)
  const [auditResult, setAuditResult] = useState(null)
  const [coverageResult, setCoverageResult] = useState(null)
  const [disputeLetter, setDisputeLetter] = useState(null)
  const [auditRunNonce, setAuditRunNonce] = useState(0)

  const [apiHealth, setApiHealth] = useState(null)
  const [apiStatus, setApiStatus] = useState('checking')
  const [apiError, setApiError] = useState('')

  useEffect(() => {
    let cancelled = false

    fetchBackendHealth()
      .then((data) => {
        if (cancelled) return
        setApiHealth(data)
        setApiError('')
        setApiStatus('connected')
      })
      .catch((err) => {
        if (cancelled) return
        setApiHealth(null)
        setApiError(err instanceof Error ? err.message : 'Unable to reach backend API')
        setApiStatus('error')
      })

    return () => {
      cancelled = true
    }
  }, [])

  const handleRefreshHealth = async () => {
    setApiStatus('checking')
    setApiError('')
    try {
      const data = await fetchBackendHealth()
      setApiHealth(data)
      setApiStatus('connected')
    } catch (err) {
      setApiHealth(null)
      setApiStatus('error')
      setApiError(err instanceof Error ? err.message : 'Unable to reach backend API')
    }
  }

  const handleExtractionComplete = (result) => {
    setExtractionResult(result)
    setReviewedBill(null)
    setAuditResult(null)
    setCoverageResult(null)
    setDisputeLetter(null)
  }

  const handleAuditComplete = (result) => {
    setAuditResult(result)
    setAuditRunNonce((n) => n + 1)
  }

  const handleAuditFindingsUpdated = (updatedFindings, updatedSummary) => {
    setAuditResult((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        findings: updatedFindings,
        summary: {
          ...prev.summary,
          confirmed_count: updatedSummary.confirmed_count,
          dismissed_count: updatedSummary.dismissed_count,
          needs_review_count: updatedSummary.needs_review_count,
          confirmed_disputed_amount: updatedSummary.confirmed_disputed_amount,
        },
      }
    })
  }

  const resetCurrentBillFlow = () => {
    setExtractionResult(null)
    setReviewedBill(null)
    setAuditResult(null)
    setCoverageResult(null)
    setDisputeLetter(null)
  }

  const pageTitleMap = {
    dashboard: 'Pre-Payment Audit Dashboard',
    'upload-bill': 'Upload Hospital Bill & Extract Fields',
    'bill-auditor': 'Hospital Bill Auditing Engine',
    'evidence-graph': 'Clinical Evidence Intelligence Graph',
    'pre-bill-guardian': 'Agentic AI Pre-Bill Guardian',
    'insurance-check': 'Insurance Coverage Verification',
    'audit-reports': 'Audit Reports & Exports',
    'dispute-letters': 'Hospital Bill Dispute Letters',
    'audit-history': 'Audit History',
    settings: 'Settings & Backend Diagnostics',
  }

  return (
    <div className="dashboard-layout">
      <Sidebar
        activeView={activeView}
        onSelectView={setActiveView}
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      />

      <div className="main-workspace">
        <TopNav
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onToggleSidebar={() => setSidebarOpen((open) => !open)}
          apiStatus={apiStatus}
          apiHealth={apiHealth}
          onRefreshHealth={handleRefreshHealth}
          onNavigate={setActiveView}
        />

        <main className="page-container">
          <div className="page-header-row">
            <div>
              <span className="page-eyebrow">Healthcare Billing Intelligence</span>
              <h1 className="page-title">{pageTitleMap[activeView] || 'MediAudit AI Workspace'}</h1>
              <p className="page-subtitle">
                Upload itemized hospital bills, audit discrepancies, verify insurance coverage, generate dispute letters, and export INR (₹) reports before you pay.
              </p>
            </div>

            <div className="page-header-actions">
              {activeView !== 'upload-bill' && (
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setActiveView('upload-bill')}
                >
                  <UploadCloud size={17} />
                  <span>Upload Hospital Bill</span>
                </button>
              )}
              {activeView !== 'settings' && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setActiveView('settings')}
                >
                  API Diagnostics
                </button>
              )}
            </div>
          </div>

          {activeView === 'dashboard' && (
            <>
              <div className="preview-notice-banner" role="note">
                <div className="preview-notice-left">
                  <Info size={17} color="#0284c7" style={{ flexShrink: 0 }} />
                  <span>
                    Top overview KPIs, trend charts, and recent history show <strong>illustrative UI preview data</strong>. Upload, Auditing, Insurance Check, Dispute Letters, Reports, and History execute live against FastAPI in INR (₹).
                  </span>
                </div>
                <span className="preview-notice-tag">INR Live Workspace</span>
              </div>

              <KpiOverview />
              <UploadBillCard
                onExtractionComplete={handleExtractionComplete}
                onOpenAuditorInfo={() => setActiveView('bill-auditor')}
              />
              {extractionResult && (
                <BillExtractionReview
                  key={`${extractionResult.file_name}-${extractionResult.file_size_bytes}`}
                  extraction={extractionResult}
                  onResetUpload={resetCurrentBillFlow}
                  onBillReviewed={setReviewedBill}
                  onAuditComplete={handleAuditComplete}
                  onGoToInsurance={() => setActiveView('insurance-check')}
                />
              )}
              {auditResult && (
                <BillAuditResults
                  key={`audit-${auditRunNonce}`}
                  auditResult={auditResult}
                  searchQuery={searchQuery}
                  onGoToUpload={() => setActiveView('upload-bill')}
                  onFindingsUpdated={handleAuditFindingsUpdated}
                  onGoToDispute={() => setActiveView('dispute-letters')}
                />
              )}
              <AuditSummaryCharts />
              <RecentAuditActivity searchQuery={searchQuery} />
            </>
          )}

          {activeView === 'upload-bill' && (
            <>
              <UploadBillCard
                onExtractionComplete={handleExtractionComplete}
                onOpenAuditorInfo={() => setActiveView('bill-auditor')}
              />
              {extractionResult && (
                <BillExtractionReview
                  key={`${extractionResult.file_name}-${extractionResult.file_size_bytes}`}
                  extraction={extractionResult}
                  onResetUpload={resetCurrentBillFlow}
                  onBillReviewed={setReviewedBill}
                  onAuditComplete={handleAuditComplete}
                  onGoToInsurance={() => setActiveView('insurance-check')}
                />
              )}
              {auditResult && (
                <BillAuditResults
                  key={`audit-${auditRunNonce}`}
                  auditResult={auditResult}
                  searchQuery={searchQuery}
                  onGoToUpload={() => setActiveView('upload-bill')}
                  onFindingsUpdated={handleAuditFindingsUpdated}
                  onGoToDispute={() => setActiveView('dispute-letters')}
                />
              )}
            </>
          )}

          {activeView === 'bill-auditor' && (
            <BillAuditResults
              key={`auditor-view-${auditRunNonce}`}
              auditResult={auditResult}
              searchQuery={searchQuery}
              onGoToUpload={() => setActiveView('upload-bill')}
              onFindingsUpdated={handleAuditFindingsUpdated}
              onGoToDispute={() => setActiveView('dispute-letters')}
            />
          )}

          {activeView === 'evidence-graph' && (
            <EvidenceGraphPage
              key={auditResult?.audit_id || 'evidence-default'}
              reviewedBill={reviewedBill}
              auditResult={auditResult}
              searchQuery={searchQuery}
              onGoToUpload={() => setActiveView('upload-bill')}
            />
          )}

          {activeView === 'pre-bill-guardian' && (
            <PreBillGuardianPage
              key={`guardian-${auditResult?.audit_id || 'default'}`}
              reviewedBill={reviewedBill}
              auditResult={auditResult}
              onNavigate={setActiveView}
            />
          )}

          {activeView === 'digital-twin' && (
            <DigitalTwinPage
              auditResult={auditResult}
              coverageResult={coverageResult}
            />
          )}

          {activeView === 'insurance-check' && (
            <InsuranceCheckPage
              reviewedBill={reviewedBill}
              auditId={auditResult?.audit_id || null}
              coverageResult={coverageResult}
              onCoverageComplete={setCoverageResult}
              onGoToUpload={() => setActiveView('upload-bill')}
              searchQuery={searchQuery}
            />
          )}

          {activeView === 'audit-reports' && (
            <AuditReportsPage onGoToUpload={() => setActiveView('upload-bill')} />
          )}

          {activeView === 'dispute-letters' && (
            <DisputeLettersPage
              reviewedBill={reviewedBill}
              auditResult={auditResult}
              coverageResult={coverageResult}
              disputeLetter={disputeLetter}
              onDisputeChange={setDisputeLetter}
              onGoToUpload={() => setActiveView('upload-bill')}
            />
          )}

          {activeView === 'audit-history' && (
            <AuditHistoryPage
              globalSearchQuery={searchQuery}
              onGoToUpload={() => setActiveView('upload-bill')}
              onGoToDispute={() => setActiveView('dispute-letters')}
            />
          )}

          {activeView === 'settings' && (
            <ModulePlaceholder
              viewId={activeView}
              apiStatus={apiStatus}
              apiHealth={apiHealth}
              apiError={apiError}
              onRefreshHealth={handleRefreshHealth}
              onReturnDashboard={() => setActiveView('dashboard')}
            />
          )}
        </main>
      </div>
    </div>
  )
}

export default App
