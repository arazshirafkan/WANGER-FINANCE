import { Pause, Play, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useApi, useSave, type S } from '@/api/client'
import type { Portfolio } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatPercent, useDate } from '@/i18n/format'
import { isShare } from '@/limits'
import { Badge, Button, Card, ConfirmButton, Dialog, ErrorNote, Field, IconButton, Input, Load, N, Num, Select, Table, toast } from '@/ui'
import { TextLink } from './shared'

type Limit = S['PortfolioAlertOut']
const KINDS = ['value_above', 'value_below', 'drawdown_above', 'weight_above', 'cash_below'] as const

function LimitForm({ onDone }: { onDone: () => void }) {
  const { t, code } = useT()
  const list = useApi<Portfolio[]>('/portfolios')
  const [f, setF] = useState({ portfolio_id: '', kind: 'drawdown_above', threshold: '10', instrument_id: '', cooldown: '24', expires: '' })
  const portfolio = list.data?.find((p) => p.id === f.portfolio_id) ?? list.data?.[0]
  const save = useSave(['/portfolio-alerts', '/me/entitlements'], () => { toast(t('common.saved')); onDone() })
  const share = isShare(f.kind)
  if (list.data?.length === 0) return <p className="text-sm text-muted">{t('portfolio.none')} <TextLink to="/portfolios">{t('portfolio.create')}</TextLink></p>
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/portfolio-alerts', body: { portfolio_id: portfolio?.id, kind: f.kind, threshold: share ? String(Number(f.threshold) / 100) : f.threshold, instrument_id: f.kind === 'weight_above' ? f.instrument_id || null : null, cooldown_hours: Number(f.cooldown), expires_at: f.expires ? `${f.expires}:00Z` : null } }) }}>
      <Field label={t('scope.portfolio')}><Select value={portfolio?.id ?? ''} onChange={(v) => setF({ ...f, portfolio_id: v, instrument_id: '' })} options={(list.data ?? []).map((p) => [p.id, p.name] as const)} /></Field>
      <Field label={t('limits.rule')}><Select value={f.kind} onChange={(kind) => setF({ ...f, kind, threshold: '' })} options={KINDS.map((k) => [k, code('limit_kind', k)] as const)} /></Field>
      {f.kind === 'weight_above' && <Field label={t('common.instrument')}><Select value={f.instrument_id} onChange={(v) => setF({ ...f, instrument_id: v })} options={[['', t('limits.any_holding')], ...(portfolio?.holdings ?? []).map((h) => [h.instrument_id, h.symbol] as const)]} /></Field>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={share ? t('limits.percent') : t('limits.amount', { currency: portfolio?.currency ?? '' })}><Num required value={f.threshold} onChange={(threshold) => setF({ ...f, threshold })} /></Field>
        <Field label={t('limits.cooldown')}><Num required value={f.cooldown} onChange={(cooldown) => setF({ ...f, cooldown })} /></Field>
        <Field label={t('limits.expires')}><Input type="datetime-local" value={f.expires} onChange={(e) => setF({ ...f, expires: e.target.value })} /></Field>
      </div>
      <p className="text-xs text-muted">{t('limits.how')}</p>
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
    </form>
  )
}

export function PortfolioLimits() {
  const { t, code } = useT()
  const date = useDate()
  const [adding, setAdding] = useState(false)
  const q = useApi<Limit[]>('/portfolio-alerts', { refetchInterval: 60_000 })
  const act = useSave(['/portfolio-alerts', '/me/entitlements'])
  const show = (a: Limit, v: string | null) => (isShare(a.kind) ? formatPercent(v, 1) : formatMoney(v, a.currency))
  return (
    <Card title={t('limits.title')} note={t('limits.note')} actions={<Button variant="secondary" onClick={() => setAdding(true)}>{t('limits.add')}</Button>}>
      <ErrorNote error={act.error} />
      <Load q={q} empty={<p className="text-sm text-muted">{t('limits.none')}</p>}>
        {(rows) => <Table caption={t('limits.title')} rows={rows} id={(a) => a.id} columns={[
          { head: t('scope.portfolio'), cell: (a) => <TextLink to={`/portfolios/${a.portfolio_id}`}>{a.portfolio}</TextLink> },
          { head: t('limits.rule'), cell: (a) => <>{code('limit_kind', a.kind)}{a.kind === 'weight_above' && ` (${a.symbol ?? t('limits.any_holding')})`}</> },
          { head: t('limits.threshold'), end: true, cell: (a) => <N>{show(a, a.threshold)}</N> },
          { head: t('limits.now'), end: true, cell: (a) => <N>{show(a, a.last_value)}</N> },
          { head: t('common.status'), cell: (a) => <><Badge tone={a.status === 'active' ? 'good' : 'neutral'}>{code('alert_status', a.status)}</Badge>{a.was_true && <> <Badge tone="warn">{t('limits.passed')}</Badge></>}</> },
          { head: t('alerts.fired'), cell: (a) => date(a.last_fired_at) },
          { head: t('common.actions'), end: true, cell: (a) => <span className="flex justify-end"><IconButton label={t(a.status === 'active' ? 'alerts.pause' : 'alerts.resume')} onClick={() => act.mutate({ method: 'PATCH', path: `/portfolio-alerts/${a.id}`, body: { status: a.status === 'active' ? 'paused' : 'active' } })}>{a.status === 'active' ? <Pause size={16} /> : <Play size={16} />}</IconButton><ConfirmButton label={t('common.delete')} title={t('limits.delete_title')} body={`${a.portfolio} · ${code('limit_kind', a.kind)}`} onConfirm={() => act.mutate({ method: 'DELETE', path: `/portfolio-alerts/${a.id}` })}><Trash2 size={16} /></ConfirmButton></span> },
        ]} />}
      </Load>
      <Dialog title={t('limits.add')} open={adding} onClose={() => setAdding(false)}><LimitForm onDone={() => setAdding(false)} /></Dialog>
    </Card>
  )
}
