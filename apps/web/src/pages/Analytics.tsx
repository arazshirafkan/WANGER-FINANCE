import { useSearchParams } from 'react-router'
import { useApi } from '@/api/client'
import type { Portfolio, Wealth } from '@/api/types'
import { useSignedIn } from '@/App'
import { useT } from '@/i18n'
import { Card, Empty, Field, LinkButton, Load, Page, Select, Tabs } from '@/ui'
import { asOptions, CURRENCIES } from './shared'
import { Allocation, AnalysisView } from './portfolios/Analysis'
import { MissingPrices } from './portfolios/List'
import { PerformanceView } from './portfolios/Performance'

function WealthAllocation({ currency }: { currency: string }) {
  const { t } = useT()
  const q = useApi<Wealth>(`/wealth?currency=${currency}`)
  return <Load q={q}>{(w) => <><MissingPrices list={w.missing} /><Card title={t('alloc.title')} note={t('alloc.note')}><Allocation allocation={w.allocation} currency={w.currency} /></Card></>}</Load>
}

/** The analytics of a portfolio page, plus the same for all portfolios as one. */
export function Analytics() {
  const { t, code } = useT()
  const base = useSignedIn().user.base_currency
  const [params, setParams] = useSearchParams()
  const list = useApi<Portfolio[]>('/portfolios')
  const scope = params.get('p') ?? ''
  const portfolio = list.data?.find((p) => p.id === scope)
  const currency = params.get('currency') ?? base
  const tabs = portfolio ? (['performance', 'allocation', 'risk'] as const) : (['performance', 'allocation'] as const)
  const tab = tabs.find((x) => x === params.get('tab')) ?? 'performance'
  const set = (k: string, v: string) => setParams((p) => { p.set(k, v); return p }, { replace: true })
  return (
    <Page title={t('nav.analytics')} intro={t('analytics.intro')}>
      <Load q={list} empty={<Empty title={t('portfolio.none')} action={<LinkButton to="/portfolios">{t('nav.portfolio')}</LinkButton>}>{t('portfolio.none_body')}</Empty>}>
        {(rows) => (
          <>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Field label={t('scope.portfolio')}><Select value={portfolio?.id ?? ''} onChange={(v) => set('p', v)} options={[['', t('analytics.all')], ...rows.map((p) => [p.id, p.name] as const)]} /></Field>
              {!portfolio && <Field label={t('common.currency')}><Select value={currency} onChange={(v) => set('currency', v)} options={asOptions([...new Set([currency, ...CURRENCIES])])} /></Field>}
            </div>
            <Tabs label={t('nav.analytics')} value={tab} onChange={(x) => set('tab', x)} tabs={tabs.map((x) => [x, code('portfolio_tab', x)] as const)} />
            {tab === 'performance' ? <PerformanceView key={portfolio?.id ?? 'all'} path={portfolio ? `/portfolios/${portfolio.id}/performance` : '/wealth/performance'} benchmarkId={portfolio?.benchmark_id} params={portfolio ? undefined : { currency }} />
              : portfolio ? <AnalysisView portfolioId={portfolio.id} part={tab as 'allocation' | 'risk'} /> : <WealthAllocation currency={currency} />}
          </>
        )}
      </Load>
    </Page>
  )
}
