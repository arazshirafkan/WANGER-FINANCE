import { useApi } from '@/api/client'
import type { PortfolioAnalysis, Slice } from '@/api/types'
import { Bars, Correlation } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatPercent } from '@/i18n/format'
import { Card, Empty, Load, N, Notice, Stat, Stats, Table } from '@/ui'
import { ExposureView, StressCard } from '../Risk'
import { RiskAnalyticsCard } from '../RiskTools'

const GROUPS = ['asset_class', 'currency', 'country', 'sector', 'account'] as const

export function useShareRows(currency: string) {
  const { code, t } = useT()
  return (group: string, rows: Slice[]) => rows.map((r) => ({ key: String(r.key), label: r.key === null ? t('alloc.unknown') : group === 'asset_class' ? code('asset', r.key) : group === 'country' && r.key === 'cash' ? code('asset', 'cash') : group === 'sector' ? code('sector', r.key) : r.key, value: Math.max(Number(r.share), 0), text: formatPercent(r.share, 1), note: formatMoney(r.value, currency) }))
}

export function Allocation({ allocation, currency, funds }: { allocation: Record<string, Slice[]>; currency: string; funds?: string[] }) {
  const { t, code } = useT()
  const rows = useShareRows(currency)
  const groups = GROUPS.filter((g) => allocation[g]?.length)
  if (!groups.length) return <p className="text-sm text-muted">{t('alloc.none')}</p>
  return (
    <>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {groups.map((g) => <div key={g}><h3 className="mb-2 text-sm font-medium">{code('alloc_group', g)}</h3><Bars label={code('alloc_group', g)} rows={rows(g, allocation[g]!)} /></div>)}
      </div>
      {!!funds?.length && <p className="mt-3 text-xs text-muted">{t('alloc.funds', { list: funds.join(', ') })}</p>}
    </>
  )
}

export function IncomeCard({ income }: { income: PortfolioAnalysis['income'] }) {
  const { t } = useT()
  const { months, by_instrument: by, currency } = income
  return (
    <Card title={t('income.title')} note={t('income.note')}>
      {months.length === 0 ? <p className="text-sm text-muted">{t('income.none')}</p> : (
        <div className="grid gap-4">
          <Stats><Stat label={t('income.last_12')}><N>{formatMoney(income.last_12_months, currency)}</N></Stat><Stat label={t('income.total')}><N>{formatMoney(income.total, currency)}</N></Stat></Stats>
          <div className="grid gap-6 md:grid-cols-2">
            <div><h3 className="mb-2 text-sm font-medium">{t('income.by_month')}</h3><Bars signed label={t('income.by_month')} rows={months.slice(-12).map((m) => ({ key: m.month, label: m.month, value: Number(m.amount), text: formatMoney(m.amount, currency) }))} /></div>
            <Table caption={t('income.by_instrument')} rows={by} id={(r) => r.instrument_id ?? 'cash'} columns={[{ head: t('common.instrument'), cell: (r) => r.symbol ?? t('income.interest') }, { head: t('portfolio.income'), end: true, cell: (r) => <N>{formatMoney(r.amount, currency)}</N> }]} />
          </div>
        </div>
      )}
    </Card>
  )
}

/** Where the money is, how it moves together, what it pays and what a fall would do. */
export function AnalysisView({ portfolioId, part }: { portfolioId: string; part: 'allocation' | 'risk' }) {
  const { t } = useT()
  const q = useApi<PortfolioAnalysis>(`/portfolios/${portfolioId}/analysis`)
  return (
    <Load q={q} empty={(a) => !a.exposure?.by_instrument.length && !a.allocation.asset_class?.length && <Empty title={t('portfolio.no_holdings')} />}>
      {(a) => part === 'allocation' ? (
        <>
          {a.missing.length > 0 && <Notice tone="warn">{t('portfolio.missing', { list: a.missing.join(', ') })}</Notice>}
          <Card title={t('alloc.title')} note={t('alloc.note')}><Allocation allocation={a.allocation} currency={a.currency} funds={a.funds} /></Card>
          <IncomeCard income={a.income} />
        </>
      ) : (
        <>
          {a.exposure && <Card title={t('risk.exposure')}><ExposureView e={a.exposure} currency={a.currency} /></Card>}
          <RiskAnalyticsCard scope={`portfolio/${portfolioId}`} />
          {a.correlation.keys.length > 1 && <Card title={t('portfolio.correlation')} note={t('portfolio.correlation_note', { n: a.correlation.window_days })}><Correlation label={t('portfolio.correlation')} {...a.correlation} />{a.correlation.unavailable.length > 0 && <p className="mt-2 text-xs text-muted">{t('portfolio.no_history', { list: a.correlation.unavailable.join(', ') })}</p>}</Card>}
          <StressCard scope={`portfolio/${portfolioId}`} />
        </>
      )}
    </Load>
  )
}
