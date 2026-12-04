/**
 * Illustrative UI preview dataset for dashboard layout (INR / ₹).
 * Note: These placeholder figures are strictly for UI layout preview and
 * do NOT represent real patient records, verified market prices, or executed AI audit findings.
 */

export const DASHBOARD_KPIS = [
  {
    id: 'total-bills',
    label: 'Total Bills Audited',
    value: '18',
    helper: 'Illustrative preview count',
    tone: 'navy',
  },
  {
    id: 'items-flagged',
    label: 'Items Flagged for Review',
    value: '27',
    helper: 'Across 4 audit rules (preview)',
    tone: 'teal',
  },
  {
    id: 'disputed-amount',
    label: 'Potential Disputed Amount',
    amountInr: 48250,
    helper: 'Sample pre-payment variance (INR)',
    tone: 'blue',
  },
  {
    id: 'pending-approvals',
    label: 'Pending Approvals',
    value: '5',
    helper: 'Awaiting reviewer sign-off',
    tone: 'amber',
  },
]

export const MONTHLY_AUDIT_TREND = [
  { month: 'Jul', billsAudited: 6, itemsFlagged: 9, disputedAmountInr: 14200 },
  { month: 'Aug', billsAudited: 9, itemsFlagged: 14, disputedAmountInr: 21500 },
  { month: 'Sep', billsAudited: 11, itemsFlagged: 18, disputedAmountInr: 28900 },
  { month: 'Oct', billsAudited: 14, itemsFlagged: 21, disputedAmountInr: 35400 },
  { month: 'Nov', billsAudited: 18, itemsFlagged: 27, disputedAmountInr: 48250 },
]

export const FLAGGED_CATEGORY_BREAKDOWN = [
  { name: 'Duplicate Charges', value: 9, color: '#0b1f3a' },
  { name: 'Unusual Prices', value: 8, color: '#0d9488' },
  { name: 'Excess Quantities', value: 6, color: '#0284c7' },
  { name: 'Non-Covered Items', value: 4, color: '#38bdf8' },
]

export const RECENT_AUDIT_ACTIVITY = [
  {
    id: 'AUD-PREVIEW-104',
    facility: 'Sample General Medical Center',
    billType: 'Inpatient Summary (Sample)',
    uploadedDate: '2026-11-26',
    billedTotal: 145000,
    flaggedItems: 6,
    potentialSavings: 14200,
    status: 'Needs Review',
    statusTone: 'review',
  },
  {
    id: 'AUD-PREVIEW-103',
    facility: 'Sample Regional Surgical Clinic',
    billType: 'Outpatient Procedure (Sample)',
    uploadedDate: '2026-11-24',
    billedTotal: 68500,
    flaggedItems: 4,
    potentialSavings: 9450,
    status: 'Flagged Variance',
    statusTone: 'flagged',
  },
  {
    id: 'AUD-PREVIEW-102',
    facility: 'Sample Heart & Vascular Care',
    billType: 'Diagnostic Imaging (Sample)',
    uploadedDate: '2026-11-21',
    billedTotal: 42800,
    flaggedItems: 2,
    potentialSavings: 5600,
    status: 'Pending Approval',
    statusTone: 'pending',
  },
  {
    id: 'AUD-PREVIEW-101',
    facility: 'Sample City Orthopedic Hospital',
    billType: 'Emergency Care Statement (Sample)',
    uploadedDate: '2026-11-18',
    billedTotal: 112400,
    flaggedItems: 5,
    potentialSavings: 19000,
    status: 'Summary Ready',
    statusTone: 'ready',
  },
]

export const SIDEBAR_NAV_ITEMS = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'upload-bill', label: 'Upload Bill' },
  { id: 'bill-auditor', label: 'Bill Auditor' },
  { id: 'evidence-graph', label: 'Evidence Graph' },
  { id: 'pre-bill-guardian', label: 'Pre-Bill Guardian' },
  { id: 'digital-twin', label: 'Financial Digital Twin' },
  { id: 'insurance-check', label: 'Insurance Check' },
  { id: 'audit-reports', label: 'Audit Reports' },
  { id: 'dispute-letters', label: 'Dispute Letters' },
  { id: 'audit-history', label: 'Audit History' },
  { id: 'settings', label: 'Settings' },
]
