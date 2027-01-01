import { Pencil, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { query, useApi, useSave, type S } from '@/api/client'
import type { Portfolio, Transaction } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPrice, useDate } from '@/i18n/format'
import { Area, Badge, Button, Card, Check, ConfirmButton, Dialog, Empty, ErrorNote, Field, IconButton, Input, LinkButton, Load, N, Num, Pager, Pnl, Select, Table, toast } from '@/ui'
import { asOptions, CURRENCIES, InstrumentSelect, useInstruments } from '../shared'

export const TYPES = ['buy', 'sell', 'deposit', 'withdrawal', 'dividend', 'interest', 'fee', 'tax', 'split', 'stock_dividend', 'merger', 'spin_off', 'transfer_in', 'transfer_out', 'cash_adjustment'] as const
type Kind = (typeof TYPES)[number]
type FieldName = 'instrument' | 'quantity' | 'price' | 'amount' | 'fees' | 'taxes' | 'ratio' | 'related' | 'cost_fraction' | 'currency'
/** What each type needs, as the ledger checks it. A trailing ? marks an optional field. */
const NEEDS: Record<Kind, readonly (FieldName | `${FieldName}?`)[]> = {
  buy: ['instrument', 'quantity', 'price', 'fees?', 'taxes?'], sell: ['instrument', 'quantity', 'price', 'fees?', 'taxes?'],
  deposit: ['amount', 'currency', 'fees?'], withdrawal: ['amount', 'currency', 'fees?'],
  dividend: ['instrument', 'amount', 'currency', 'taxes?', 'fees?'], interest: ['amount', 'currency', 'taxes?'],
  fee: ['amount', 'currency', 'instrument?'], tax: ['amount', 'currency', 'instrument?'],
  split: ['instrument', 'ratio'], stock_dividend: ['instrument', 'quantity'], merger: ['instrument', 'related', 'ratio', 'amount?'],
  spin_off: ['instrument', 'related', 'ratio', 'cost_fraction'],
  transfer_in: ['instrument', 'quantity', 'price?', 'fees?'], transfer_out: ['instrument', 'quantity', 'fees?'],
  cash_adjustment: ['amount', 'currency'],
}
const CASH = ['deposit', 'withdrawal', 'cash_adjustment']
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
const local = (iso: string) => { const d = new Date(iso); return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16) }
const trim = (v: string | null | undefined) => (v == null || Number(v) === 0 ? '' : v.includes('.') ? v.replace(/\.?0+$/, '') : v)

export function TransactionForm({ portfolio, edit, onDone, instrumentId }: { portfolio: Portfolio; edit?: Transaction; onDone: () => void; instrumentId?: string }) {
  const { t, code } = useT()
  const { byId } = useInstruments()
  const [f, setF] = useState(() => ({
    type: (edit?.type ?? 'buy') as Kind, at: edit ? local(edit.traded_at) : today(), account: edit?.account_id ?? portfolio.accounts[0]!.id, instrument: edit?.instrument_id ?? instrumentId ?? '', related: edit?.related_instrument_id ?? '',
    quantity: trim(edit?.quantity), price: trim(edit?.price), amount: trim(edit?.amount), fees: trim(edit?.fees), taxes: trim(edit?.taxes), ratio: trim(edit?.ratio), cost_fraction: edit?.cost_fraction ? String(+(Number(edit.cost_fraction) * 100).toFixed(8)) : '',
    currency: edit?.currency ?? portfolio.currency, fx: edit?.fx_source === 'manual' ? trim(edit.fx_rate) : '', notes: edit?.notes ?? '', ref: edit?.external_ref ?? '',
  }))
  // The same key on a repeated click makes the server return the first transaction instead of adding a second one.
  const key = useRef<string>(undefined)
  const save = useSave<Transaction>(['/portfolios', '/wealth'], () => { toast(t('common.saved')); onDone() })
  const set = (k: keyof typeof f) => (v: string) => { key.current = undefined; setF({ ...f, [k]: v }) }
  const needs = NEEDS[f.type]
  const has = (n: FieldName) => needs.some((x) => x === n || x === `${n}?`)
  const must = (n: FieldName) => needs.some((x) => x === n)
  const trade = has('quantity') && f.type !== 'stock_dividend'
  const currency = trade ? byId.get(f.instrument)?.quote_currency : has('currency') ? f.currency : portfolio.currency
  const gross = trade && f.quantity && f.price ? Number(f.quantity) * Number(f.price) * Number(byId.get(f.instrument)?.multiplier ?? 1) : null
  const submit = () => {
    key.current ??= crypto.randomUUID()
    const n = (k: FieldName, v: string) => (has(k) && v !== '' ? v : null)
    save.mutate({
      method: edit ? 'PUT' : 'POST', path: `/portfolios/${portfolio.id}/transactions${edit ? `/${edit.id}` : ''}`,
      body: {
        type: f.type, traded_at: new Date(f.at).toISOString(), account_id: f.account, instrument_id: has('instrument') ? f.instrument || null : null, related_instrument_id: has('related') ? f.related || null : null,
        quantity: n('quantity', f.quantity), price: n('price', f.price), amount: n('amount', f.amount), fees: n('fees', f.fees), taxes: n('taxes', f.taxes), ratio: n('ratio', f.ratio),
        cost_fraction: has('cost_fraction') && f.cost_fraction ? String(Number(f.cost_fraction) / 100) : null, currency: has('currency') ? f.currency : null, fx_rate: currency !== portfolio.currency && f.fx ? f.fx : null, notes: f.notes, external_ref: f.ref || null, ...(edit ? {} : { client_key: key.current }),
      } satisfies Partial<S['TransactionIn']>,
    })
  }
  const num = (k: 'quantity' | 'price' | 'amount' | 'fees' | 'taxes' | 'ratio' | 'cost_fraction', label: string, hint?: string) => has(k) && <Field label={label} hint={hint}><Num required={must(k)} placeholder={must(k) ? undefined : t('common.optional')} value={f[k]} onChange={set(k)} /></Field>
  return (
    <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); submit() }}>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label={t('common.type')}><Select value={f.type} onChange={set('type')} options={TYPES.filter((x) => portfolio.track_cash || !CASH.includes(x)).map((x) => [x, code('tx', x)] as const)} /></Field>
        <Field label={t('tx.when')}><Input required type="datetime-local" value={f.at} onChange={(e) => set('at')(e.target.value)} /></Field>
        {portfolio.accounts.length > 1 && <Field label={t('portfolio.account')}><Select value={f.account} onChange={set('account')} options={portfolio.accounts.map((a) => [a.id, a.name] as const)} /></Field>}
        {has('instrument') && <InstrumentSelect value={f.instrument} onChange={set('instrument')} only={(i) => i.asset_class !== 'index'} optional={must('instrument') ? undefined : t('common.optional')} />}
        {has('related') && <InstrumentSelect label={t(f.type === 'merger' ? 'tx.new_instrument' : 'tx.spun_instrument')} value={f.related} onChange={set('related')} />}
        {num('quantity', t('common.quantity'))}
        {num('price', `${t('common.price')}${currency ? ` (${currency})` : ''}`, f.type === 'transfer_in' ? t('tx.transfer_hint') : undefined)}
        {num('ratio', t('tx.ratio'), t(f.type === 'split' ? 'tx.split_hint' : 'tx.ratio_hint'))}
        {num('cost_fraction', t('tx.cost_fraction'), t('tx.cost_fraction_hint'))}
        {num('amount', f.type === 'merger' ? t('tx.cash_part') : t('tx.amount'), f.type === 'cash_adjustment' || f.type === 'interest' ? t('tx.signed_hint') : f.type === 'dividend' ? t('tx.dividend_hint') : undefined)}
        {has('currency') && <Field label={t('common.currency')}><Select value={f.currency} onChange={set('currency')} options={asOptions([...new Set([portfolio.currency, ...CURRENCIES, f.currency])])} /></Field>}
        {num('fees', t('common.fees'))}
        {num('taxes', t('tx.taxes'))}
        {currency && currency !== portfolio.currency && <Field label={t('tx.fx', { from: currency, to: portfolio.currency })} hint={t('tx.fx_hint')}><Num placeholder={t('common.optional')} value={f.fx} onChange={set('fx')} /></Field>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t('field.notes')}><Area rows={2} maxLength={1000} value={f.notes} onChange={(e) => set('notes')(e.target.value)} /></Field>
        <Field label={t('tx.ref')} hint={t('tx.ref_hint')}><Input maxLength={80} dir="ltr" value={f.ref} onChange={(e) => set('ref')(e.target.value)} /></Field>
      </div>
      {gross !== null && Number.isFinite(gross) && <p className="text-sm text-muted">{t('tx.gross', { value: formatMoney(gross, currency) })}</p>}
      {edit && <p className="text-sm text-muted">{t('tx.correct_note')}</p>}
      <ErrorNote error={save.error} />
      <div className="flex justify-end"><Button type="submit" busy={save.isPending}>{edit ? t('tx.correct') : t('tx.add')}</Button></div>
    </form>
  )
}

export function Transactions({ portfolio }: { portfolio: Portfolio }) {
  const { t, code } = useT()
  const { byId } = useInstruments()
  const date = useDate()
  const empty = { type: '', account_id: '', instrument_id: '', start: '', end: '', q: '', voided: false }
  const [f, setF] = useState(empty)
  const [offset, setOffset] = useState(0)
  const [form, setForm] = useState<Transaction | 'new' | null>(null)
  const change = (p: Partial<typeof f>) => { setF({ ...f, ...p }); setOffset(0) }
  const path = `/portfolios/${portfolio.id}/transactions`
  const q = useApi<S['Page_TransactionOut_']>(`${path}${query({ ...f, voided: f.voided ? 'true' : '', limit: 50, offset })}`)
  const remove = useSave(['/portfolios', '/wealth'], () => toast(t('tx.removed')))
  const open = portfolio.status === 'active'
  const account = (id: string) => portfolio.accounts.find((a) => a.id === id)?.name ?? '—'
  const filtered = JSON.stringify(f) !== JSON.stringify(empty)
  return (
    <Card title={t('tx.title')} note={t('tx.note')} actions={open && <><LinkButton variant="secondary" to={`/portfolios/${portfolio.id}/import`}>{t('tx.import')}</LinkButton><Button onClick={() => setForm('new')}>{t('tx.add')}</Button></>}>
      <div className="mb-3 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Field label={t('common.type')}><Select value={f.type} onChange={(type) => change({ type })} options={[['', t('common.all')], ...TYPES.map((x) => [x, code('tx', x)] as const)]} /></Field>
        {portfolio.accounts.length > 1 && <Field label={t('portfolio.account')}><Select value={f.account_id} onChange={(account_id) => change({ account_id })} options={[['', t('common.all')], ...portfolio.accounts.map((a) => [a.id, a.name] as const)]} /></Field>}
        <Field label={t('field.start')}><Input type="date" value={f.start} onChange={(e) => change({ start: e.target.value })} /></Field>
        <Field label={t('field.end')}><Input type="date" value={f.end} onChange={(e) => change({ end: e.target.value })} /></Field>
        <Field label={t('tx.search')}><Input type="search" maxLength={60} value={f.q} onChange={(e) => change({ q: e.target.value })} /></Field>
        <div className="self-end"><Check label={t('tx.show_voided')} checked={f.voided} onChange={(e) => change({ voided: e.target.checked })} /></div>
      </div>
      <ErrorNote error={remove.error} />
      <Load q={q} empty={(d) => d.total === 0 && (filtered ? <p className="text-sm text-muted">{t('tx.no_match')}</p> : <Empty title={t('tx.none')} action={open && <Button onClick={() => setForm('new')}>{t('tx.add')}</Button>}>{t('tx.none_body')}</Empty>)}>
        {(d) => (
          <>
            <Table caption={t('tx.title')} rows={d.items} id={(x) => x.id} columns={[
              { head: t('tx.when'), cell: (x) => <span className="whitespace-nowrap">{date(x.traded_at)}</span> },
              { head: t('common.type'), cell: (x) => <><span className={x.voided_at ? 'line-through' : ''}>{code('tx', x.type)}</span>{x.voided_at && <span className="block"><Badge>{code('void', x.void_reason?.replaceAll(' ', '_'))}</Badge></span>}{x.source === 'import' && <span className="block text-xs text-muted">{t('tx.imported')}</span>}</> },
              { head: t('common.instrument'), cell: (x) => <>{x.symbol ?? '—'}{x.related_symbol && ` → ${x.related_symbol}`}{x.notes && <span className="block max-w-64 truncate text-xs text-muted" title={x.notes}>{x.notes}</span>}</> },
              ...(portfolio.accounts.length > 1 ? [{ head: t('portfolio.account'), cell: (x: Transaction) => account(x.account_id) }] : []),
              { head: t('common.quantity'), end: true, cell: (x) => <N>{x.ratio ? `× ${formatNumber(x.ratio)}` : Number(x.quantity) ? formatNumber(x.quantity) : '—'}</N> },
              { head: t('common.price'), end: true, cell: (x) => <N>{Number(x.price) ? formatPrice(x.price) : '—'}</N> },
              { head: t('tx.amount'), end: true, cell: (x) => <N>{Number(x.amount) ? formatMoney(x.amount, x.currency) : Number(x.price) ? formatMoney(Number(x.quantity) * Number(x.price) * Number(byId.get(x.instrument_id ?? '')?.multiplier ?? 1), x.currency) : '—'}</N> },
              { head: t('tx.costs'), end: true, cell: (x) => <N>{Number(x.fees) + Number(x.taxes) ? formatMoney(Number(x.fees) + Number(x.taxes), x.currency) : '—'}</N> },
              ...(open ? [{ head: t('common.actions'), end: true, cell: (x: Transaction) => !x.voided_at && <span className="flex justify-end"><IconButton label={`${t('tx.correct')}: ${code('tx', x.type)} ${x.symbol ?? ''}`} onClick={() => setForm(x)}><Pencil size={16} /></IconButton><ConfirmButton label={t('common.delete')} title={t('tx.remove_title')} body={t('tx.remove_body')} onConfirm={() => remove.mutate({ method: 'DELETE', path: `${path}/${x.id}` })}><Trash2 size={16} /></ConfirmButton></span> }] : []),
            ]} />
            <Pager total={d.total} limit={50} offset={offset} onChange={setOffset} />
          </>
        )}
      </Load>
      <Dialog wide title={form === 'new' ? t('tx.add') : t('tx.correct')} open={form !== null} onClose={() => setForm(null)}>{form && <TransactionForm portfolio={portfolio} edit={form === 'new' ? undefined : form} onDone={() => setForm(null)} />}</Dialog>
    </Card>
  )
}

export function LotsView({ portfolio }: { portfolio: Portfolio }) {
  const { t } = useT()
  const date = useDate()
  const q = useApi<import('@/api/types').Lots>(`/portfolios/${portfolio.id}/lots`)
  return (
    <Load q={q}>
      {(d) => (
        <>
          <Card title={t('lots.closed')} note={t(d.method === 'fifo' ? 'lots.fifo_note' : 'lots.average_note')}>
            {d.closed.length === 0 ? <p className="text-sm text-muted">{t('lots.none_closed')}</p> : (
              <Table caption={t('lots.closed')} rows={d.closed.slice(0, 500)} id={(_, i) => String(i)} columns={[
                { head: t('common.instrument'), cell: (x) => x.symbol }, { head: t('lots.bought'), cell: (x) => (x.opened_at ? date(x.opened_at, false) : t('lots.averaged')) }, { head: t('lots.sold'), cell: (x) => date(x.closed_at, false) },
                { head: t('common.quantity'), end: true, cell: (x) => <N>{formatNumber(x.quantity)}</N> }, { head: t('portfolio.cost'), end: true, cell: (x) => <N>{formatMoney(x.cost, d.currency)}</N> },
                { head: t('lots.proceeds'), end: true, cell: (x) => <N>{formatMoney(x.proceeds, d.currency)}</N> }, { head: t('portfolio.realised'), end: true, cell: (x) => <Pnl value={x.pnl} currency={d.currency} /> },
              ]} />
            )}
            <p className="mt-3 text-xs text-muted">{t('lots.not_tax')}</p>
          </Card>
          <Card title={t('lots.open')}>
            {d.open.length === 0 ? <p className="text-sm text-muted">{t('portfolio.no_holdings')}</p> : (
              <Table caption={t('lots.open')} rows={d.open} id={(_, i) => String(i)} columns={[
                { head: t('common.instrument'), cell: (x) => x.symbol }, { head: t('portfolio.account'), cell: (x) => x.account }, { head: t('lots.bought'), cell: (x) => (x.opened_at ? date(x.opened_at, false) : t('lots.averaged')) },
                { head: t('common.quantity'), end: true, cell: (x) => <N>{formatNumber(x.quantity)}</N> }, { head: t('portfolio.cost'), end: true, cell: (x) => <N>{formatMoney(x.cost, d.currency)}</N> },
              ]} />
            )}
          </Card>
        </>
      )}
    </Load>
  )
}
