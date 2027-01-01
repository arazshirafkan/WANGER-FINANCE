import { useState } from 'react'
import { query, useApi, type S } from '@/api/client'
import { useT } from '@/i18n'
import { useDate } from '@/i18n/format'
import { Badge, Card, Empty, Field, Input, Load, Page, Pager, Select } from '@/ui'

const TOPICS = ['monetary_policy', 'regulation', 'enforcement'] as const
export const PUBLISHERS = [['fed', 'Federal Reserve'], ['ecb', 'European Central Bank'], ['sec', 'U.S. Securities and Exchange Commission']] as const

export function Headlines({ rows }: { rows: S['NewsOut'][] }) {
  const { code } = useT()
  const date = useDate()
  return (
    <ul className="divide-y divide-line text-sm">
      {rows.map((n) => (
        <li key={n.id} className="py-2.5">
          {/* The publishers write in English; the title is shown as they wrote it. */}
          <a href={n.url} target="_blank" rel="noreferrer" lang="en" dir="ltr" className="font-medium underline decoration-line-strong underline-offset-4 hover:decoration-brass">{n.title}</a>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted"><bdi>{n.publisher}</bdi> · {date(n.published_at)} <Badge>{code('news_topic', n.topic)}</Badge></span>
        </li>
      ))}
    </ul>
  )
}

export function News() {
  const { t, code } = useT()
  const [f, setF] = useState({ q: '', topic: '', source_id: '' })
  const [offset, setOffset] = useState(0)
  const change = (p: Partial<typeof f>) => { setF({ ...f, ...p }); setOffset(0) }
  const q = useApi<S['Page_NewsOut_']>(`/news${query({ ...f, limit: 30, offset })}`, { placeholderData: (old) => old })
  return (
    <Page title={t('nav.news')} intro={t('news.intro')}>
      <Card>
        <div className="mb-3 grid gap-3 sm:grid-cols-3">
          <Field label={t('news.search')}><Input type="search" maxLength={60} value={f.q} onChange={(e) => change({ q: e.target.value })} /></Field>
          <Field label={t('news.topic')}><Select value={f.topic} onChange={(topic) => change({ topic })} options={[['', t('common.all')], ...TOPICS.map((x) => [x, code('news_topic', x)] as const)]} /></Field>
          <Field label={t('common.source')}><Select value={f.source_id} onChange={(source_id) => change({ source_id })} options={[['', t('common.all')], ...PUBLISHERS]} /></Field>
        </div>
        <Load q={q} empty={(d) => d.total === 0 && <Empty title={t('news.none')}>{t('news.none_body')}</Empty>}>{(d) => <><Headlines rows={d.items} /><Pager total={d.total} limit={30} offset={offset} onChange={setOffset} /></>}</Load>
      </Card>
      <p className="prose-w text-xs text-muted">{t('news.rights')}</p>
    </Page>
  )
}
