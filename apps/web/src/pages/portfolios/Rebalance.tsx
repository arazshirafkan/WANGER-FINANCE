import { useState } from 'react'
import { useSave, type S } from '@/api/client'
import type { Portfolio } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent } from '@/i18n/format'
import { Button, Card, ErrorNote, Field, N, Num, Select, Stat, Stats, Table } from '@/ui'

type Holding = S['HoldingOut']
interface Plan {
  currency: string; value: string; turnover: string; turnover_fraction: string; estimated_fees: string; cash_before: string; cash_after: string; missing: string[]
  rows: { instrument_id: string; symbol: string; current_weight: string; target_weight: string; weight_after: string; quantity_change: string; value_change: string; price: string }[]
  before: Record<'annual_volatility' | 'var_95' | 'max_drawdown', number | null> | null; after: Plan['before']
}

export function Rebalance({ portfolio }: { portfolio: Portfolio }) {
  const { t, code } = useT()
  const [method, setMethod] = useState('equal')
  const [cash, setCash] = useState('0')
  const [weights, setWeights] = useState<Record<string, string>>({})
  const calc = useSave<Plan>([])
  const total = Number(portfolio.value)
  const weight = (h: Holding) => weights[h.instrument_id] ?? (total > 0 && h.market_value ? ((Number(h.market_value) / total) * 100).toFixed(1) : '0')
  const sum = portfolio.holdings.reduce((a, h) => a + Number(weight(h)), Number(cash))
  const r = calc.data
  return (
    <Card title={t('rebalance.title')} note={t('rebalance.note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); calc.mutate({ path: `/portfolios/${portfolio.id}/rebalance`, body: { method, cash_weight: String(Number(cash) / 100), ...(method === 'custom' ? { targets: Object.fromEntries(portfolio.holdings.map((h) => [h.instrument_id, String(Number(weight(h)) / 100)])) } : {}) } }) }}>
        <div className="flex flex-wrap items-end gap-3">
          <Field label={t('rebalance.method')} className="w-full sm:w-72"><Select value={method} onChange={(v) => { setMethod(v); calc.reset() }} options={(['equal', 'inverse_volatility', 'custom'] as const).map((m) => [m, code('rebalance', m)] as const)} /></Field>
          <Field label={t('rebalance.cash')} className="w-32"><Num required value={cash} onChange={setCash} /></Field>
          <Button type="submit" busy={calc.isPending}>{t('decisions.calculate')}</Button>
        </div>
        {method === 'custom' && <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{portfolio.holdings.map((h) => <Field key={h.instrument_id} label={`${h.symbol} (%)`}><Num required value={weight(h)} onChange={(v) => setWeights({ ...weights, [h.instrument_id]: v })} /></Field>)}<p className={`self-end pb-2 text-sm ${Math.abs(sum - 100) > 0.01 ? 'text-down' : 'text-muted'}`}>{t('rebalance.sum', { value: formatNumber(sum, { maximumFractionDigits: 1 }) })}</p></div>}
        <ErrorNote error={calc.error} />
      </form>
      {r && (
        <div role="status" className="mt-4 grid gap-4 border-t border-line pt-4">
          <Table caption={t('rebalance.title')} rows={r.rows} id={(x) => x.instrument_id} columns={[
            { head: t('common.instrument'), cell: (x) => <N>{x.symbol}</N> },
            { head: t('rebalance.now'), end: true, cell: (x) => <N>{formatPercent(x.current_weight, 1)}</N> },
            { head: t('rebalance.target'), end: true, cell: (x) => <N>{formatPercent(x.target_weight, 1)}</N> },
            { head: t('rebalance.after'), end: true, cell: (x) => <N>{formatPercent(x.weight_after, 1)}</N> },
            { head: t('rebalance.quantity'), end: true, cell: (x) => <N>{formatNumber(x.quantity_change, { signDisplay: 'exceptZero' })}</N> },
            { head: t('rebalance.value'), end: true, cell: (x) => <N>{formatMoney(x.value_change, r.currency, true)}</N> },
          ]} />
          <Stats>
            <Stat label={t('rebalance.turnover')} note={formatPercent(r.turnover_fraction, 1)}><N>{formatMoney(r.turnover, r.currency)}</N></Stat>
            <Stat label={t('rebalance.fees')}><N>{formatMoney(r.estimated_fees, r.currency)}</N></Stat>
            <Stat label={t('rebalance.cash_after')}><N>{formatMoney(r.cash_after, r.currency)}</N></Stat>
            {r.before && r.after && <Stat label={t('var.annual_volatility')} note={t('rebalance.was', { value: formatPercent(r.before.annual_volatility, 1) })}><N>{formatPercent(r.after.annual_volatility, 1)}</N></Stat>}
            {r.before && r.after && <Stat label={t('rebalance.var')} note={t('rebalance.was', { value: formatPercent(r.before.var_95, 2) })}><N>{formatPercent(r.after.var_95, 2)}</N></Stat>}
          </Stats>
        </div>
      )}
    </Card>
  )
}
