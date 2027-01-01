import { useState } from 'react'
import { useSearchParams } from 'react-router'
import type { Instrument } from '@/api/types'
import { useT } from '@/i18n'
import { Badge, Button, Card, Empty, Field, Input, LinkButton, Load, N, Page, Pager, Select, Table } from '@/ui'
import { CustomInstrument, Favourite } from './Market'
import { asOptions, TextLink, useInstruments } from './shared'

const match = (i: Instrument, q: string) => [i.symbol, i.name, i.exchange_name, i.industry ?? '', ...Object.values(i.identifiers)].some((x) => x.toLowerCase().includes(q))
const values = (list: Instrument[], k: 'asset_class' | 'country' | 'quote_currency' | 'sector') => [...new Set(list.map((i) => i[k]).filter((x): x is string => !!x))].sort()

/** Every instrument the product knows, findable by name, symbol or identifier. */
export function Discover() {
  const { t, code } = useT()
  const [params, setParams] = useSearchParams()
  const { list, q } = useInstruments()
  const [adding, setAdding] = useState(false)
  const [offset, setOffset] = useState(0)
  const get = (k: string) => params.get(k) ?? ''
  const set = (k: string) => (v: string) => { setOffset(0); setParams((p) => { if (v) p.set(k, v); else p.delete(k); return p }, { replace: true }) }
  const text = get('q').trim().toLowerCase()
  const rows = list.filter((i) => (!text || match(i, text)) && (!get('class') || i.asset_class === get('class')) && (!get('country') || i.country === get('country')) && (!get('currency') || i.quote_currency === get('currency')) && (!get('sector') || i.sector === get('sector')) && (!get('data') || !!i.source_id))
  const all: [string, string] = ['', t('common.all')]
  return (
    <Page title={t('nav.discover')} intro={t('discover.intro')} actions={<><LinkButton to="/scanner" variant="secondary">{t('nav.scanner')}</LinkButton><Button onClick={() => setAdding(true)}>{t('market.add')}</Button></>}>
      <Card>
        <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <Field label={t('discover.search')} hint={t('discover.search_hint')} className="sm:col-span-2"><Input type="search" value={get('q')} onChange={(e) => set('q')(e.target.value)} /></Field>
          <Field label={t('common.type')}><Select value={get('class')} onChange={set('class')} options={[all, ...values(list, 'asset_class').map((x) => [x, code('asset', x)] as const)]} /></Field>
          <Field label={t('discover.country')}><Select value={get('country')} onChange={set('country')} options={[all, ...asOptions(values(list, 'country'))]} /></Field>
          <Field label={t('common.currency')}><Select value={get('currency')} onChange={set('currency')} options={[all, ...asOptions(values(list, 'quote_currency'))]} /></Field>
          <Field label={t('discover.sector')}><Select value={get('sector')} onChange={set('sector')} options={[all, ...values(list, 'sector').map((x) => [x, code('sector', x)] as const)]} /></Field>
        </div>
        <Load q={q} empty={rows.length === 0 && <Empty title={t('discover.none')}>{t('discover.none_body')}</Empty>}>
          {() => (
            <>
              <p role="status" className="mb-2 text-sm text-muted">{t('discover.count', { n: rows.length })}</p>
              <Table caption={t('nav.discover')} rows={rows.slice(offset, offset + 50)} id={(i) => i.id} columns={[
                { head: t('common.instrument'), cell: (i) => <span className="flex items-center gap-1"><Favourite id={i.id} symbol={i.symbol} /><span><TextLink to={`/market?i=${i.id}`}>{i.symbol}</TextLink><span className="block text-xs text-muted">{i.name}</span></span></span> },
                { head: t('common.type'), cell: (i) => <>{code('asset', i.asset_class)}{i.is_custom && <> <Badge>{t('discover.own')}</Badge></>}</> },
                { head: t('market.exchange'), cell: (i) => i.exchange_name },
                { head: t('common.currency'), cell: (i) => <N>{i.quote_currency}</N> },
                { head: t('discover.country'), cell: (i) => i.country ?? '—' },
                { head: t('discover.sector'), cell: (i) => (i.sector ? code('sector', i.sector) : '—') },
                { head: t('discover.prices'), cell: (i) => (i.source_id ? code('fact_source', i.source_id) : <Badge>{t('discover.no_prices')}</Badge>) },
              ]} />
              <Pager total={rows.length} limit={50} offset={offset} onChange={setOffset} />
            </>
          )}
        </Load>
      </Card>
      <CustomInstrument open={adding} onClose={() => setAdding(false)} />
    </Page>
  )
}
