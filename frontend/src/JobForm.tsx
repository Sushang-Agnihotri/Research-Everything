import { useState, type FormEvent, type ReactNode } from 'react'
import { api } from './api'
import { Err } from './ui'

export type FieldDef = { name: string; label: string; type?: 'text' | 'number' | 'textarea' | 'select' | 'check'; placeholder?: string; options?: [string, string][]; lines?: boolean; wide?: boolean }

export default function JobForm({ kind, fields, submit, initial = {}, extra }: { kind: string; fields: FieldDef[]; submit: string; initial?: Record<string, any>; extra?: (values: any, set: (v: any) => void) => ReactNode }) {
  const [values, set] = useState<Record<string, any>>(initial)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const run = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError('')
    const params: Record<string, any> = { ...values }
    for (const f of fields) if (f.lines) params[f.name] = String(values[f.name] ?? '').split(f.name === 'fields' ? /[,\n]/ : /\n/).map((s) => s.trim()).filter(Boolean)
    try { location.hash = `#/job/${(await api('/jobs', 'POST', { kind, params })).id}` }
    catch (err) { setError((err as Error).message); setBusy(false) }
  }
  return (
    <form onSubmit={run} className="sheet grid gap-3 p-5 md:grid-cols-3">
      {fields.map((f) => (
        <label key={f.name} className={`lbl ${f.wide || f.type === 'textarea' ? 'md:col-span-3' : ''} ${f.type === 'check' ? '!flex-row items-center gap-2' : ''}`}>
          {f.type !== 'check' && f.label}
          {f.type === 'textarea' ? <textarea className="field" rows={4} placeholder={f.placeholder} value={values[f.name] ?? ''} onChange={(e) => set({ ...values, [f.name]: e.target.value })} />
            : f.type === 'select' ? <select className="field" value={values[f.name] ?? ''} onChange={(e) => set({ ...values, [f.name]: e.target.value })}>{f.options!.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              : f.type === 'check' ? <><input type="checkbox" checked={!!values[f.name]} onChange={(e) => set({ ...values, [f.name]: e.target.checked })} />{f.label}</>
                : <input className="field" type={f.type ?? 'text'} min={f.type === 'number' ? 1 : undefined} placeholder={f.placeholder} value={values[f.name] ?? ''} onChange={(e) => set({ ...values, [f.name]: e.target.value })} />}
        </label>
      ))}
      <div className="flex flex-wrap items-center gap-3 md:col-span-3">
        <button className="btn btn-primary" disabled={busy}>{submit}</button>
        {extra?.(values, set)}
        <Err msg={error} />
      </div>
    </form>
  )
}
