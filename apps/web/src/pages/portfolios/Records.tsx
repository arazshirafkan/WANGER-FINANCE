import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Portfolio } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, Check, ConfirmButton, ErrorNote, Field, Input, Load, N, Notice, Num, Select, Table, toast } from '@/ui'
import { asOptions, CURRENCIES, InstrumentSelect, useInstruments } from '../shared'
import { useDay } from './Performance'

const KINDS = ['brokerage', 'retirement', 'wallet', 'bank', 'other'] as const

interface Finding { code: string; ok: boolean; [k: string]: unknown }

function Checks({ portfolio }: { portfolio: Portfolio }) {
  const { t, code } = useT()
  const q = useApi<{ ok: boolean; transactions: number; checks: Finding[]; method: string }>(`/portfolios/${portfolio.id}/checks`)
  const text = (c: Finding) => code(c.ok ? 'ledger_ok' : 'ledger_check', c.code, { ...c, symbols: (c.symbols as string[] | undefined)?.join(', '), amount: formatMoney(c.amount as string, portfolio.currency), difference: formatMoney(c.difference as string, portfolio.currency), price: formatPrice(c.price as string), market_price: formatPrice(c.market_price as string) })
  return (
    <Card title={t('checks.title')} note={t('checks.note')}>
      <Load q={q}>
        {(d) => (
          <div className="grid gap-3">
            <Notice tone={d.ok ? 'good' : 'warn'}>{d.ok ? t('checks.good', { n: d.transactions }) : t('checks.bad', { n: d.checks.filter((c) => !c.ok).length })}</Notice>
            <ul className="grid gap-1.5 text-sm">{d.checks.map((c, i) => <li key={i} className="flex gap-2"><Badge tone={c.ok ? 'good' : 'warn'}>{c.ok ? '✓' : '!'}</Badge><span>{text(c)}</span></li>)}</ul>
          </div>
        )}
      </Load>
    </Card>
  )
}

interface Reconciled { account: string; currency: string; matches: boolean; holdings: { instrument_id: string; symbol: string; ledger: string; statement: string | null; difference: string | null; status: string }[]; cash: { ledger: string; statement: string; difference: string; status: string } | null }

/** The numbers of a broker statement, compared with the ledger. Changes nothing. */
function Statement({ portfolio }: { portfolio: Portfolio }) {
  const { t, code } = useT()
  const { byId } = useInstruments()
  const [account, setAccount] = useState(portfolio.accounts[0]!.id)
  const [cash, setCash] = useState('')
  const [held, setHeld] = useState<Record<string, string>>({})
  const [extra, setExtra] = useState('')
  const compare = useSave<Reconciled>([])
  const ids = [...new Set([...portfolio.holdings.map((h) => h.instrument_id), ...Object.keys(held)])]
  const r = compare.data
  return (
    <Card title={t('checks.statement')} note={t('checks.statement_note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); compare.mutate({ path: `/portfolios/${portfolio.id}/reconcile`, body: { account_id: account, cash: cash || null, holdings: Object.fromEntries(Object.entries(held).filter(([, v]) => v !== '')) } }) }}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {portfolio.accounts.length > 1 && <Field label={t('portfolio.account')}><Select value={account} onChange={(v) => { setAccount(v); compare.reset() }} options={portfolio.accounts.map((a) => [a.id, a.name] as const)} /></Field>}
          {portfolio.track_cash && <Field label={`${t('portfolio.cash')} (${portfolio.currency})`}><Num value={cash} onChange={setCash} /></Field>}
          {ids.map((i) => <Field key={i} label={byId.get(i)?.symbol ?? portfolio.holdings.find((h) => h.instrument_id === i)?.symbol ?? '—'}><Num placeholder={t('common.quantity')} value={held[i] ?? ''} onChange={(v) => setHeld({ ...held, [i]: v })} /></Field>)}
          <InstrumentSelect label={t('checks.also')} optional="—" value={extra} onChange={(v) => { if (v) setHeld({ ...held, [v]: held[v] ?? '' }); setExtra('') }} />
        </div>
        <ErrorNote error={compare.error} />
        <div><Button type="submit" variant="secondary" busy={compare.isPending}>{t('checks.compare')}</Button></div>
      </form>
      {r && (
        <div role="status" className="mt-4 grid gap-3 border-t border-line pt-4">
          <Notice tone={r.matches ? 'good' : 'warn'}>{t(r.matches ? 'checks.match' : 'checks.differ')}</Notice>
          <Table caption={t('checks.statement')} rows={[...r.holdings.map((h) => ({ ...h, unit: '' })), ...(r.cash ? [{ ...r.cash, instrument_id: 'cash', symbol: t('portfolio.cash'), unit: r.currency }] : [])]} id={(x) => x.instrument_id} columns={[
            { head: t('common.instrument'), cell: (x) => x.symbol }, { head: t('checks.ledger'), end: true, cell: (x) => <N>{x.unit ? formatMoney(x.ledger, x.unit) : formatNumber(x.ledger)}</N> },
            { head: t('checks.on_statement'), end: true, cell: (x) => <N>{x.unit ? formatMoney(x.statement, x.unit) : formatNumber(x.statement)}</N> }, { head: t('checks.difference'), end: true, cell: (x) => <N>{formatNumber(x.difference, { signDisplay: 'exceptZero' })}</N> },
            { head: t('common.status'), cell: (x) => <Badge tone={x.status === 'match' ? 'good' : 'warn'}>{code('reconcile', x.status)}</Badge> },
          ]} />
        </div>
      )}
    </Card>
  )
}

function ManualPrices({ portfolio }: { portfolio: Portfolio }) {
  const { t } = useT()
  const day = useDay()
  const date = useDate()
  const { byId } = useInstruments()
  const [f, setF] = useState({ instrument_id: '', day: new Date().toISOString().slice(0, 10), price: '' })
  const path = `/portfolios/${portfolio.id}/prices`
  const q = useApi<S['ManualPriceOut'][]>(path)
  const save = useSave(['/portfolios', '/wealth'], () => { setF({ ...f, price: '' }); toast(t('common.saved')) })
  const currency = byId.get(f.instrument_id)?.quote_currency
  return (
    <Card title={t('prices.title')} note={t('prices.note')}>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PUT', path, body: f }) }}>
        <div className="w-full sm:w-72"><InstrumentSelect value={f.instrument_id} onChange={(v) => setF({ ...f, instrument_id: v })} /></div>
        <Field label={t('prices.day')}><Input required type="date" value={f.day} onChange={(e) => setF({ ...f, day: e.target.value })} /></Field>
        <Field label={`${t('common.price')}${currency ? ` (${currency})` : ''}`} className="w-40"><Num required value={f.price} onChange={(price) => setF({ ...f, price })} /></Field>
        <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
      </form>
      <div className="mt-3 grid gap-3">
        <ErrorNote error={save.error} />
        <Load q={q} empty={<p className="text-sm text-muted">{t('prices.none')}</p>}>
          {(rows) => <Table caption={t('prices.title')} rows={rows} id={(r) => `${r.instrument_id}/${r.day}`} columns={[
            { head: t('common.instrument'), cell: (r) => byId.get(r.instrument_id)?.symbol ?? '—' }, { head: t('prices.day'), cell: (r) => day(r.day) }, { head: t('common.price'), end: true, cell: (r) => <N>{formatPrice(r.price)}</N> }, { head: t('prices.entered'), cell: (r) => date(r.entered_at) },
            { head: t('common.actions'), end: true, cell: (r) => <ConfirmButton label={t('common.delete')} title={t('prices.remove')} body={`${byId.get(r.instrument_id)?.symbol ?? ''} · ${day(r.day)}`} onConfirm={() => save.mutate({ method: 'DELETE', path: `${path}/${r.instrument_id}/${r.day}` })}><Trash2 size={16} /></ConfirmButton> },
          ]} />}
        </Load>
      </div>
    </Card>
  )
}

export function RecordsView({ portfolio }: { portfolio: Portfolio }) {
  return <><Checks portfolio={portfolio} /><Statement portfolio={portfolio} /><ManualPrices portfolio={portfolio} /></>
}

export function PortfolioSettings({ portfolio }: { portfolio: Portfolio }) {
  const { t, code } = useT()
  const go = useNavigate()
  const [f, setF] = useState({ name: portfolio.name, description: portfolio.description, currency: portfolio.currency, cost_basis: portfolio.cost_basis, track_cash: portfolio.track_cash, benchmark_id: portfolio.benchmark_id ?? '', tags: portfolio.tags.join(', ') })
  const [account, setAccount] = useState({ name: '', kind: 'brokerage' })
  const path = `/portfolios/${portfolio.id}`
  const touched = ['/portfolios', '/wealth', '/me/entitlements']
  const save = useSave(touched, () => toast(t('common.saved')))
  const add = useSave(touched, () => setAccount({ name: '', kind: 'brokerage' }))
  const act = useSave(touched)
  const remove = useSave(touched, () => go('/portfolios'))
  const active = portfolio.status === 'active'
  return (
    <>
      <Card title={t('portfolio.settings')}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PATCH', path, body: { ...f, benchmark_id: f.benchmark_id || null, tags: f.tags.split(/[,،]/).map((x) => x.trim()).filter(Boolean) } }) }}>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field label={t('common.name')}><Input required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            <Field label={t('common.description')}><Input maxLength={500} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
            <Field label={t('field.tags')} hint={t('portfolio.tags_hint')}><Input value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} /></Field>
            <Field label={t('common.currency')} hint={t('portfolio.currency_fixed')}><Select value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={asOptions(CURRENCIES)} /></Field>
            <Field label={t('portfolio.cost_basis')} hint={t('portfolio.cost_basis_hint')}><Select value={f.cost_basis} onChange={(v) => setF({ ...f, cost_basis: v })} options={[['fifo', t('portfolio.fifo')], ['average', t('portfolio.average_method')]]} /></Field>
            <InstrumentSelect label={t('perf.benchmark')} optional={t('perf.no_benchmark')} value={f.benchmark_id} onChange={(v) => setF({ ...f, benchmark_id: v })} only={(i) => !!i.source_id} />
          </div>
          <Check label={t('portfolio.track_cash')} checked={f.track_cash} onChange={(e) => setF({ ...f, track_cash: e.target.checked })} />
          <ErrorNote error={save.error} />
          <div><Button type="submit" busy={save.isPending}>{t('common.save')}</Button></div>
        </form>
      </Card>
      <Card title={t('portfolio.accounts')} note={t('portfolio.accounts_note')}>
        <Table caption={t('portfolio.accounts')} rows={portfolio.accounts} id={(a) => a.id} columns={[
          { head: t('common.name'), cell: (a) => a.name }, { head: t('common.type'), cell: (a) => code('account_kind', a.kind) },
          { head: t('common.actions'), end: true, cell: (a) => active && portfolio.accounts.length > 1 && <ConfirmButton label={t('common.delete')} title={t('portfolio.remove_account')} body={a.name} onConfirm={() => act.mutate({ method: 'DELETE', path: `${path}/accounts/${a.id}` })}><Trash2 size={16} /></ConfirmButton> },
        ]} />
        {active && (
          <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); add.mutate({ path: `${path}/accounts`, body: account }) }}>
            <Field label={t('portfolio.new_account')}><Input required maxLength={80} value={account.name} onChange={(e) => setAccount({ ...account, name: e.target.value })} /></Field>
            <Field label={t('common.type')}><Select value={account.kind} onChange={(kind) => setAccount({ ...account, kind })} options={KINDS.map((k) => [k, code('account_kind', k)] as const)} /></Field>
            <Button type="submit" variant="secondary" busy={add.isPending}>{t('common.add')}</Button>
          </form>
        )}
        <div className="mt-3 grid gap-2"><ErrorNote error={add.error} /><ErrorNote error={act.error} /></div>
      </Card>
      <Card title={t(active ? 'portfolio.archive' : 'portfolio.restore')} note={t(active ? 'portfolio.archive_note' : 'portfolio.restore_note')}>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" busy={act.isPending} onClick={() => act.mutate({ method: 'PATCH', path, body: { status: active ? 'archived' : 'active' } })}>{t(active ? 'portfolio.archive' : 'portfolio.restore')}</Button>
          <ConfirmButton label={t('common.delete')} title={t('portfolio.delete_title')} body={t('portfolio.delete_body')} onConfirm={() => remove.mutate({ method: 'DELETE', path })} />
        </div>
        <ErrorNote error={remove.error} />
      </Card>
    </>
  )
}
