import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { query, useApi, useSave, type S } from '@/api/client'
import { useSignedIn } from '@/App'
import { useT } from '@/i18n'
import { formatNumber, useDate } from '@/i18n/format'
import { Badge, Button, Card, ConfirmButton, Dialog, ErrorNote, Field, Input, LinkButton, Load, N, Notice, Page, Pager, Select, Stat, Stats, Table, Tabs, toast } from '@/ui'

type User = S['AdminUserOut']
const PLANS = ['free', 'investor', 'pro', 'advanced', 'enterprise'] as const

function PlanForm({ user, onDone }: { user: User; onDone: () => void }) {
  const { t, code } = useT()
  const [f, setF] = useState({ plan: user.plan, until: user.plan_until?.slice(0, 10) ?? '' })
  const save = useSave(['/admin'], () => { toast(t('common.saved')); onDone() })
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PUT', path: `/admin/users/${user.id}/plan`, body: { plan: f.plan, valid_until: f.until ? `${f.until}T23:59:59Z` : null } }) }}>
      <p className="text-sm break-all" dir="auto">{user.email}</p>
      <Field label={t('settings.plan')}><Select value={f.plan} onChange={(plan) => setF({ ...f, plan })} options={PLANS.map((p) => [p, code('plan', p)] as const)} /></Field>
      <Field label={t('admin.until')} hint={t('admin.until_hint')}><Input type="date" value={f.until} onChange={(e) => setF({ ...f, until: e.target.value })} /></Field>
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
    </form>
  )
}

function Users() {
  const { t, code } = useT()
  const date = useDate()
  const me = useSignedIn().user.id
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [offset, setOffset] = useState(0)
  const [edit, setEdit] = useState<User | null>(null)
  const list = useApi<S['Page_AdminUserOut_']>(`/admin/users${query({ q, limit: 25, offset })}`)
  const act = useSave(['/admin'])
  return (
    <Card title={t('admin.users')} note={t('admin.users_note')}>
      <form className="mb-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); setQ(text); setOffset(0) }}>
        <Field label={t('admin.search')} className="w-72"><Input type="search" maxLength={100} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <Button type="submit" variant="secondary">{t('admin.find')}</Button>
      </form>
      <ErrorNote error={act.error} />
      <Load q={list}>
        {(d) => <>
          <Table caption={t('admin.users')} rows={d.items} id={(u) => u.id} columns={[
            { head: t('auth.email'), cell: (u) => <><span dir="ltr">{u.email}</span><span className="block text-xs text-muted">{u.display_name}</span></> },
            { head: t('common.status'), cell: (u) => <span className="flex flex-wrap gap-1"><Badge tone={u.is_active ? 'good' : 'bad'}>{t(u.is_active ? 'admin.open' : 'admin.locked')}</Badge>{u.role === 'admin' && <Badge tone="info">{t('admin.role')}</Badge>}{u.two_factor && <Badge>2FA</Badge>}</span> },
            { head: t('settings.plan'), cell: (u) => <>{code('plan', u.plan)}{u.plan_until && <span className="block text-xs text-muted">{t('admin.to', { at: date(u.plan_until, false) })}</span>}</> },
            { head: t('common.created'), cell: (u) => date(u.created_at, false) }, { head: t('settings.last_seen'), cell: (u) => date(u.last_seen_at) },
            { head: t('common.actions'), end: true, cell: (u) => <span className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setEdit(u)}>{t('settings.plan')}</Button>{u.id !== me && (u.is_active ? <ConfirmButton label={t('admin.lock')} title={t('admin.lock_title')} body={<><span dir="ltr">{u.email}</span><br />{t('admin.lock_body')}</>} onConfirm={() => act.mutate({ method: 'PUT', path: `/admin/users/${u.id}/active`, body: { is_active: false } })} /> : <Button variant="secondary" onClick={() => act.mutate({ method: 'PUT', path: `/admin/users/${u.id}/active`, body: { is_active: true } })}>{t('admin.unlock')}</Button>)}</span> },
          ]} />
          <Pager total={d.total} limit={25} offset={offset} onChange={setOffset} />
        </>}
      </Load>
      <Dialog title={t('admin.change_plan')} open={edit !== null} onClose={() => setEdit(null)}>{edit && <PlanForm user={edit} onDone={() => setEdit(null)} />}</Dialog>
    </Card>
  )
}

interface Health { sources: S['SourceOut'][]; publishers: { id: string; name: string; last_success_at: string | null; last_error_at: string | null; last_error: string | null; failures: number }[]; workers: { name: string; beat_at: string }[]; queue: Record<string, number>; users: number; active_30_days: number; news: number; events: number; at: string }

function HealthTab() {
  const { t, code } = useT()
  const date = useDate()
  const [status, setStatus] = useState('failed')
  const q = useApi<Health>('/admin/health', { refetchInterval: 30_000 })
  const jobs = useApi<S['JobOut'][]>(`/admin/jobs?status=${status}`)
  const retry = useSave(['/admin'], () => toast(t('admin.retried')))
  return (
    <>
      <Load q={q}>
        {(d) => (
          <>
            <Card title={t('admin.numbers')} note={date(d.at)}><Stats><Stat label={t('admin.users')}><N>{formatNumber(d.users)}</N></Stat><Stat label={t('admin.active')}><N>{formatNumber(d.active_30_days)}</N></Stat><Stat label={t('nav.news')}><N>{formatNumber(d.news)}</N></Stat><Stat label={t('nav.calendar')}><N>{formatNumber(d.events)}</N></Stat>{['queued', 'running', 'failed'].map((k) => <Stat key={k} label={`${t('admin.jobs')}: ${code('run_status', k)}`}><N>{formatNumber(d.queue[k] ?? 0)}</N></Stat>)}</Stats></Card>
            <Card title={t('admin.providers')}>
              <Table caption={t('admin.providers')} rows={[...d.sources.map((s) => ({ id: s.id, name: s.name, ok: s.last_success_at, bad: !s.configured ? null : s.status === 'ok' || s.status === 'unknown' ? null : s.status, text: s.configured ? code('source', s.status) : t('source.not_configured') })), ...d.publishers.map((p) => ({ id: p.id, name: p.name, ok: p.last_success_at, bad: p.last_error, text: p.failures ? t('admin.failures', { n: p.failures }) : p.last_success_at ? code('source', 'ok') : code('source', 'unknown') }))]} id={(x) => x.id} columns={[
                { head: t('common.name'), cell: (x) => <bdi>{x.name}</bdi> }, { head: t('common.status'), cell: (x) => <Badge tone={x.bad ? 'warn' : x.ok ? 'good' : 'neutral'}>{x.text}</Badge> }, { head: t('settings.last_ok'), cell: (x) => date(x.ok) },
              ]} />
              <h3 className="mt-4 mb-1 text-sm font-medium">{t('settings.worker')}</h3>
              {d.workers.length === 0 ? <Notice tone="warn">{t('admin.no_worker')}</Notice> : <ul className="text-sm">{d.workers.slice(0, 5).map((w) => <li key={w.name}><N>{w.name}</N> · {date(w.beat_at)}</li>)}</ul>}
            </Card>
          </>
        )}
      </Load>
      <Card title={t('admin.jobs')} actions={<Select aria-label={t('common.status')} className="!w-auto" value={status} onChange={setStatus} options={(['failed', 'queued', 'running', 'succeeded'] as const).map((s) => [s, code('run_status', s)] as const)} />}>
        <ErrorNote error={retry.error} />
        <Load q={jobs} empty={<p className="text-sm text-muted">{t('admin.no_jobs')}</p>}>
          {(rows) => <Table caption={t('admin.jobs')} rows={rows} id={(j) => j.id} columns={[{ head: t('common.type'), cell: (j) => <N>{j.kind}</N> }, { head: t('common.created'), cell: (j) => date(j.created_at) }, { head: t('admin.attempts'), end: true, cell: (j) => <N>{j.attempts}</N> }, { head: t('import.problem'), cell: (j) => <span className="line-clamp-2 max-w-md text-xs" dir="ltr">{j.error ?? '—'}</span> }, { head: t('common.actions'), end: true, cell: (j) => j.status === 'failed' && <Button variant="secondary" onClick={() => retry.mutate({ path: `/admin/jobs/${j.id}/retry` })}>{t('common.retry')}</Button> }]} />}
        </Load>
      </Card>
    </>
  )
}

function Audit() {
  const { t, code } = useT()
  const date = useDate()
  const [action, setAction] = useState('')
  const [offset, setOffset] = useState(0)
  const q = useApi<S['Page_AdminAuditOut_']>(`/admin/audit${query({ action, limit: 50, offset })}`)
  return (
    <Card title={t('settings.audit')} note={t('admin.audit_note')}>
      <Field label={t('settings.action')} className="mb-3 w-64"><Select value={action} onChange={(v) => { setAction(v); setOffset(0) }} options={[['', t('common.all')], ['admin.', t('nav.admin')], ['session.', t('settings.sessions')], ['user.', t('settings.security')], ['portfolio', t('nav.portfolio')], ['transaction', t('tx.title')]]} /></Field>
      <Load q={q}>{(d) => <><Table caption={t('settings.audit')} rows={d.items} id={(a) => a.id} columns={[{ head: t('chart.time'), cell: (a) => date(a.created_at) }, { head: t('settings.action'), cell: (a) => code('audit', a.action.replaceAll('.', '_')) }, { head: t('admin.account'), cell: (a) => <span className="num text-xs">{a.user_id?.slice(0, 8) ?? '—'}</span> }, { head: t('admin.target'), cell: (a) => <span className="num text-xs">{a.entity ? `${a.entity} ${a.entity_id?.slice(0, 8) ?? ''}` : '—'}</span> }]} /><Pager total={d.total} limit={50} offset={offset} onChange={setOffset} /></>}</Load>
    </Card>
  )
}

export function Admin() {
  const { t } = useT()
  const session = useSignedIn()
  const [params, setParams] = useSearchParams()
  const tab = (['health', 'audit'] as const).find((x) => x === params.get('tab')) ?? 'users'
  const problem = session.user.role !== 'admin' ? t('error.admin_only') : !session.two_factor ? t('error.admin_needs_2fa') : null
  return (
    <Page title={t('nav.admin')} intro={t('admin.intro')}>
      {problem ? <Notice tone="warn">{problem} {session.user.role === 'admin' && <LinkButton variant="ghost" to="/settings?tab=security">{t('settings.security')}</LinkButton>}</Notice> : (
        <>
          <Tabs label={t('nav.admin')} value={tab} onChange={(x) => setParams({ tab: x }, { replace: true })} tabs={[['users', t('admin.users')], ['health', t('admin.health')], ['audit', t('settings.audit')]]} />
          {tab === 'users' ? <Users /> : tab === 'health' ? <HealthTab /> : <Audit />}
        </>
      )}
    </Page>
  )
}
