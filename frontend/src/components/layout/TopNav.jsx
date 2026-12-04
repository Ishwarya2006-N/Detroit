import { useState } from 'react'
import { Bell, ChevronDown, Menu, Search, X } from 'lucide-react'
import { BrandMark } from './Sidebar'

export default function TopNav({
  searchQuery,
  onSearchChange,
  onToggleSidebar,
  apiStatus,
  apiHealth,
  onRefreshHealth,
  onNavigate,
}) {
  const [openMenu, setOpenMenu] = useState(null)

  const toggleMenu = (menuName) => {
    setOpenMenu((prev) => (prev === menuName ? null : menuName))
  }

  const statusLabel =
    apiStatus === 'connected'
      ? 'API Online'
      : apiStatus === 'checking'
        ? 'Checking API...'
        : 'API Offline'

  return (
    <header className="topnav">
      <div className="topnav-left">
        <button
          type="button"
          className="mobile-menu-btn"
          onClick={onToggleSidebar}
          aria-label="Open navigation menu"
        >
          <Menu size={20} />
        </button>

        <div className="topnav-logo">
          <BrandMark size={30} />
          <div className="topnav-logo-text">
            <span className="topnav-logo-name">MediAudit AI</span>
            <span className="topnav-logo-tagline">Smart Hospital Bill Auditing Before You Pay</span>
          </div>
        </div>
      </div>

      <div className="topnav-search" role="search">
        <Search size={16} className="topnav-search-icon" aria-hidden="true" />
        <input
          type="search"
          className="topnav-search-input"
          placeholder="Search preview cases, facilities, or statuses..."
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
          aria-label="Search audit activity"
        />
        {searchQuery && (
          <button
            type="button"
            className="topnav-search-clear"
            onClick={() => onSearchChange('')}
            aria-label="Clear search"
          >
            <X size={15} />
          </button>
        )}
      </div>

      <div className="topnav-right">
        <button
          type="button"
          className={`api-status-pill ${apiStatus}`}
          onClick={onRefreshHealth}
          title="Click to re-check FastAPI backend health (/api/health)"
        >
          <span className="status-dot" aria-hidden="true" />
          <span className="api-status-text">{statusLabel}</span>
        </button>

        <div className="topnav-icon-wrap">
          <button
            type="button"
            className="topnav-icon-btn"
            onClick={() => toggleMenu('notifications')}
            aria-label="Notifications"
            aria-expanded={openMenu === 'notifications'}
          >
            <Bell size={18} />
            <span className="notification-dot" aria-hidden="true" />
          </button>

          {openMenu === 'notifications' && (
            <div className="popover-menu" role="dialog" aria-label="Notifications">
              <div className="popover-header">
                <span>System Notifications</span>
                <button
                  type="button"
                  className="topnav-search-clear"
                  style={{ position: 'static', transform: 'none' }}
                  onClick={() => setOpenMenu(null)}
                  aria-label="Close notifications"
                >
                  <X size={15} />
                </button>
              </div>
              <div className="popover-list">
                <div className="popover-item">
                  <strong>FastAPI Backend Connection</strong>
                  {apiStatus === 'connected' && apiHealth
                    ? `${apiHealth.service} (${apiHealth.version}) responded OK.`
                    : apiStatus === 'checking'
                      ? 'Verifying /api/health endpoint...'
                      : 'Backend unreachable. Start FastAPI on port 8000.'}
                </div>
                <div className="popover-item">
                  <strong>Milestone Status: Task 2 UI</strong>
                  Dashboard shell ready. OCR, PyMuPDF, and LLM audit endpoints connect in upcoming tasks.
                </div>
              </div>
              <button
                type="button"
                className="popover-action-btn"
                onClick={() => {
                  setOpenMenu(null)
                  onNavigate('settings')
                }}
              >
                Inspect Backend Diagnostics
              </button>
            </div>
          )}
        </div>

        <div className="topnav-icon-wrap">
          <button
            type="button"
            className="profile-btn"
            onClick={() => toggleMenu('profile')}
            aria-label="User profile menu"
            aria-expanded={openMenu === 'profile'}
          >
            <span className="profile-avatar">MA</span>
            <span className="profile-meta">
              <span className="profile-name">Audit Reviewer</span>
              <span className="profile-role">Workspace Preview</span>
            </span>
            <ChevronDown size={15} color="#64748b" />
          </button>

          {openMenu === 'profile' && (
            <div className="popover-menu" role="dialog" aria-label="Profile Menu">
              <div className="popover-header">
                <span>Audit Reviewer</span>
                <span className="pill-tag">Preview</span>
              </div>
              <div className="popover-list">
                <div className="popover-item">
                  <strong>Environment</strong>
                  {apiHealth?.environment || 'development'} • Vite React Frontend
                </div>
                <div className="popover-item">
                  <strong>Quick Navigation</strong>
                  Switch between Upload Bill, Dashboard, and Backend Settings.
                </div>
              </div>
              <button
                type="button"
                className="popover-action-btn"
                onClick={() => {
                  setOpenMenu(null)
                  onNavigate('settings')
                }}
              >
                Open Settings &amp; API Health
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
