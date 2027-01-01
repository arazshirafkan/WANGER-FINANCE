import { useState } from 'react'
import { query, useApi } from '@/api/client'
import type { Figure, History } from '@/api/types'
import { LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, useDate } from '@/i18n/format'
import { Card, Empty, ErrorNote, Field, Load, N, Notice, Num, Pnl, Select, Stat, Stats, Table, Tabs } from '@/ui'
import { InstrumentSelect } from '../shared'

export const PERIODS = ['1w', '1m', '3m', '6m', 'ytd', '1y', '3y', '5y', 'all'] as const
const RATIOS = new Set(['sharpe', 'sortino', 'calmar', 'beta', 'correlation', 'information_ratio'])
const COMPARED = ['beta', 'alpha', 'correlation', 'tracking_error', 'information_ratio']

export function FigureValue({ name, f, signed }: { name?: string; f: Figure | undefined; signed?: boolean }) {
  const { code } = useT()
  if (!f || f.value === null) return <span className="text-sm font-normal text-muted">{code('figure_reason', f?.reason ?? 'missing_prices', { n: f?.n ?? 0 })}</span>
  if (name && (name === 'drawdown_days')) return <N>{formatNumber(f.value, { maximumFractionDigits: 0 })}</N>
  if (name && RATIOS.has(name)) return <N>{formatNumber(f.value, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</N>
  return signed ? <Pnl value={f.value} text={formatPercent(f.value, 2, true)} /> : <N>{formatPercent(f.value)}</N>
}

/** Days arrive as dates without a time; they are the same day in every time zone. */
export function useDay() {
  const date = useDate()
  return (day: string | number) => date(typeof day === 'string' ? `${day.slice(0, 10)}T12:00:00Z` : day, false)
}
const at = (day: string) => Date.parse(`${day}T12:00:00Z`)

export function GrowthChart({ h, height }: { h: History; height?: number }) {
  const { t } = useT()
  const day = useDay()
  const points = (h.curve ?? []).filter((p) => p.index !== null)
  return (
    <LineChart label={t('perf.growth')} height={height} x={points.map((p) => at(p.day))} baseline={0} formatX={day} formatY={(v) => formatPercent(v, 1, true)}
      series={[{ name: t('perf.portfolio'), color: 'var(--c1)', points: points.map((p) => p.index! - 1) }, ...(h.benchmark?.status === 'ok' ? [{ name: h.benchmark.symbol, color: 'var(--c2)', dashed: true, points: points.map((p) => (p.benchmark === null ? null : p.benchmark - 1)) }] : [])]} />
  )
}

export function ValueChart({ h, height }: { h: History; height?: number }) {
  const { t } = useT()
  const day = useDay()
  const curve = h.curve ?? []
  return (
    <LineChart label={t('perf.value')} height={height} x={curve.map((p) => at(p.day))} formatX={day} formatY={(v) => formatNumber(v, { maximumFractionDigits: 0 })}
      series={[{ name: t('common.value'), color: 'var(--c1)', points: curve.map((p) => (p.value === null ? null : +p.value)) }, { name: t('portfolio.contributed'), color: 'var(--c3)', dashed: true, points: curve.map((p) => +p.contributed) }]} />
  )
}

function Months({ rows }: { rows: NonNullable<History['monthly']> }) {
  const { t } = useT()
  const years = [...new Set(rows.map((r) => r.year))].sort((a, b) => b - a)
  const at = (y: number, m: number) => rows.find((r) => r.year === y && r.month === m)?.return ?? null
  const total = (y: number) => rows.filter((r) => r.year === y).reduce<number | null>((a, r) => (a === null || r.return === null ? null : a * (1 + r.return)), 1)
  return (
    <Table caption={t('perf.months')} rows={years} id={String} columns={[
      { head: t('perf.year'), cell: (y) => <N>{y}</N> },
      ...Array.from({ length: 12 }, (_, i) => ({ head: String(i + 1).padStart(2, '0'), end: true, cell: (y: number) => { const v = at(y, i + 1); return v === null ? <span className="text-muted">—</span> : <Pnl value={v} text={formatPercent(v, 1, true)} /> } })),
      { head: t('perf.whole_year'), end: true, cell: (y) => { const v = total(y); return <b><Pnl value={v === null ? null : v - 1} text={v === null ? '—' : formatPercent(v - 1, 1, true)} /></b> } },
    ]} />
  )
}

/** Return, comparison and risk of one portfolio or of everything together. `path` answers with the same shape for both. */
export function PerformanceView({ path, benchmarkId, params }: { path: string; benchmarkId?: string | null; params?: Record<string, string> }) {
  const { t, code } = useT()
  const day = useDay()
  const [period, setPeriod] = useState<string>('1y')
  const [benchmark, setBenchmark] = useState(benchmarkId ?? '')
  const [riskFree, setRiskFree] = useState('0')
  const [asValue, setAsValue] = useState(false)
  const rate = Number(riskFree) >= 0 && Number(riskFree) <= 50 ? Number(riskFree) / 100 : 0
  const q = useApi<History>(`${path}${query({ ...params, period, benchmark_id: benchmark, risk_free: rate || null })}`, { placeholderData: (old) => old })
  return (
    <>
      <div className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={t('perf.period')}><Select value={period} onChange={setPeriod} options={PERIODS.map((p) => [p, code('period', p)] as const)} /></Field>
        <InstrumentSelect label={t('perf.benchmark')} value={benchmark} onChange={setBenchmark} optional={t('perf.no_benchmark')} only={(i) => !!i.source_id} />
        <Field label={t('perf.risk_free')}><Num value={riskFree} onChange={setRiskFree} /></Field>
      </div>
      <Load q={q} empty={(h) => h.status !== 'ok' && <Empty title={t('perf.none')}>{t('perf.none_body')}</Empty>}>
        {(h) => {
          const r = h.result!
          return (
            <>
              {q.error && <ErrorNote error={q.error} />}
              {h.missing.length > 0 && <Notice tone="warn">{t('perf.missing', { list: h.missing.join(', ') })}</Notice>}
              {h.issues.length > 0 && <Notice tone="warn">{t('perf.issues', { n: h.issues.length })}</Notice>}
              <Card title={t('perf.result')} note={t('perf.range', { from: day(r.start), to: day(r.end) }) + (r.shortened ? ` ${t('perf.shortened')}` : '')}>
                <Stats>
                  <Stat label={t('perf.twr')} note={t('perf.twr_note')}><FigureValue f={r.twr} signed /></Stat>
                  <Stat label={t('perf.mwr')} note={t('perf.mwr_note')}><FigureValue f={r.mwr_period} signed /></Stat>
                  <Stat label={t('perf.gain')}><Pnl value={r.gain} currency={h.currency} /></Stat>
                  <Stat label={t('perf.net_flow')}><N>{formatMoney(r.net_flow, h.currency, true)}</N></Stat>
                  <Stat label={t('perf.twr_annual')}><FigureValue f={r.twr_annual} signed /></Stat>
                  {h.benchmark && <Stat label={t('perf.versus', { name: h.benchmark.symbol })} note={h.benchmark.status === 'ok' ? t('perf.benchmark_return', { value: formatPercent(h.benchmark.return, 2, true) }) : undefined}>{h.benchmark.status === 'ok' ? <Pnl value={h.benchmark.excess} text={formatPercent(h.benchmark.excess, 2, true)} /> : <span className="text-sm font-normal text-muted">{code('reason', h.benchmark.status)}</span>}</Stat>}
                </Stats>
                {h.benchmark?.status === 'ok' && <p className="mt-2 text-xs text-muted">{t('perf.price_index_note')}</p>}
              </Card>
              <Card title={asValue ? t('perf.value') : t('perf.growth')} note={asValue ? undefined : t('perf.growth_note')} actions={<Tabs label={t('chart.table')} value={asValue ? 'value' : 'growth'} onChange={(k) => setAsValue(k === 'value')} tabs={[['growth', t('perf.growth')], ['value', t('common.value')]]} />}>
                {asValue ? <ValueChart h={h} /> : <GrowthChart h={h} />}
                {h.carried_days > 0 && <p className="mt-2 text-xs text-muted">{t('perf.carried', { n: h.carried_days })}</p>}
              </Card>
              <Card title={t('perf.risk')} note={t('perf.risk_note')}>
                {h.risk ? <Stats>{Object.entries(h.risk).filter(([k]) => h.benchmark?.status === 'ok' || !COMPARED.includes(k)).map(([k, f]) => <Stat key={k} label={code('risk_metric', k)}><FigureValue name={k} f={f} /></Stat>)}</Stats>
                  : <p className="text-sm text-muted">{h.risk_reason === 'feature_not_in_plan' ? code('error', 'feature_not_in_plan', { feature: code('plan_feature', 'risk_metrics'), plan: code('plan', 'investor') }) : code('figure_reason', h.risk_reason)}</p>}
              </Card>
              {(h.drawdown?.length ?? 0) > 1 && <Card title={t('perf.drawdown')} note={t('perf.drawdown_note')}><LineChart height={180} label={t('perf.drawdown')} x={h.drawdown!.map((p) => at(p.day))} baseline={0} formatX={day} formatY={(v) => formatPercent(v, 1)} series={[{ name: t('perf.drawdown'), color: 'var(--down)', points: h.drawdown!.map((p) => p.depth) }]} /></Card>}
              <div className="grid items-start gap-5 xl:grid-cols-[1fr_2fr]">
                <Card title={t('perf.periods')}>
                  <Table caption={t('perf.periods')} rows={h.periods ?? []} id={(p) => p.period} columns={[{ head: t('perf.period'), cell: (p) => code('period', p.period) }, { head: t('perf.twr'), end: true, cell: (p) => <FigureValue f={p.twr} signed /> }, { head: t('perf.gain'), end: true, cell: (p) => <Pnl value={p.gain} currency={h.currency} /> }]} />
                </Card>
                {(h.monthly?.length ?? 0) > 0 && <Card title={t('perf.months')} note={t('perf.months_note')}><Months rows={h.monthly!} /></Card>}
              </div>
              <p className="prose-w text-xs text-muted">{t('perf.method', { version: h.method })}</p>
            </>
          )
        }}
      </Load>
    </>
  )
}
