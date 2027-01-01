import { formatMoney, formatPercent } from './i18n/format'

type Code = (group: string, value: string | null | undefined, params?: Record<string, unknown>) => string
const SHARES = ['drawdown_above', 'weight_above']
export const isShare = (kind: string) => SHARES.includes(kind)

/** Text of a notification that a portfolio passed one of its limits. */
export function limitText(p: Record<string, unknown>, code: Code): string {
  const rule = String(p.rule)
  const show = (v: unknown) => (isShare(rule) ? formatPercent(v as string, 1) : formatMoney(v as string, p.currency as string))
  return code('limit_fired', rule, { portfolio: p.portfolio, symbol: p.symbol, value: show(p.value), threshold: show(p.threshold) })
}
