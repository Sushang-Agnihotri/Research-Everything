import { useEffect, useState } from 'react'
import { api, safeHref, when } from './api'
import DataTable from './DataTable'
import { Err, Page, Status, useData } from './ui'

export const FORMATS = ['pdf', 'docx', 'xlsx', 'csv', 'md', 'html', 'json']

export default function JobView({ id }: { id: string }) {
  const [live, setLive] = useState(true)
  const { data: job, error, reload } = useData<any>(`/jobs/${id}`, live ? 1200 : 0)
  const projects = useData<any[]>('/projects')
  const [msg, setMsg] = useState('')
  useEffect(() => { if (job) setLive(['queued', 'running'].includes(job.status)) }, [job?.status])
  if (!job) return <Page title="Research">{error ? <Err msg={error} /> : <p className="muted">Loading…</p>}</Page>
  const r = job.result
  const running = ['queued', 'running'].includes(job.status)
  const act = async (fn: () => Promise<unknown>, done = '') => {
    try { await fn(); setMsg(done); setLive(true); reload() } catch (e) { setMsg((e as Error).message) }
  }
  const num = (url: string) => (r?.sources ?? []).findIndex((s: any) => s.url === url) + 1

  return (
    <Page title={job.title} intro={`${job.kind} run started ${when(job.created)}`}
      actions={<div className="flex flex-wrap gap-2">
        {running ? <button className="btn" onClick={() => act(() => api(`/jobs/${id}/cancel`, 'POST'))}>Cancel</button>
          : <button className="btn" onClick={() => act(() => api(`/jobs/${id}/retry`, 'POST'))}>{job.status === 'interrupted' ? 'Resume' : 'Run again'}</button>}
        <button className="btn" onClick={() => act(() => api('/schedules', 'POST', { name: job.title, kind: job.kind, params: job.params, freq: 'daily', at: '08:00' }), 'Scheduled daily at 08:00. Change it under Scheduled research.')}>Schedule daily</button>
        <select className="field !w-auto" aria-label="Move to project" value={job.project_id ?? ''} onChange={(e) => act(() => api(`/jobs/${id}`, 'PATCH', { project_id: e.target.value }), 'Moved.')}>
          <option value="">No project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <button className="btn" onClick={() => confirm('Delete this research and its results?') && api(`/jobs/${id}`, 'DELETE').then(() => (location.hash = '#/'))}>Delete</button>
      </div>}>
      {msg && <p className="muted" role="status">{msg}</p>}
      <section className="sheet p-4">
        <div className="flex justify-between gap-3"><span><Status s={job.status} />: {job.stage}</span><span className="muted">{job.progress}%</span></div>
        <div className="mt-2 h-1.5 rounded" style={{ background: 'var(--line)' }} role="progressbar" aria-valuenow={job.progress}>
          <div className="h-full rounded transition-all" style={{ width: `${job.progress}%`, background: 'var(--teal)' }} />
        </div>
        <Err msg={job.error} />
        {job.plan && <details className="mt-3" open={running}><summary className="cursor-pointer font-semibold">Research plan</summary>
          <ul className="muted ml-5 list-disc">
            <li>Searches: {job.plan.queries?.join(' | ')}</li>
            {job.plan.criteria?.length > 0 && <li>Criteria: {job.plan.criteria.join('; ')}</li>}
            {job.plan.needed?.length > 0 && <li>Information needed: {job.plan.needed.join(', ')}</li>}
          </ul></details>}
        <details className="mt-2" open={running}><summary className="cursor-pointer font-semibold">Activity ({job.events.length})</summary>
          <ol className="mt-1 max-h-52 overflow-auto text-xs">{job.events.map((e: any, i: number) => <li key={i} className="muted break-all" style={e.level !== 'info' ? { color: 'var(--bad)' } : undefined}>{e.msg}</li>)}</ol>
        </details>
      </section>

      {r && <>
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">Download</span>
          {FORMATS.map((f) => <a key={f} className="btn uppercase no-underline" style={{ color: 'var(--ink)' }} href={`/api/jobs/${id}/export/${f}`}>{f}</a>)}
        </div>
        <section className="sheet p-5">
          <h2 className="text-xl font-semibold">Summary</h2>
          <p className="mt-2 max-w-[75ch] whitespace-pre-wrap font-serif text-base leading-relaxed">{r.summary}</p>
        </section>
        {r.findings?.length > 0 && <section className="sheet p-5">
          <h2 className="text-xl font-semibold">Findings</h2>
          <ol className="mt-3 flex flex-col gap-4">
            {r.findings.map((f: any, i: number) => (
              <li key={i} className="max-w-[80ch] border-t pt-3" style={{ borderColor: 'var(--line)' }}>
                <p className="font-serif text-base leading-relaxed">{f.text} {f.sources.map((s: string) => num(s) ? <a key={s} href={safeHref(s)} target="_blank" rel="noopener noreferrer" className="align-super text-xs">[{num(s)}]</a> : <span key={s} className="muted text-xs">({s}) </span>)}</p>
                <div className="mt-1 flex flex-wrap items-center gap-3 text-xs">
                  <span className="font-semibold" style={{ color: /Unverified|Conflicting/.test(f.confidence) ? 'var(--bad)' : 'var(--teal)' }}>{f.confidence}</span>
                  {job.project_id && <button className="cursor-pointer underline" onClick={() => act(() => api('/items', 'POST', { project_id: job.project_id, type: 'finding', title: f.text.slice(0, 120), content: f.text, url: safeHref(f.sources[0]) ?? '' }), 'Finding saved to project.')}>Save to project</button>}
                </div>
                {f.evidence.length > 0 && <details className="mt-1"><summary className="muted cursor-pointer text-xs">Show evidence</summary>
                  {f.evidence.map((e: any, k: number) => <blockquote key={k} className="mt-2 font-serif"><mark>{e.quote}</mark><div className="muted break-all font-sans text-xs">{e.url}</div></blockquote>)}
                </details>}
              </li>
            ))}
          </ol>
        </section>}
        {r.tables.filter((t: any) => t.rows.length).map((t: any) => <DataTable key={t.name} table={t} />)}
        {r.bibliography?.length > 0 && <section className="sheet p-5"><h2 className="text-xl font-semibold">Bibliography</h2><ol className="ml-5 mt-2 list-decimal font-serif">{r.bibliography.map((b: string) => <li key={b}>{b}</li>)}</ol></section>}
        {r.sources.length > 0 && <section className="sheet p-5"><h2 className="text-xl font-semibold">Sources</h2>
          <ol className="ml-6 mt-2 list-decimal">{r.sources.map((s: any, i: number) => <li key={i} className="mb-1">{safeHref(s.url) ? <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a> : s.title}<span className="muted text-xs"> accessed {s.accessed}{s.authoritative ? ', authoritative domain' : ''}</span></li>)}</ol></section>}
        {r.limitations.length > 0 && <section className="sheet p-5"><h2 className="text-xl font-semibold">Limitations and missing information</h2><ul className="muted ml-5 mt-2 list-disc">{r.limitations.map((l: string) => <li key={l} className="break-words">{l}</li>)}</ul></section>}
      </>}
    </Page>
  )
}
