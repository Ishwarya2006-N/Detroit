import {
  Activity,
  Bot,
  Clock,
  FileBarChart2,
  FileCheck2,
  FileSearch,
  FileText,
  GitBranch,
  Layers,
  LayoutDashboard,
  Settings,
  ShieldCheck,
  UploadCloud,
  X,
} from 'lucide-react'
import { SIDEBAR_NAV_ITEMS } from '../../data/previewData'

const NAV_ICON_MAP = {
  dashboard: LayoutDashboard,
  'upload-bill': UploadCloud,
  'bill-auditor': FileSearch,
  'evidence-graph': GitBranch,
  'pre-bill-guardian': Bot,
  'digital-twin': Layers,
  'insurance-check': FileCheck2,
  'audit-reports': FileBarChart2,
  'dispute-letters': FileText,
  'audit-history': Clock,
  settings: Settings,
}

export function BrandMark({ size = 34 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="mediAuditGrad" x1="4" y1="4" x2="36" y2="36" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0D9488" />
          <stop offset="100%" stopColor="#0284C7" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="36" height="36" rx="10" fill="url(#mediAuditGrad)" />
      <path
        d="M20 9L29 12.8V19.6C29 25.1 25.1 29.8 20 31.3C14.9 29.8 11 25.1 11 19.6V12.8L20 9Z"
        stroke="#FFFFFF"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <path
        d="M14.5 20H17.4L19 16.5L21.2 23.2L22.8 20H25.5"
        stroke="#CCFBF1"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export default function Sidebar({ activeView, onSelectView, isOpen, onClose }) {
  const handleItemClick = (id) => {
    onSelectView(id)
    onClose()
  }

  return (
    <>
      <div
        className={`sidebar-backdrop ${isOpen ? 'open' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className={`sidebar ${isOpen ? 'open' : ''}`} aria-label="Primary Sidebar Navigation">
        <div className="sidebar-header">
          <div className="sidebar-brand">
            <BrandMark size={34} />
            <div>
              <div className="sidebar-brand-title">MediAudit AI</div>
              <div className="sidebar-brand-sub">Pre-Payment Audit</div>
            </div>
          </div>
          <button
            type="button"
            className="sidebar-close-btn"
            onClick={onClose}
            aria-label="Close navigation menu"
          >
            <X size={18} />
          </button>
        </div>

        <div className="sidebar-section-label">Audit Workspace</div>
        <nav className="sidebar-nav">
          {SIDEBAR_NAV_ITEMS.map((item) => {
            const Icon = NAV_ICON_MAP[item.id] || Activity
            const isActive = activeView === item.id

            return (
              <button
                key={item.id}
                type="button"
                className={`sidebar-nav-item ${isActive ? 'active' : ''}`}
                onClick={() => handleItemClick(item.id)}
                aria-current={isActive ? 'page' : undefined}
              >
                <span className="sidebar-nav-left">
                  <Icon size={18} className="sidebar-nav-icon" />
                  <span>{item.label}</span>
                </span>
                {item.badge && <span className="sidebar-badge">{item.badge}</span>}
              </button>
            )
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-compliance-card">
            <div className="sidebar-compliance-title">
              <ShieldCheck size={16} color="#2dd4bf" />
              <span>Pre-Payment Safeguard</span>
            </div>
            <p className="sidebar-compliance-text">
              Designed for itemized bill verification, duplicate detection, and coverage review.
            </p>
          </div>
        </div>
      </aside>
    </>
  )
}
