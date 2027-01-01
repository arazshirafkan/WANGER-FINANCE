import { useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { useApi } from '@/api/client'
import type { Portfolio } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, Dialog, Empty, Load, N, Notice, Page, Pnl, Stat, Stats, Table, Tabs } from '@/ui'
import { Freshness, TextLink } from '../shared'
import { AnalysisView } from './Analysis'
import { ExportForm } from './Export'
import { MissingPrices } from './List'
import { PerformanceView } from './Performance'
import { Rebalance } from './Rebalance'
import { PortfolioSettings, RecordsView } from './Records'
import { LotsView, TransactionForm, Transactions } from './Transactions'

const TABS = ['holdings', 'transactions', 'performance', 'allocation', 'risk', 'lots', 'rebalance', 'records', 'settings'] as const
type Tab = (typeof TABS)[number]

function Holdings({ p, onAdd }: { p: Portfolio; onAdd: () => void }) {
  const { t, code } = useT()
  const date = useDate()
  const foreign = p.holdings.some((h) => h.quote_currency !== p.currency)
  return (
    <Card title={t('portfolio.holdings')} note={foreign ? t('portfolio.fx_note', { currency: p.currency }) : undefined}>
      {p.holdings.length === 0 ? <Empty title={t('portfolio.no_holdings')} action={p.status === 'active' && <Button onClick={onAdd}>{t('tx.add')}</Button>}>{t('tx.none_body')}</Empty> : (
        <Table caption={t('portfolio.holdings')} rows={p.holdings} id={(h) => h.instrument_id} columns={[
          { head: t('common.instrument'), cell: (h) => <><TextLink to={`/market?i=${h.instrument_id}`}>{h.symbol}</TextLink><span className="block text-xs text-muted">{h.name}</span></> },
          { head: t('common.quantity'), end: true, cell: (h) => <N>{formatNumber(h.quantity)}</N> },
          { head: t('portfolio.average'), end: true, cell: (h) => <N>{formatPrice(h.average_price)}</N> },
          { head: t('common.price'), end: true, cell: (h) => h.price === null ? <Badge tone="warn">{t('common.price_missing')}</Badge> : <span title={h.price_at ? `${code('fact_source', h.price_source)} · ${date(h.price_at)}` : undefined}><N>{formatPrice(h.price)}</N> <span className="text-xs text-muted">{h.quote_currency}</span><span className="block"><Freshness value={h.freshness} /></span></span> },
          { head: t('common.value'), end: true, cell: (h) => <N>{formatMoney(h.market_value, p.currency)}</N> },
          { head: t('portfolio.weight'), end: true, cell: (h) => <N>{formatPercent(h.weight, 1)}</N> },
          { head: t('common.unrealised'), end: true, cell: (h) => <><Pnl value={h.unrealised_pnl} currency={p.currency} />{h.fx_effect !== null && h.quote_currency !== p.currency && <span className="block text-xs text-muted">{t('portfolio.fx_part', { value: formatMoney(h.fx_effect, p.currency, true) })}</span>}</> },
          { head: t('portfolio.income'), end: true, cell: (h) => <N>{Number(h.income) ? formatMoney(h.income, p.currency) : '—'}</N> },
        ]} />
      )}
    </Card>
  )
}

export function PortfolioPage() {
  const { id } = useParams()
  const { t, code } = useT()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const [exporting, setExporting] = useState(false)
  const q = useApi<Portfolio>(`/portfolios/${id}`)
  const tab: Tab = TABS.find((x) => x === params.get('tab')) ?? 'holdings'
  return (
    <Load q={q}>
      {(p) => (
        <Page title={p.name} intro={p.description || undefined} actions={<><Button variant="secondary" onClick={() => setExporting(true)}>{t('exports.download')}</Button>{p.status === 'active' && <Button onClick={() => setAdding(true)}>{t('tx.add')}</Button>}</>}>
          {p.status === 'archived' && <Notice>{t('portfolio.archived_note')}</Notice>}
          <MissingPrices list={p.missing} />
          <Card>
            <Stats>
              <Stat label={t('common.value')}><N>{formatMoney(p.value, p.currency)}</N></Stat>
              <Stat label={t('portfolio.total_result')} note={t('portfolio.total_note')}><Pnl value={p.total_pnl} currency={p.currency} /></Stat>
              <Stat label={t('common.unrealised')}><Pnl value={p.unrealised_pnl} currency={p.currency} /></Stat>
              <Stat label={t('portfolio.realised')}><Pnl value={p.realised_pnl} currency={p.currency} /></Stat>
              <Stat label={t('portfolio.income')}><N>{formatMoney(p.income, p.currency)}</N></Stat>
              <Stat label={t('portfolio.costs')} note={t('portfolio.costs_note')}><N>{formatMoney(p.costs, p.currency)}</N></Stat>
              {p.track_cash && <Stat label={t('portfolio.cash')}><N>{formatMoney(p.cash, p.currency)}</N></Stat>}
              <Stat label={t('portfolio.contributed')}><N>{formatMoney(p.contributed, p.currency)}</N></Stat>
            </Stats>
          </Card>
          <Tabs label={p.name} value={tab} onChange={(x) => setParams({ tab: x }, { replace: true })} tabs={TABS.map((x) => [x, code('portfolio_tab', x)] as const)} />
          {tab === 'holdings' && <Holdings p={p} onAdd={() => setAdding(true)} />}
          {tab === 'transactions' && <Transactions portfolio={p} />}
          {tab === 'performance' && <PerformanceView path={`/portfolios/${p.id}/performance`} benchmarkId={p.benchmark_id} />}
          {(tab === 'allocation' || tab === 'risk') && <AnalysisView portfolioId={p.id} part={tab} />}
          {tab === 'lots' && <LotsView portfolio={p} />}
          {tab === 'rebalance' && (p.holdings.length ? <Rebalance portfolio={p} /> : <Empty title={t('portfolio.no_holdings')} />)}
          {tab === 'records' && <RecordsView portfolio={p} />}
          {tab === 'settings' && <PortfolioSettings key={p.id} portfolio={p} />}
          <Dialog wide title={t('tx.add')} open={adding} onClose={() => setAdding(false)}><TransactionForm portfolio={p} onDone={() => setAdding(false)} /></Dialog>
          <Dialog title={t('exports.title')} open={exporting} onClose={() => setExporting(false)}><ExportForm portfolioId={p.id} /></Dialog>
        </Page>
      )}
    </Load>
  )
}
