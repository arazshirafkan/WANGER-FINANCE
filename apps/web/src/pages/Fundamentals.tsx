import { useApi } from '@/api/client'
import type { Fundamentals, Instrument } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, useDate } from '@/i18n/format'
import { Badge, Card, Load, N, Notice, Stat, Stats, Table } from '@/ui'
import { Freshness } from './shared'
import { useDay } from './portfolios/Performance'

const YEARLY = ['revenue', 'gross_profit', 'operating_income', 'net_income', 'eps_diluted', 'dividends_per_share', 'operating_cash_flow', 'capital_expenditure', 'assets', 'liabilities', 'equity', 'cash', 'long_term_debt'] as const
const PER_SHARE = ['eps_diluted', 'dividends_per_share']
const compact = (v: string | number | null | undefined) => formatNumber(v, { notation: 'compact', maximumFractionDigits: 2 })

/** Company figures as filed with the SEC. What was not filed stays empty. */
export function FundamentalsPanel({ instrument }: { instrument: Instrument }) {
  const { t, code } = useT()
  const day = useDay()
  const date = useDate()
  const q = useApi<Fundamentals>(`/fundamentals/${instrument.id}`)
  return (
    <Load q={q}>
      {(d) => d.status !== 'ok' ? <Notice>{code('fund_status', d.status)}</Notice> : (
        <>
          {d.error && <Notice tone="warn">{t('fund.stale', { at: date(d.retrieved_at) })}</Notice>}
          <Card title={t('fund.valuation')} note={t('fund.valuation_note')}>
            <Stats>
              <Stat label={t('fund.market_cap')} note={<Freshness value={d.freshness} />}><N>{d.market_cap === null ? '—' : `${compact(d.market_cap)} ${d.currency}`}</N></Stat>
              {d.ratios.map((r) => <Stat key={r.key} label={code('ratio', r.key)}><span title={r.formula}><N>{r.value === null ? '—' : r.percent ? formatPercent(r.value, 1) : formatNumber(r.value, { maximumFractionDigits: 2 })}</N></span></Stat>)}
            </Stats>
            <details className="mt-3 text-sm"><summary className="min-h-10 cursor-pointer py-2 font-medium">{t('fund.formulas')}</summary><dl className="grid gap-1 text-xs" dir="ltr" lang="en">{d.ratios.map((r) => <div key={r.key} className="flex flex-wrap gap-x-2"><dt className="font-medium">{r.key.replaceAll('_', ' ')}</dt><dd className="text-muted">{r.formula}</dd></div>)}</dl></details>
          </Card>
          <Card title={t('fund.trailing')} note={t('fund.trailing_note')}>
            <Stats>{Object.entries(d.trailing).map(([k, v]) => <Stat key={k} label={code('fund_item', k)} note={`${code('fund_basis', v.basis)} · ${day(v.ends_on)}`}><N>{PER_SHARE.includes(k) ? formatMoney(v.value, d.currency) : compact(v.value)}</N></Stat>)}</Stats>
          </Card>
          <Card title={t('fund.years')} note={t('fund.years_note', { currency: d.currency })}>
            <Table caption={t('fund.years')} rows={YEARLY.filter((k) => d.years.some((y) => y[k] != null))} id={(k) => k} columns={[{ head: t('fund.item'), cell: (k) => code('fund_item', k) }, ...d.years.map((y) => ({ head: day(String(y.ends_on)), end: true, cell: (k: string) => <N>{y[k] == null ? '—' : PER_SHARE.includes(k) ? formatNumber(y[k], { maximumFractionDigits: 2 }) : compact(y[k])}</N> }))]} />
          </Card>
          <p className="text-xs text-muted">{t('fund.filed', { form: d.last_filing.form, at: day(d.last_filing.filed_on) })} <a className="underline" href={d.filings_url} target="_blank" rel="noreferrer">{t('fund.open_filings')}</a> <Badge>SEC EDGAR</Badge></p>
        </>
      )}
    </Load>
  )
}
