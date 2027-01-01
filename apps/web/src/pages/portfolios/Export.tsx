import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { download, useApi, useInvalidate, type ApiError } from '@/api/client'
import type { Portfolio } from '@/api/types'
import { useT } from '@/i18n'
import { Button, ErrorNote, Field, Input, Select, toast } from '@/ui'

const KINDS = ['statement', 'performance', 'transactions', 'realised', 'income'] as const

/** One portfolio as a file. The server makes it on request and keeps no copy. */
export function ExportForm({ portfolioId }: { portfolioId?: string }) {
  const { t, code, locale } = useT()
  const list = useApi<Portfolio[]>(portfolioId ? null : '/portfolios')
  const invalidate = useInvalidate()
  const [f, setF] = useState({ portfolio_id: portfolioId ?? '', kind: 'statement', format: 'xlsx', locale: locale as string, start: '', end: '' })
  const chosen = f.portfolio_id || list.data?.[0]?.id || ''
  const get = useMutation<string, ApiError>({ mutationFn: () => download('/exports', { ...f, portfolio_id: chosen, start: f.start || null, end: f.end || null }), onSuccess: (name) => { toast(t('exports.done', { name })); void invalidate('/me/entitlements') } })
  if (!portfolioId && list.data?.length === 0) return <p className="text-sm text-muted">{t('portfolio.none')}</p>
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); get.mutate() }}>
      <div className="grid gap-3 sm:grid-cols-2">
        {!portfolioId && <Field label={t('scope.portfolio')}><Select value={chosen} onChange={(v) => setF({ ...f, portfolio_id: v })} options={(list.data ?? []).map((p) => [p.id, p.name] as const)} /></Field>}
        <Field label={t('exports.kind')}><Select value={f.kind} onChange={(kind) => setF({ ...f, kind })} options={KINDS.map((k) => [k, code('export_kind', k)] as const)} /></Field>
        <Field label={t('exports.format')}><Select value={f.format} onChange={(format) => setF({ ...f, format })} options={[['xlsx', 'Excel (XLSX)'], ['csv', 'CSV'], ['pdf', 'PDF']]} /></Field>
        <Field label={t('settings.language')}><Select value={f.locale} onChange={(v) => setF({ ...f, locale: v })} options={[['en', 'English'], ['fa', 'فارسی']]} /></Field>
        {f.kind !== 'statement' && <Field label={t('field.start')}><Input type="date" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></Field>}
        {f.kind !== 'statement' && <Field label={t('field.end')}><Input type="date" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></Field>}
      </div>
      <p className="text-xs text-muted">{t('exports.note')}</p>
      <ErrorNote error={get.error} />
      <div><Button type="submit" busy={get.isPending} disabled={!chosen}>{t('exports.download')}</Button></div>
    </form>
  )
}
