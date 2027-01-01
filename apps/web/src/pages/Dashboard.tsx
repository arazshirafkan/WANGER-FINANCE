import { ArrowDown, ArrowUp, Eye, EyeOff, Maximize2, Plus, Trash2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { query, useApi, useSave, type S } from '@/api/client'
import type { History, Overview as Trading, Portfolio, PortfolioAnalysis, Watchlist, Wealth } from '@/api/types'
import { useSignedIn } from '@/App'
import { Bars } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, ConfirmButton, Dialog, Empty, ErrorNote, Field, IconButton, Input, LinkButton, Load, N, Notice, Page, Pnl, Select, Stat, Stats, Table, toast } from '@/ui'
import { useEventTime } from './Calendar'
import { RiskToday } from './Desk'
import { Movers } from './Markets'
import { Headlines } from './News'
import { useShareRows } from './portfolios/Analysis'
import { MissingPrices } from './portfolios/List'
import { FigureValue, GrowthChart, PERIODS, ValueChart } from './portfolios/Performance'
import { assetLink, Change, Spark } from './rows'
import { asOptions, CURRENCIES, Freshness, InstrumentSelect, TextLink } from './shared'

type Config = S['DashboardConfig']
type Widget = Config['widgets'][number]
type Kind = Widget['kind']
const KINDS: readonly Kind[] = ['summary', 'value_chart', 'performance', 'allocation', 'holdings', 'movers', 'portfolios', 'income', 'watchlist', 'markets', 'calendar', 'news', 'alerts', 'risk', 'paper', 'journal', 'ai']
const START: [Kind, number][] = [['summary', 3], ['value_chart', 2], ['allocation', 1], ['holdings', 2], ['performance', 1], ['watchlist', 2], ['calendar', 1], ['news', 2], ['alerts', 1]]
const standard = (): Config => ({ widgets: START.map(([kind, width]) => ({ id: kind, kind, width, hidden: false })), portfolio_id: null, currency: null, benchmark_id: null, period: '1y' })
const SPAN = { 1: 'lg:col-span-1', 2: 'lg:col-span-2', 3: 'lg:col-span-3' } as const

const scopePath = (c: Config) => (c.portfolio_id ? `/portfolios/${c.portfolio_id}` : `/wealth${query({ currency: c.currency })}`)
const historyPath = (c: Config) => `${c.portfolio_id ? `/portfolios/${c.portfolio_id}` : '/wealth'}/performance${query({ period: c.period, benchmark_id: c.benchmark_id, currency: c.portfolio_id ? null : c.currency })}`

type Scope = Wealth | Portfolio
const More = ({ to, children }: { to: string; children: ReactNode }) => <p className="mt-3 text-sm"><TextLink to={to}>{children}</TextLink></p>

function NoPortfolio() {
  const { t } = useT()
  return <Empty title={t('portfolio.none')} action={<LinkButton to="/portfolios">{t('portfolio.create')}</LinkButton>}>{t('portfolio.none_body')}</Empty>
}
const nothing = (d: Scope) => 'portfolios' in d && d.portfolios.length === 0 && <NoPortfolio />

function Summary({ c }: { c: Config }) {
  const { t } = useT()
  const q = useApi<Scope>(scopePath(c), { refetchInterval: 60_000 })
  return (
    <Load q={q} empty={nothing}>
      {(d) => (
        <div className="grid gap-3">
          <Stats>
            <Stat label={t('common.value')}><N>{formatMoney(d.value, d.currency)}</N></Stat>
            <Stat label={t('portfolio.total_result')}><Pnl value={d.total_pnl} currency={d.currency} /></Stat>
            <Stat label={t('common.unrealised')}><Pnl value={d.unrealised_pnl} currency={d.currency} /></Stat>
            <Stat label={t('portfolio.realised')}><Pnl value={d.realised_pnl} currency={d.currency} /></Stat>
            <Stat label={t('portfolio.income')}><N>{formatMoney(d.income, d.currency)}</N></Stat>
            <Stat label={t('portfolio.cash')}><N>{formatMoney(d.cash, d.currency)}</N></Stat>
          </Stats>
          <MissingPrices list={d.missing} />
        </div>
      )}
    </Load>
  )
}

const noHistory = (text: string) => (h: History) => h.status !== 'ok' && <p className="text-sm text-muted">{text}</p>

function ValueWidget({ c }: { c: Config }) {
  const { t } = useT()
  return <Load q={useApi<History>(historyPath(c))} empty={noHistory(t('perf.none'))}>{(h) => <><ValueChart h={h} height={220} />{h.missing.length > 0 && <p className="mt-2 text-xs text-muted">{t('perf.missing', { list: h.missing.join(', ') })}</p>}</>}</Load>
}

function PerformanceWidget({ c }: { c: Config }) {
  const { t } = useT()
  return (
    <Load q={useApi<History>(historyPath(c))} empty={noHistory(t('perf.none'))}>
      {(h) => (
        <div className="grid gap-3">
          <Stats><Stat label={t('perf.twr')}><FigureValue f={h.result!.twr} signed /></Stat><Stat label={t('perf.mwr')}><FigureValue f={h.result!.mwr_period} signed /></Stat>{h.benchmark?.status === 'ok' && <Stat label={t('perf.versus', { name: h.benchmark.symbol })}><Pnl value={h.benchmark.excess} text={formatPercent(h.benchmark.excess, 2, true)} /></Stat>}</Stats>
          <GrowthChart h={h} height={170} />
          <More to={c.portfolio_id ? `/analytics?p=${c.portfolio_id}` : '/analytics'}>{t('nav.analytics')}</More>
        </div>
      )}
    </Load>
  )
}

function AllocationWidget({ c }: { c: Config }) {
  const { t, code } = useT()
  const [group, setGroup] = useState('asset_class')
  const q = useApi<Wealth | PortfolioAnalysis>(c.portfolio_id ? `/portfolios/${c.portfolio_id}/analysis` : scopePath(c))
  const rows = useShareRows(q.data?.currency ?? '')
  return (
    <Load q={q} empty={(d) => !d.allocation.asset_class?.length && <p className="text-sm text-muted">{t('alloc.none')}</p>}>
      {(d) => <div className="grid gap-3"><Select aria-label={t('alloc.by')} value={group} onChange={setGroup} options={(['asset_class', 'currency', 'country', 'sector'] as const).map((g) => [g, code('alloc_group', g)] as const)} /><Bars label={code('alloc_group', group)} rows={rows(group, d.allocation[group] ?? []).slice(0, 8)} /></div>}
    </Load>
  )
}

interface Line { id: string; symbol: string; name: string; value: string | null; weight: string | null; pnl: string | null; share: number | null; freshness: string }
const lines = (d: Scope): Line[] => ('portfolios' in d
  ? d.holdings.map((h) => ({ id: h.instrument_id, symbol: h.symbol, name: h.name, value: h.value, weight: h.weight, pnl: h.pnl, share: h.pnl_share === null ? null : Number(h.pnl_share), freshness: h.freshness }))
  : d.holdings.map((h) => ({ id: h.instrument_id, symbol: h.symbol, name: h.name, value: h.market_value, weight: h.weight, pnl: h.unrealised_pnl, share: h.unrealised_pnl !== null && Number(h.cost) > 0 ? Number(h.unrealised_pnl) / Number(h.cost) : null, freshness: h.freshness })))
  .sort((a, b) => Number(b.value ?? 0) - Number(a.value ?? 0))

function HoldingsWidget({ c }: { c: Config }) {
  const { t } = useT()
  return (
    <Load q={useApi<Scope>(scopePath(c))} empty={(d) => nothing(d) || (d.holdings.length === 0 && <p className="text-sm text-muted">{t('portfolio.no_holdings')}</p>)}>
      {(d) => <Table caption={t('portfolio.holdings')} rows={lines(d).slice(0, 10)} id={(h) => h.id} columns={[
        { head: t('common.instrument'), cell: (h) => <><TextLink to={assetLink({ instrument_id: h.id })}>{h.symbol}</TextLink> <Freshness value={h.freshness} /></> },
        { head: t('common.value'), end: true, cell: (h) => (h.value === null ? <Badge tone="warn">{t('common.price_missing')}</Badge> : <N>{formatMoney(h.value, d.currency)}</N>) },
        { head: t('portfolio.weight'), end: true, cell: (h) => <N>{formatPercent(h.weight, 1)}</N> },
        { head: t('common.unrealised'), end: true, cell: (h) => <Pnl value={h.pnl} currency={d.currency} /> },
      ]} />}
    </Load>
  )
}

function MoversWidget({ c }: { c: Config }) {
  const { t } = useT()
  return (
    <Load q={useApi<Scope>(scopePath(c))}>
      {(d) => {
        const rows = lines(d).filter((h) => h.share !== null).sort((a, b) => b.share! - a.share!)
        const shown = rows.length > 6 ? [...rows.slice(0, 3), ...rows.slice(-3)] : rows
        return shown.length === 0 ? <p className="text-sm text-muted">{t('portfolio.no_holdings')}</p> : <><p className="mb-2 text-xs text-muted">{t('dash.movers_note')}</p><Bars signed label={t('widget.movers')} rows={shown.map((h) => ({ key: h.id, label: h.symbol, value: h.share!, text: formatPercent(h.share, 1, true), note: formatMoney(h.pnl, d.currency, true) }))} /></>
      }}
    </Load>
  )
}

function PortfoliosWidget({ c }: { c: Config }) {
  const { t } = useT()
  return (
    <Load q={useApi<Wealth>(`/wealth${query({ currency: c.currency })}`)} empty={nothing}>
      {(d) => <Table caption={t('portfolio.all')} rows={d.portfolios} id={(p) => p.id} columns={[
        { head: t('common.name'), cell: (p) => <TextLink to={`/portfolios/${p.id}`}>{p.name}</TextLink> },
        { head: t('common.value'), end: true, cell: (p) => (p.complete ? <N>{formatMoney(p.value, p.currency)}</N> : <Badge tone="warn">{t('common.price_missing')}</Badge>) },
        { head: t('portfolio.today'), end: true, cell: (p) => (p.day_return?.value == null ? '—' : <Pnl value={p.day_return.value} text={formatPercent(p.day_return.value, 2, true)} />) },
        { head: t('portfolio.total_result'), end: true, cell: (p) => <Pnl value={p.total_pnl} currency={p.currency} /> },
      ]} />}
    </Load>
  )
}

function IncomeWidget({ c }: { c: Config }) {
  const { t } = useT()
  const one = useApi<PortfolioAnalysis>(c.portfolio_id ? `/portfolios/${c.portfolio_id}/analysis` : null)
  const all = useApi<Wealth>(c.portfolio_id ? null : scopePath(c))
  if (!c.portfolio_id) return <Load q={all}>{(d) => <><Stat label={t('income.total')}><N>{formatMoney(d.income, d.currency)}</N></Stat><p className="mt-2 text-xs text-muted">{t('dash.income_pick')}</p></>}</Load>
  return <Load q={one}>{(d) => (d.income.months.length === 0 ? <p className="text-sm text-muted">{t('income.none')}</p> : <Bars signed label={t('income.by_month')} rows={d.income.months.slice(-6).map((m) => ({ key: m.month, label: m.month, value: Number(m.amount), text: formatMoney(m.amount, d.income.currency) }))} />)}</Load>
}

function WatchlistWidget() {
  const { t } = useT()
  const q = useApi<Watchlist[]>('/watchlists', { refetchInterval: 60_000 })
  const list = q.data?.find((w) => w.items.length)
  return (
    <Load q={q} empty={!list && <p className="text-sm text-muted">{t('watch.none_body')} <TextLink to="/watchlists">{t('nav.watchlists')}</TextLink></p>}>
      {() => list ? (
        <Table caption={t('nav.watchlists')} rows={list.items.slice(0, 8)} id={(r) => r.instrument_id} columns={[
          { head: t('common.instrument'), cell: (r) => <TextLink to={assetLink(r)}>{r.symbol}</TextLink> },
          { head: t('common.price'), end: true, cell: (r) => <><N>{formatPrice(r.snapshot?.price)}</N> <Freshness value={r.snapshot?.freshness} /></> },
          { head: t('scan.change'), end: true, cell: (r) => <Change value={r.snapshot?.change} /> },
          { head: t('scan.last_30'), cell: (r) => <Spark points={r.snapshot?.spark ?? []} /> },
        ]} />
      ) : <p className="text-sm text-muted">{t('watch.none_body')} <TextLink to="/watchlists">{t('nav.watchlists')}</TextLink></p>}
    </Load>
  )
}

function CalendarWidget() {
  const { t, code } = useT()
  const when = useEventTime()
  const [start] = useState(() => new Date().toISOString().slice(0, 10))
  return (
    <Load q={useApi<S['backend__modules__economic_calendar__router__EventOut'][]>(`/calendar?start=${start}`)} empty={<p className="text-sm text-muted">{t('events.none')}</p>}>
      {(rows) => <><ul className="divide-y divide-line text-sm">{rows.filter((e) => e.category !== 'speech').slice(0, 7).map((e) => <li key={e.id} className="py-2"><span className="font-medium" dir="auto" lang="en">{e.name}</span><span className="block text-xs text-muted">{when(e)} · {code('event_category', e.category)} · {e.currency}</span></li>)}</ul><More to="/calendar">{t('nav.calendar')}</More></>}
    </Load>
  )
}

function NewsWidget() {
  const { t } = useT()
  return <Load q={useApi<S['Page_NewsOut_']>('/news?limit=6')} empty={(d) => d.total === 0 && <p className="text-sm text-muted">{t('news.none')}</p>}>{(d) => <><Headlines rows={d.items} /><More to="/news">{t('nav.news')}</More></>}</Load>
}

function AlertsWidget() {
  const { t } = useT()
  const date = useDate()
  const active = useApi<S['AlertOut'][]>('/alerts')
  const limits = useApi<S['PortfolioAlertOut'][]>('/portfolio-alerts')
  const n = (active.data?.filter((a) => a.status === 'active').length ?? 0) + (limits.data?.filter((a) => a.status === 'active').length ?? 0)
  return (
    <Load q={useApi<S['Page_EventOut_']>('/alerts/events?limit=5')}>
      {(d) => <><p className="text-sm">{t('dash.alerts_active', { n })}</p>{d.items.length === 0 ? <p className="mt-2 text-sm text-muted">{t('alerts.no_history')}</p> : <ul className="mt-2 divide-y divide-line text-sm">{d.items.map((e) => <li key={e.id} className="py-2">{e.name}<span className="block text-xs text-muted">{e.symbol} · <N>{formatPrice(e.price)}</N> · {date(e.created_at)}</span></li>)}</ul>}<More to="/alerts">{t('nav.alerts')}</More></>}
    </Load>
  )
}

function TradingWidget({ part }: { part: 'risk' | 'paper' | 'journal' }) {
  const { t } = useT()
  const date = useDate()
  return (
    <Load q={useApi<Trading>('/overview')}>
      {(d) => part === 'risk' ? (d.risk.configured ? <RiskToday s={d.risk} /> : <Empty title={t('risk.no_profile')} action={<LinkButton to="/risk" variant="secondary">{t('risk.create_profile')}</LinkButton>}>{t('risk.no_profile_body')}</Empty>)
        : part === 'paper' ? (d.paper_accounts.length === 0 ? <Empty title={t('overview.no_accounts')} action={<LinkButton to="/paper" variant="secondary">{t('paper.create')}</LinkButton>} /> : (
          <><p className="mb-2"><Badge tone="info">{t('app.paper_only')}</Badge></p><Table caption={t('nav.paper')} rows={d.paper_accounts} id={(a) => a.id} columns={[{ head: t('common.name'), cell: (a) => <TextLink to={`/paper?account=${a.id}`}>{a.name}</TextLink> }, { head: t('common.value'), end: true, cell: (a) => <N>{formatMoney(a.equity, a.currency)}</N> }, { head: t('common.unrealised'), end: true, cell: (a) => <Pnl value={a.unrealised_pnl} currency={a.currency} /> }]} /></>
        )) : d.trades.length === 0 ? <p className="text-sm text-muted">{t('journal.none_body')}</p> : <Table caption={t('nav.journal')} rows={d.trades} id={(x) => x.id} columns={[{ head: t('common.instrument'), cell: (x) => <TextLink to={`/journal/${x.id}`}>{x.symbol}</TextLink> }, { head: t('tx.when'), cell: (x) => date(x.opened_at, false) }, { head: t('common.net_pnl'), end: true, cell: (x) => <Pnl value={x.net_pnl} currency={x.quote_currency} /> }]} />}
    </Load>
  )
}

function AiWidget() {
  const { t, code } = useT()
  return <><p className="text-sm text-muted">{t('dash.ai_note')}</p><ul className="mt-2 grid gap-1.5 text-sm">{(['portfolio_review', 'market_research', 'macro_overview', 'risk_explanation'] as const).map((w) => <li key={w}><TextLink to={`/research?w=${w}`}>{code('workflow', w)}</TextLink></li>)}</ul></>
}

function Content({ kind, c }: { kind: Kind; c: Config }) {
  switch (kind) {
    case 'summary': return <Summary c={c} />
    case 'value_chart': return <ValueWidget c={c} />
    case 'performance': return <PerformanceWidget c={c} />
    case 'allocation': return <AllocationWidget c={c} />
    case 'holdings': return <HoldingsWidget c={c} />
    case 'movers': return <MoversWidget c={c} />
    case 'portfolios': return <PortfoliosWidget c={c} />
    case 'income': return <IncomeWidget c={c} />
    case 'watchlist': return <WatchlistWidget />
    case 'calendar': return <CalendarWidget />
    case 'news': return <NewsWidget />
    case 'alerts': return <AlertsWidget />
    case 'ai': return <AiWidget />
    default: return <TradingWidget part={kind as 'risk' | 'paper' | 'journal'} />
  }
}

function Board({ saved, others }: { saved?: S['DashboardOut']; others: number }) {
  const { t, code } = useT()
  const [, setParams] = useSearchParams()
  const user = useSignedIn().user
  const portfolios = useApi<Portfolio[]>('/portfolios')
  const origin = saved?.config ?? standard()
  const [c, setC] = useState<Config>(origin)
  const [editing, setEditing] = useState(false)
  const [naming, setNaming] = useState<{ name: string; copy: boolean } | null>(null)
  const save = useSave<S['DashboardOut']>(['/dashboards', '/me/entitlements'], (d) => { toast(t('dash.saved')); setNaming(null); setEditing(false); setParams({ d: d.id }, { replace: true }) })
  const remove = useSave(['/dashboards', '/me/entitlements'], () => setParams({}, { replace: true }))
  const dirty = JSON.stringify(c) !== JSON.stringify(origin)
  const widgets = (ws: Widget[]) => setC({ ...c, widgets: ws })
  const change = (i: number, p: Partial<Widget>) => widgets(c.widgets.map((w, j) => (j === i ? { ...w, ...p } : w)))
  const move = (i: number, by: number) => { const next = [...c.widgets]; [next[i], next[i + by]] = [next[i + by]!, next[i]!]; widgets(next) }
  const add = (kind: string) => {
    if (!kind) return
    let n = 1
    while (c.widgets.some((w) => w.id === `${kind}-${n}`)) n++
    widgets([...c.widgets, { id: c.widgets.some((w) => w.id === kind) ? `${kind}-${n}` : kind, kind: kind as Kind, width: 1, hidden: false }])
  }
  const store = () => (saved ? save.mutate({ method: 'PUT', path: `/dashboards/${saved.id}`, body: { name: saved.name, config: c } }) : save.mutate({ path: '/dashboards', body: { name: t('dash.main'), config: c } }))
  const shown = c.widgets.map((w, i) => ({ w, i })).filter(({ w }) => editing || !w.hidden)
  return (
    <>
      <div className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-[repeat(4,minmax(0,1fr))_auto]">
        <Field label={t('scope.portfolio')}><Select value={c.portfolio_id ?? ''} onChange={(v) => setC({ ...c, portfolio_id: v || null })} options={[['', t('analytics.all')], ...(portfolios.data ?? []).map((p) => [p.id, p.name] as const)]} /></Field>
        <Field label={t('perf.period')}><Select value={c.period} onChange={(v) => setC({ ...c, period: v as Config['period'] })} options={PERIODS.map((p) => [p, code('period', p)] as const)} /></Field>
        <Field label={t('dash.currency')}><Select disabled={!!c.portfolio_id} value={c.portfolio_id ? (portfolios.data?.find((p) => p.id === c.portfolio_id)?.currency ?? '') : (c.currency ?? user.base_currency)} onChange={(v) => setC({ ...c, currency: v === user.base_currency ? null : (v as Config['currency']) })} options={asOptions([...new Set([user.base_currency, ...CURRENCIES, ...(portfolios.data ?? []).map((p) => p.currency)])])} /></Field>
        <InstrumentSelect label={t('perf.benchmark')} optional={t('perf.no_benchmark')} value={c.benchmark_id ?? ''} onChange={(v) => setC({ ...c, benchmark_id: v || null })} only={(i) => !!i.source_id} />
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" aria-pressed={editing} onClick={() => setEditing(!editing)}>{t(editing ? 'dash.done' : 'dash.arrange')}</Button>
          {dirty && <Button busy={save.isPending} onClick={store}>{t('dash.save')}</Button>}
        </div>
      </div>
      {!naming && <ErrorNote error={save.error ?? remove.error} />}
      {editing && (
        <Card title={t('dash.arrange')} note={t('dash.arrange_note')}>
          <div className="flex flex-wrap items-end gap-3">
            <Field label={t('dash.add_widget')} className="w-64"><Select value="" onChange={add} disabled={c.widgets.length >= 30} options={[['', t('common.choose')], ...KINDS.map((k) => [k, code('widget', k)] as const)]} /></Field>
            <Button variant="secondary" onClick={() => setC({ ...c, widgets: standard().widgets })}>{t('dash.reset')}</Button>
            {dirty && <Button variant="secondary" onClick={() => setC(origin)}>{t('dash.discard')}</Button>}
            {saved && <Button variant="secondary" onClick={() => setNaming({ name: saved.name, copy: false })}>{t('watch.rename')}</Button>}
            <Button variant="secondary" onClick={() => setNaming({ name: '', copy: true })}><Plus size={16} aria-hidden />{t('dash.new')}</Button>
            {saved && <ConfirmButton label={t('dash.delete')} title={t('dash.delete_title')} body={saved.name} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/dashboards/${saved.id}` })} />}
          </div>
          {others === 0 && !saved && <p className="mt-2 text-xs text-muted">{t('dash.unsaved')}</p>}
        </Card>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-3">
        {shown.map(({ w, i }) => {
          const title = code('widget', w.kind)
          const tools = editing && (
            <span className="flex flex-wrap">
              <IconButton label={t('dash.up', { name: title })} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={16} /></IconButton>
              <IconButton label={t('dash.down', { name: title })} disabled={i === c.widgets.length - 1} onClick={() => move(i, 1)}><ArrowDown size={16} /></IconButton>
              <IconButton label={t('dash.width', { name: title, n: w.width ?? 1 })} onClick={() => change(i, { width: ((w.width ?? 1) % 3) + 1 })}><Maximize2 size={16} /></IconButton>
              <IconButton label={t(w.hidden ? 'dash.show' : 'dash.hide', { name: title })} onClick={() => change(i, { hidden: !w.hidden })}>{w.hidden ? <Eye size={16} /> : <EyeOff size={16} />}</IconButton>
              <IconButton label={t('dash.remove', { name: title })} disabled={c.widgets.length === 1} onClick={() => widgets(c.widgets.filter((_, j) => j !== i))}><Trash2 size={16} /></IconButton>
            </span>
          )
          const span = SPAN[(w.width ?? 1) as 1]
          if (w.kind === 'markets' && !editing) return <div key={w.id} className={`grid gap-5 ${span}`}><Movers title={t('markets.gainers')} sort="change" descending /><Movers title={t('markets.losers')} sort="change" descending={false} /></div>
          return <Card key={w.id} title={title} actions={tools} className={span}>{w.hidden ? <p className="text-sm text-muted">{t('dash.hidden')}</p> : w.kind === 'markets' ? <p className="text-sm text-muted">{t('dash.markets_note')}</p> : <Content kind={w.kind} c={c} />}</Card>
        })}
      </div>
      {shown.length === 0 && <Notice>{t('dash.all_hidden')}</Notice>}
      <Dialog title={naming?.copy ? t('dash.new') : t('watch.rename')} open={naming !== null} onClose={() => setNaming(null)}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (naming!.copy) save.mutate({ path: '/dashboards', body: { name: naming!.name, config: c } }); else save.mutate({ method: 'PUT', path: `/dashboards/${saved!.id}`, body: { name: naming!.name, config: c } }) }}>
          <Field label={t('common.name')} hint={naming?.copy ? t('dash.copy_note') : undefined}><Input required data-autofocus maxLength={80} value={naming?.name ?? ''} onChange={(e) => setNaming({ ...naming!, name: e.target.value })} /></Field>
          <ErrorNote error={save.error} />
          <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
        </form>
      </Dialog>
    </>
  )
}

export function Dashboard() {
  const { t } = useT()
  const [params, setParams] = useSearchParams()
  const q = useApi<S['DashboardOut'][]>('/dashboards')
  return (
    <Page title={t('nav.overview')} intro={t('dash.intro')} actions={<LinkButton to="/desk" variant="secondary">{t('nav.desk')}</LinkButton>}>
      <Load q={q}>
        {(list) => {
          const saved = list.find((d) => d.id === params.get('d')) ?? list[0]
          return (
            <>
              {list.length > 1 && <nav aria-label={t('dash.boards')} className="flex flex-wrap gap-2 text-sm">{list.map((d) => <Link key={d.id} to={`/?d=${d.id}`} onClick={(e) => { e.preventDefault(); setParams({ d: d.id }) }} aria-current={d.id === saved?.id ? 'page' : undefined} className={`inline-flex min-h-10 items-center rounded-md border px-3 ${d.id === saved?.id ? 'border-brass bg-raised font-semibold' : 'border-line hover:bg-raised'}`}>{d.name}</Link>)}</nav>}
              <Board key={saved ? `${saved.id}/${saved.updated_at}` : 'new'} saved={saved} others={list.length} />
            </>
          )
        }}
      </Load>
    </Page>
  )
}
