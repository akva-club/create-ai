/** Decimal number with ≤ 2 fractional digits → integer ×100 (EUR → cents, % → bps) without float error. */
export function hundredths(s: string): number | null {
  const t = s.replace(/[\s ]/g, '').replace(',', '.')
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null
  const [whole, frac = ''] = t.split('.')
  return Number(whole) * 100 + Number(frac.padEnd(2, '0'))
}
