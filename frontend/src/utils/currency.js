export const DEFAULT_CURRENCY = import.meta.env.VITE_DEFAULT_CURRENCY || 'INR'
export const CURRENCY_SYMBOL = '₹'

/**
 * Format a numeric value as Indian Rupees (INR / ₹) using Indian digit grouping.
 * @param {number|string|null|undefined} value
 * @param {{ decimals?: number }} [options]
 * @returns {string}
 */
export function formatINR(value, { decimals = 2 } = {}) {
  const num = Number(value ?? 0)
  if (!Number.isFinite(num)) {
    return `${CURRENCY_SYMBOL}0.00`
  }

  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: DEFAULT_CURRENCY,
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(num)
}
