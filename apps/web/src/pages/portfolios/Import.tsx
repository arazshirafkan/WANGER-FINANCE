import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Portfolio } from '@/api/types'
import { usePrefs, useT } from '@/i18n'
import { formatMoney, formatNumber, useDate } from '@/i18n/format'
import { Badge, Button, Card, Check, ConfirmButton, ErrorNote, Field, LinkButton, Load, N, Notice, Page, Select, Stat, Stats, Table, toast } from '@/ui'
import { asOptions, CURRENCIES } from '../shared'

interface Report {
  total: number; valid: number; invalid: number; duplicates: number; types: Record<string, number>; errors: { line: number; errors: { field: string; code: string; value: string }[] }[]
  possible: boolean; problem?: { code: string; params: Record<string, unknown> }; created_instruments?: string[]
  impact?: { currency: string; cash_before: string; cash_after: string; realised_before: string; realised_after: string; holdings: { symbol: string; before: string; after: string }[] }
}

/** Upload, match the columns, see the exact effect, then import. A finished import can be undone. */
export function ImportTransactions() {
  const { id } = useParams()
  const { t, code } = useT()
  const date = useDate()
  const { timezone } = usePrefs()
  const go = useNavigate()
  const base = `/portfolios/${id}`
  const portfolio = useApi<Portfolio>(base)
  const batches = useApi<S['BatchOut'][]>(`${base}/imports`)
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [o, setO] = useState({ date_format: 'auto', decimal_comma: false, create_missing_class: '', create_missing_currency: 'USD' })
  const [skip, setSkip] = useState(false)
  const touched = ['/portfolios', '/wealth', '/instruments', '/me/entitlements']
  const check = useSave<Report>([])
  const upload = useSave<S['TransactionUploadOut']>([], (u) => { setMapping(u.mapping); check.reset() })
  const commit = useSave<{ imported: number }>(touched, (r) => { toast(t('tximport.done', { n: r.imported })); go(`${base}?tab=transactions`) })
  const undo = useSave<{ removed: number }>(touched, (r) => toast(t('tximport.undone', { n: r.removed })))
  const file = upload.data
  const body = { mapping: Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)), date_format: o.date_format, decimal_comma: o.decimal_comma, timezone, ...(o.create_missing_class ? { create_missing_class: o.create_missing_class, create_missing_currency: o.create_missing_currency } : {}) }
  const change = (f: () => void) => { f(); check.reset() }
  const r = check.data
  const problem = r?.problem
  return (
    <Page title={t('tximport.title')} intro={t('tximport.intro')} actions={<LinkButton to={base} variant="secondary">{portfolio.data?.name ?? t('nav.portfolio')}</LinkButton>}>
      <Card title={t('import.step1')}>
        <Field label={t('tximport.file')} hint={t('tximport.file_hint')}><input type="file" accept=".csv,.xlsx,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="text-sm" onChange={(e) => { const x = e.target.files?.[0]; if (!x) return; const form = new FormData(); form.set('file', x); upload.mutate({ path: `${base}/imports`, body: form }) }} /></Field>
        <ErrorNote error={upload.error} />
      </Card>
      {file && (
        <Card title={t('import.step2')} note={t('import.rows', { n: file.rows })}>
          <Table caption={t('import.preview')} rows={file.sample} id={(_, i) => String(i)} columns={file.header.map((c, i) => ({ head: c, cell: (row: string[]) => <N>{row[i]}</N> }))} />
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {file.fields.map((f) => <Field key={f} label={`${code('field', f)}${file.required.includes(f) ? ' *' : ''}`}><Select value={mapping[f] ?? ''} onChange={(v) => change(() => setMapping({ ...mapping, [f]: v }))} options={[['', t('import.not_mapped')], ...asOptions(file.header)]} /></Field>)}
          </div>
          <div className="mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label={t('import.dates')} hint={t('import.dates_hint')}><Select value={o.date_format} onChange={(v) => change(() => setO({ ...o, date_format: v }))} options={[['auto', 'YYYY-MM-DD'], ['dmy', 'DD/MM/YYYY'], ['mdy', 'MM/DD/YYYY']]} /></Field>
            <Field label={t('import.missing')} hint={t('import.missing_hint')}><Select value={o.create_missing_class} onChange={(v) => change(() => setO({ ...o, create_missing_class: v }))} options={[['', t('import.missing_reject')], ...(['stock', 'etf', 'crypto', 'commodity', 'future'] as const).map((a) => [a, code('asset', a)] as const)]} /></Field>
            {o.create_missing_class && <Field label={t('common.currency')}><Select value={o.create_missing_currency} onChange={(v) => change(() => setO({ ...o, create_missing_currency: v }))} options={asOptions(CURRENCIES)} /></Field>}
            <div><Check label={t('import.comma')} checked={o.decimal_comma} onChange={(e) => change(() => setO({ ...o, decimal_comma: e.target.checked }))} /><p className="text-xs text-muted">{t('import.zone', { zone: timezone })}</p></div>
          </div>
          <p className="mt-3 text-xs text-muted">{t('tximport.types')}</p>
          <div className="mt-4 grid gap-3"><ErrorNote error={check.error} /><div><Button variant="secondary" busy={check.isPending} disabled={file.required.some((f) => !mapping[f])} onClick={() => check.mutate({ path: `${base}/imports/${file.id}/preview`, body })}>{t('import.validate')}</Button></div></div>
        </Card>
      )}
      {file && r && (
        <Card title={t('import.step3')}>
          <Stats><Stat label={t('import.valid')}><N>{r.valid}</N></Stat><Stat label={t('import.invalid')}><N>{r.invalid}</N></Stat><Stat label={t('import.duplicates')}><N>{r.duplicates}</N></Stat></Stats>
          <div className="mt-4 grid gap-4">
            {Object.keys(r.types).length > 0 && <p className="flex flex-wrap gap-2 text-sm">{Object.entries(r.types).map(([k, n]) => <Badge key={k}>{code('tx', k)}: {n}</Badge>)}</p>}
            {problem && <Notice tone="bad" role="alert">{code('error', problem.code, problem.params)} {problem.params.reason != null && code('error', String(problem.params.reason), problem.params)}</Notice>}
            {r.impact && r.valid > 0 && (
              <div className="grid gap-2">
                <h3 className="text-sm font-medium">{t('tximport.effect')}</h3>
                <Table caption={t('tximport.effect')} rows={[...r.impact.holdings.map((h) => ({ name: h.symbol, before: formatNumber(h.before), after: formatNumber(h.after) })), { name: t('portfolio.cash'), before: formatMoney(r.impact.cash_before, r.impact.currency), after: formatMoney(r.impact.cash_after, r.impact.currency) }, { name: t('portfolio.realised'), before: formatMoney(r.impact.realised_before, r.impact.currency), after: formatMoney(r.impact.realised_after, r.impact.currency) }]} id={(x) => x.name} columns={[{ head: t('common.name'), cell: (x) => x.name }, { head: t('tximport.before'), end: true, cell: (x) => <N>{x.before}</N> }, { head: t('tximport.after'), end: true, cell: (x) => <N>{x.after}</N> }]} />
                {!!r.created_instruments?.length && <p className="text-xs text-muted">{t('tximport.creates', { list: r.created_instruments.join(', ') })}</p>}
              </div>
            )}
            {r.errors.length > 0 && (
              <div className="grid gap-3">
                <Table caption={t('import.errors')} rows={r.errors.slice(0, 50)} id={(x) => String(x.line)} columns={[{ head: t('import.line'), cell: (x) => <N>{x.line}</N> }, { head: t('import.problem'), cell: (x) => x.errors.map((e, i) => <div key={i}>{code('field', e.field)}: {code('row_error', e.code)} {e.value && <N>({e.value})</N>}</div>) }]} />
                <Check label={t('import.skip')} checked={skip} onChange={(e) => setSkip(e.target.checked)} />
              </div>
            )}
            {r.valid === 0 && <Notice tone="warn">{t('import.nothing')}</Notice>}
            <ErrorNote error={commit.error} />
            <div><Button busy={commit.isPending} disabled={!r.possible || r.valid === 0 || (r.invalid > 0 && !skip)} onClick={() => commit.mutate({ path: `${base}/imports/${file.id}/commit`, body: { ...body, skip_invalid: skip } })}>{t('tximport.commit', { n: r.valid })}</Button></div>
          </div>
        </Card>
      )}
      <Card title={t('tximport.history')} note={t('tximport.history_note')}>
        <ErrorNote error={undo.error} />
        <Load q={batches} empty={<p className="text-sm text-muted">{t('tximport.no_history')}</p>}>
          {(rows) => <Table caption={t('tximport.history')} rows={rows} id={(b) => b.id} columns={[
            { head: t('tximport.file'), cell: (b) => <span dir="ltr">{b.filename}</span> }, { head: t('tx.when'), cell: (b) => date(b.finished_at ?? b.created_at) }, { head: t('tximport.count'), end: true, cell: (b) => <N>{formatNumber((b.report as { imported?: number }).imported)}</N> },
            { head: t('common.status'), cell: (b) => <Badge tone={b.status === 'completed' ? 'good' : 'neutral'}>{code('batch', b.status)}</Badge> },
            { head: t('common.actions'), end: true, cell: (b) => b.status === 'completed' && <ConfirmButton label={t('tximport.undo')} title={t('tximport.undo_title')} body={t('tximport.undo_body')} onConfirm={() => undo.mutate({ path: `${base}/imports/${b.id}/rollback` })} /> },
          ]} />}
        </Load>
      </Card>
    </Page>
  )
}
