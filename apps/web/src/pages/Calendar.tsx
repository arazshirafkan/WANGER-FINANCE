import { useState } from 'react'
import { query, useApi, type S } from '@/api/client'
import { useT } from '@/i18n'
import { useDate } from '@/i18n/format'
import { Badge, Button, Card, Empty, Field, Input, Load, N, Page, Select, Table } from '@/ui'

type Event = S['backend__modules__economic_calendar__router__EventOut']
const DAY = 86_400_000
const iso = (d: Date) => d.toISOString().slice(0, 10)
/** Publishers sometimes give only a day. Then no invented hour is shown, and the day does not move with the time zone. */
export function useEventTime() {
  const date = useDate()
  return (e: Pick<Event, 'starts_at' | 'time_known'>) => (e.time_known ? date(e.starts_at) : date(`${e.starts_at.slice(0, 10)}T12:00:00Z`, false))
}

export function EconomicCalendar() {
  const { t, code } = useT()
  const when = useEventTime()
  const date = useDate()
  const [f, setF] = useState(() => ({ start: iso(new Date()), end: iso(new Date(Date.now() + 14 * DAY)), category: '' }))
  const q = useApi<Event[]>(f.start && f.end ? `/calendar${query(f)}` : null)
  const shift = (days: number) => setF({ ...f, start: iso(new Date(Date.parse(f.start) + days * DAY)), end: iso(new Date(Date.parse(f.end) + days * DAY)) })
  return (
    <Page title={t('nav.calendar')} intro={t('events.intro')}>
      <Card>
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <Field label={t('field.start')}><Input type="date" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></Field>
          <Field label={t('field.end')}><Input type="date" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></Field>
          <Field label={t('common.type')} className="w-56"><Select value={f.category} onChange={(category) => setF({ ...f, category })} options={[['', t('common.all')], ...(['monetary_policy', 'statistics', 'speech'] as const).map((x) => [x, code('event_category', x)] as const)]} /></Field>
          <Button variant="secondary" disabled={!f.start || !f.end} onClick={() => shift(-14)}>{t('events.earlier')}</Button>
          <Button variant="secondary" disabled={!f.start || !f.end} onClick={() => shift(14)}>{t('events.later')}</Button>
        </div>
        <Load q={q} empty={<Empty title={t('events.none')}>{t('events.none_body')}</Empty>}>
          {(rows) => <Table caption={t('nav.calendar')} rows={rows} id={(e) => e.id} columns={[
            { head: t('tx.when'), cell: (e) => <span className="whitespace-nowrap">{when(e)}{!e.time_known && <span className="block text-xs text-muted">{t('events.no_time')}</span>}</span> },
            { head: t('events.event'), cell: (e) => <span lang="en" dir="ltr">{e.url ? <a href={e.url} target="_blank" rel="noreferrer" className="underline decoration-line-strong underline-offset-4">{e.name}</a> : e.name}</span> },
            { head: t('common.type'), cell: (e) => <Badge>{code('event_category', e.category)}</Badge> },
            { head: t('common.currency'), cell: (e) => <N>{e.currency}</N> },
            { head: t('common.source'), cell: (e) => <span title={date(e.retrieved_at)}>{code('fact_source', e.source_id)}</span> },
          ]} />}
        </Load>
      </Card>
      <p className="prose-w text-xs text-muted">{t('events.limits')}</p>
    </Page>
  )
}
