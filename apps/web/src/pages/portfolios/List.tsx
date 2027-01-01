import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useApi, useSave } from '@/api/client'
import type { Portfolio, Wealth } from '@/api/types'
import { useSignedIn } from '@/App'
import { useT } from '@/i18n'
import { formatMoney, formatPercent } from '@/i18n/format'
import { Badge, Button, Card, Check, Dialog, Empty, ErrorNote, Field, Input, Load, N, Notice, Page, Pnl, Select, Stat, Stats, Table } from '@/ui'
import { asOptions, CURRENCIES, TextLink } from '../shared'

const ACCOUNTS = ['brokerage', 'retirement', 'wallet', 'bank', 'other'] as const

export function CreatePortfolio({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, code } = useT()
  const go = useNavigate()
  const base = useSignedIn().user.base_currency
  const [f, setF] = useState({ name: '', description: '', currency: base, cost_basis: 'fifo', track_cash: true, account: '', kind: 'brokerage' })
  const save = useSave<Portfolio>(['/portfolios', '/wealth', '/me/entitlements'], (p) => go(`/portfolios/${p.id}`))
  return (
    <Dialog title={t('portfolio.create')} open={open} onClose={onClose}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/portfolios', body: { name: f.name, description: f.description, currency: f.currency, cost_basis: f.cost_basis, track_cash: f.track_cash, account: { name: f.account || t('portfolio.main_account'), kind: f.kind } } }) }}>
        <Field label={t('common.name')}><Input required data-autofocus maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t('common.currency')} hint={t('portfolio.currency_hint')}><Select value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={asOptions(CURRENCIES)} /></Field>
          <Field label={t('portfolio.cost_basis')} hint={t('portfolio.cost_basis_hint')}><Select value={f.cost_basis} onChange={(v) => setF({ ...f, cost_basis: v })} options={[['fifo', t('portfolio.fifo')], ['average', t('portfolio.average_method')]]} /></Field>
          <Field label={t('portfolio.first_account')}><Input maxLength={80} placeholder={t('portfolio.main_account')} value={f.account} onChange={(e) => setF({ ...f, account: e.target.value })} /></Field>
          <Field label={t('common.type')}><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={ACCOUNTS.map((k) => [k, code('account_kind', k)] as const)} /></Field>
        </div>
        <Field label={t('common.description')}><Input maxLength={500} placeholder={t('common.optional')} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <div><Check label={t('portfolio.track_cash')} checked={f.track_cash} onChange={(e) => setF({ ...f, track_cash: e.target.checked })} /><p className="text-xs text-muted">{t('portfolio.track_cash_hint')}</p></div>
        <ErrorNote error={save.error} />
        <div className="flex justify-end"><Button type="submit" busy={save.isPending}>{t('portfolio.create')}</Button></div>
      </form>
    </Dialog>
  )
}

export function MissingPrices({ list }: { list: string[] }) {
  const { t } = useT()
  return list.length > 0 && <Notice tone="warn">{t('portfolio.missing', { list: list.join(', ') })}</Notice>
}

export function Portfolios() {
  const { t } = useT()
  const [creating, setCreating] = useState(false)
  const [archived, setArchived] = useState(false)
  const q = useApi<Portfolio[]>(`/portfolios${archived ? '?archived=true' : ''}`)
  const wealth = useApi<Wealth>('/wealth')
  const day = (id: string) => wealth.data?.portfolios.find((p) => p.id === id)
  return (
    <Page title={t('nav.portfolio')} intro={t('portfolio.intro')} actions={<Button onClick={() => setCreating(true)}>{t('portfolio.create')}</Button>}>
      {(wealth.data?.portfolios.length ?? 0) > 1 && (
        <Card title={t('portfolio.together')} note={t('portfolio.together_note', { currency: wealth.data!.currency })}>
          <Stats>
            <Stat label={t('common.value')}><N>{formatMoney(wealth.data!.value, wealth.data!.currency)}</N></Stat>
            <Stat label={t('portfolio.total_result')}><Pnl value={wealth.data!.total_pnl} currency={wealth.data!.currency} /></Stat>
            <Stat label={t('portfolio.income')}><N>{formatMoney(wealth.data!.income, wealth.data!.currency)}</N></Stat>
            <Stat label={t('portfolio.contributed')}><N>{formatMoney(wealth.data!.contributed, wealth.data!.currency)}</N></Stat>
          </Stats>
          <div className="mt-3"><MissingPrices list={wealth.data!.missing} /></div>
        </Card>
      )}
      <Card title={t('portfolio.all')} actions={<Check label={t('portfolio.show_archived')} checked={archived} onChange={(e) => setArchived(e.target.checked)} />}>
        <Load q={q} empty={<Empty title={t('portfolio.none')} action={<Button onClick={() => setCreating(true)}>{t('portfolio.create')}</Button>}>{t('portfolio.none_body')}</Empty>}>
          {(rows) => (
            <Table caption={t('portfolio.all')} rows={rows} id={(p) => p.id} columns={[
              { head: t('common.name'), cell: (p) => <><TextLink to={`/portfolios/${p.id}`}>{p.name}</TextLink>{p.status === 'archived' && <> <Badge>{t('portfolio.archived')}</Badge></>}{p.description && <span className="block text-xs text-muted">{p.description}</span>}</> },
              { head: t('portfolio.holdings'), end: true, cell: (p) => <N>{p.holdings.length}</N> },
              { head: t('common.value'), end: true, cell: (p) => (p.complete ? <N>{formatMoney(p.value, p.currency)}</N> : <Badge tone="warn">{t('common.price_missing')}</Badge>) },
              { head: t('portfolio.today'), end: true, cell: (p) => { const d = day(p.id); return d?.day_gain == null ? '—' : <><Pnl value={d.day_gain} currency={p.currency} />{d.day_return?.value != null && <span className="block text-xs"><Pnl value={d.day_return.value} text={formatPercent(d.day_return.value, 2, true)} /></span>}</> } },
              { head: t('portfolio.total_result'), end: true, cell: (p) => <Pnl value={p.total_pnl} currency={p.currency} /> },
            ]} />
          )}
        </Load>
      </Card>
      <CreatePortfolio open={creating} onClose={() => setCreating(false)} />
    </Page>
  )
}
