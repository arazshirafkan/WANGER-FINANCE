import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave } from '@/api/client'
import type { CalcField, CalcResult, Calculator } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPrice } from '@/i18n/format'
import { Button, Card, Check, ErrorNote, Field, IconButton, Input, Load, N, Num, Page, Stat, Stats, Table } from '@/ui'

type Row = Record<string, string>

function Value({ kind, value }: { kind: string; value: CalcResult['value'] }) {
  const { t } = useT()
  if (value === null || typeof value !== 'string') return <N>—</N>
  if (kind === 'flag') return <>{t(value === '1' ? 'common.yes' : 'common.no')}</>
  return <N>{kind === 'percent' ? `${formatNumber(value, { maximumFractionDigits: 2 })}%` : kind === 'money' ? (Math.abs(Number(value)) < 1 ? formatPrice(value) : formatMoney(value)) : formatNumber(value, { maximumFractionDigits: kind === 'rate' ? 6 : 4 })}</N>
}

function FieldInput({ f, value, onChange, label }: { f: CalcField; value: string; onChange: (v: string) => void; label?: string }) {
  const props = { required: !f.optional, 'aria-label': label, value }
  return f.kind === 'text' || f.kind === 'date' ? <Input {...props} type={f.kind} maxLength={60} onChange={(e) => onChange(e.target.value)} /> : <Num {...props} onChange={onChange} />
}

function Results({ rows }: { rows: CalcResult[] }) {
  const { code } = useT()
  return (
    <div className="grid gap-4">
      <Stats>{rows.filter((r) => r.kind !== 'rows').map((r) => <Stat key={r.key} label={code('calc_result', r.key)}><Value kind={r.kind} value={r.value} /></Stat>)}</Stats>
      {rows.filter((r) => r.kind === 'rows').map((r) => {
        const list = r.value as Row[]
        return <Table key={r.key} caption={code('calc_result', r.key)} rows={list} id={(_, i) => String(i)} columns={Object.keys(list[0] ?? {}).map((k) => ({ head: code('calc_field', k), end: k !== 'name', cell: (x: Row) => (k === 'name' ? x[k] : <Value kind={k === 'share' ? 'percent' : 'money'} value={x[k] ?? null} />) }))} />
      })}
    </div>
  )
}

function Form({ c }: { c: Calculator }) {
  const { t, code } = useT()
  const [f, setF] = useState<Record<string, string | Row[]>>(() => Object.fromEntries(c.fields.map((x) => [x.name, x.example])))
  const run = useSave<{ results: CalcResult[] }>([])
  const label = (x: CalcField) => `${code('calc_field', x.name)}${x.kind === 'percent' ? ' (%)' : ''}`
  const set = (k: string, v: string | Row[]) => { setF({ ...f, [k]: v }); run.reset() }
  const clean = () => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== '').map(([k, v]) => [k, typeof v === 'string' ? v : v.map((r) => Object.fromEntries(Object.entries(r).filter(([, x]) => x !== '')))]))
  return (
    <Card title={code('calc', c.name)} note={code('calc_help', c.name)}>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); run.mutate({ path: `/calculators/${c.name}`, body: { values: clean() } }) }}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {c.fields.filter((x) => x.kind !== 'rows').map((x) => x.kind === 'flag' ? <div key={x.name} className="self-end"><Check label={label(x)} checked={f[x.name] === '1'} onChange={(e) => set(x.name, e.target.checked ? '1' : '0')} /></div>
            : <Field key={x.name} label={label(x)} hint={x.optional ? t('common.optional') : undefined}><FieldInput f={x} value={f[x.name] as string} onChange={(v) => set(x.name, v)} /></Field>)}
        </div>
        {c.fields.filter((x) => x.kind === 'rows').map((x) => {
          const rows = f[x.name] as Row[]
          return (
            <fieldset key={x.name} className="grid gap-2">
              <legend className="mb-1 text-sm font-medium">{label(x)}</legend>
              {rows.map((r, i) => (
                <div key={i} className="flex flex-wrap items-end gap-2">
                  {x.columns.map((col) => <Field key={col.name} label={label(col)} className="w-36 flex-1"><FieldInput f={col} value={r[col.name] ?? ''} onChange={(v) => set(x.name, rows.map((o, j) => (j === i ? { ...o, [col.name]: v } : o)))} /></Field>)}
                  <IconButton label={t('calculators.remove_row', { n: i + 1 })} disabled={rows.length === 1} onClick={() => set(x.name, rows.filter((_, j) => j !== i))}><Trash2 size={16} /></IconButton>
                </div>
              ))}
              <div><Button variant="secondary" disabled={rows.length >= 200} onClick={() => set(x.name, [...rows, Object.fromEntries(x.columns.map((col) => [col.name, '']))])}><Plus size={16} aria-hidden />{t('calculators.add_row')}</Button></div>
            </fieldset>
          )
        })}
        <ErrorNote error={run.error} />
        <div><Button type="submit" busy={run.isPending}>{t('decisions.calculate')}</Button></div>
      </form>
      {run.data && <div role="status" className="mt-4 border-t border-line pt-4"><Results rows={run.data.results} /></div>}
      <details className="mt-4 border-t border-line pt-3 text-sm">
        <summary className="min-h-10 cursor-pointer py-2 font-medium">{t('calculators.formula')}</summary>
        <p className="num mb-3 overflow-x-auto !whitespace-pre-wrap" dir="ltr" lang="en">{c.formula}</p>
        <p className="mb-2 text-muted">{t('calculators.example')}</p>
        <Results rows={c.example} />
      </details>
    </Card>
  )
}

export function Calculators() {
  const { t, code } = useT()
  const [params, setParams] = useSearchParams()
  const q = useApi<Calculator[]>('/calculators', { staleTime: Infinity })
  return (
    <Page title={t('nav.calculators')} intro={t('calculators.intro')}>
      <Load q={q}>
        {(list) => {
          const c = list.find((x) => x.name === params.get('c')) ?? list[0]!
          return (
            <div className="grid items-start gap-5 lg:grid-cols-[16rem_minmax(0,1fr)]">
              <nav aria-label={t('nav.calculators')} className="rounded-lg border border-line bg-surface p-2">
                <ul className="grid sm:max-lg:grid-cols-3">{list.map((x) => <li key={x.name}><button type="button" aria-current={x.name === c.name || undefined} onClick={() => setParams({ c: x.name }, { replace: true })} className={`min-h-10 w-full rounded-md px-3 text-start text-sm hover:bg-raised ${x.name === c.name ? 'bg-raised font-semibold' : ''}`}>{code('calc', x.name)}</button></li>)}</ul>
              </nav>
              <Form key={c.name} c={c} />
            </div>
          )
        }}
      </Load>
      <p className="prose-w text-xs text-muted">{t('calculators.limits')}</p>
    </Page>
  )
}
