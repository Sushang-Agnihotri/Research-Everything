import { useState } from 'react'
import { api, safeHref, when, type Job } from './api'
import JobForm, { type FieldDef } from './JobForm'
import { FORMATS } from './JobView'
import { Empty, Err, JobList, Page, useData } from './ui'

const limit = (label: string): FieldDef => ({ name: 'limit', label, type: 'number', placeholder: '10' })
const since: FieldDef = { name: 'timelimit', label: 'Published', type: 'select', options: [['', 'Any time'], ['d', 'Past day'], ['w', 'Past week'], ['m', 'Past month'], ['y', 'Past year']] }
const region: FieldDef = { name: 'region', label: 'Region', type: 'select', options: [['', 'Default'], ['in-en', 'India'], ['us-en', 'United States'], ['uk-en', 'United Kingdom'], ['cn-zh', 'China'], ['de-de', 'Germany'], ['fr-fr', 'France']] }
const site: FieldDef = { name: 'site', label: 'Only this domain', placeholder: 'gov.in' }

function History({ kind }: { kind: string }) {
  const { data, error } = useData<Job[]>(`/jobs?kind=${kind}&limit=15`, 4000)
  return <><h2 className="mt-2 text-xl font-semibold">Previous runs</h2><Err msg={error} /><JobList jobs={data} empty="Nothing run yet. Fill in the form above to start." /></>
}

type JobPageProps = { kind: string; title: string; intro: string; fields: FieldDef[]; submit: string }
function JobPage({ kind, title, intro, fields, submit }: JobPageProps) {
  return <Page title={title} intro={intro}><JobForm key={kind} kind={kind} fields={fields} submit={submit} /><History kind={kind} /></Page>
}

const TEMPLATES: [string, string][] = [
  ['Company profile', 'Company profile of [name]: what it does, products, locations, leadership and recent news'],
  ['Market overview', 'Market overview of [industry] in [country]: main players, trends, regulations and risks'],
  ['Product comparison', 'Compare [product A] and [product B]: features, pricing, limitations and user complaints'],
  ['Competitor analysis', 'Competitors of [company or product]: what each offers, pricing and how they differ'],
  ['Technical question', 'How does [technology] work, when should it be used, and what are the alternatives'],
  ['Supplier search', 'Suppliers of [item] in [location]: who they are, what they publish about quality and contact details'],
]

export function Research() {
  const [query, setQuery] = useState('')
  return (
    <Page title="AI research" intro="Describe what you need to know. The app plans searches, reads the pages, checks quotes against the sources and tells you what it could not find.">
      <div className="flex flex-wrap items-center gap-2"><span className="muted">Start from a template and replace the parts in [brackets]</span>
        {TEMPLATES.map(([name, text]) => <button key={name} type="button" className="btn" onClick={() => setQuery(text)}>{name}</button>)}</div>
      <JobForm key={query} kind="research" submit="Start research" initial={{ query }}
        fields={[{ name: 'query', label: 'Research objective', type: 'textarea', placeholder: 'Benefits and limits of heat pumps in cold climates' }, limit('Sources to read'), since, region, site]} />
      <History kind="research" />
    </Page>
  )
}
export const Company = () => <Page title="Company intelligence" intro="Find companies and collect only what they publish: website, contacts, address and registration numbers.">
  <JobForm kind="company" submit="Find companies" fields={[
    { name: 'query', label: 'Industry, product or company', placeholder: 'solar panel manufacturers', wide: true },
    { name: 'location', label: 'Location', placeholder: 'City, state or country' }, limit('How many companies'), region,
    { name: 'urls', label: 'Or profile these websites instead of searching (one per line)', type: 'textarea', lines: true }]} />
  <History kind="company" />
</Page>

export function Extractor() {
  const templates = useData<any[]>('/templates')
  const [name, setName] = useState('')
  return (
    <Page title="Data extractor" intro="Pull the same columns from many pages. A value is filled only when it appears on that page.">
      <JobForm kind="extract" submit="Extract" initial={{ fields: 'company name, email, phone, address' }}
        fields={[{ name: 'urls', label: 'Web addresses, one per line', type: 'textarea', lines: true, placeholder: 'https://example.com/contact' },
        { name: 'fields', label: 'Columns, comma separated', lines: true, wide: true }, { name: 'render', label: 'Load pages in a browser (needs Playwright)', type: 'check' }]}
        extra={(v, set) => <span className="flex flex-wrap items-center gap-2">
          <select className="field !w-auto" aria-label="Load template" value="" onChange={(e) => set({ ...v, fields: e.target.value })}><option value="">Load template</option>{templates.data?.map((t) => <option key={t.id} value={t.fields}>{t.name}</option>)}</select>
          <input className="field !w-40" placeholder="Template name" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="button" className="btn" disabled={!name || !v.fields} onClick={async () => { await api('/templates', 'POST', { name, fields: v.fields }); setName(''); templates.reload() }}>Save template</button>
        </span>} />
      <History kind="extract" />
    </Page>
  )
}

export const Crawler = () => <JobPage kind="crawl" title="Website crawler" submit="Start crawl"
  intro="Read a site page by page, collecting text, contacts and tables. robots.txt and your crawl delay are respected."
  fields={[{ name: 'url', label: 'Starting address', placeholder: 'https://example.com', wide: true }, limit('Maximum pages'),
  { name: 'depth', label: 'Link depth (0 to 5)', type: 'number', placeholder: '2' }, { name: 'render', label: 'Load pages in a browser (needs Playwright)', type: 'check' }]} />

export const Product = () => <JobPage kind="product" title="Product research" submit="Compare products"
  intro="Compare products and suppliers. Every price shows its source and the date it was seen."
  fields={[{ name: 'query', label: 'Product or market', placeholder: 'mechanical keyboard under 100 dollars', wide: true }, limit('Pages to read'), since, region]} />

export function Academic() {
  const [tab, setTab] = useState<'academic' | 'github'>('academic')
  return (
    <Page title="Academic and technical research" intro="Search scholarly databases for papers, or GitHub for repositories.">
      <div className="flex gap-2">{(['academic', 'github'] as const).map((t) => <button key={t} className={`btn ${tab === t ? 'btn-primary' : ''}`} onClick={() => setTab(t)}>{t === 'academic' ? 'Papers' : 'GitHub repositories'}</button>)}</div>
      <JobForm key={tab} kind={tab} submit={tab === 'academic' ? 'Search papers' : 'Search repositories'}
        fields={[{ name: 'query', label: 'Topic', wide: true, placeholder: tab === 'academic' ? 'battery degradation in electric vehicles' : 'web crawler language:python' }, limit('Results')]} />
      <History kind={tab} />
    </Page>
  )
}

export function Search() {
  const settings = useData<any>('/settings')
  const [f, set] = useState({ query: '', vertical: 'web', provider: '', timelimit: '', region: '', site: '' })
  const [res, setRes] = useState<any>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const select = (k: keyof typeof f, label: string, options: [string, string][]) =>
    <label className="lbl">{label}<select className="field" value={f[k]} onChange={(e) => set({ ...f, [k]: e.target.value })}>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
  return (
    <Page title="Web search" intro="Search directly, without running a research job.">
      <form className="sheet grid gap-3 p-5 md:grid-cols-5" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setError('')
        try { setRes(await api('/search', 'POST', f)) } catch (err) { setError((err as Error).message); setRes(undefined) }
        setBusy(false)
      }}>
        <label className="lbl md:col-span-5">Search for<input className="field" required value={f.query} onChange={(e) => set({ ...f, query: e.target.value })} /></label>
        {select('vertical', 'Type', [['web', 'Web'], ['news', 'News'], ['images', 'Images'], ['videos', 'Videos']])}
        {select('provider', 'Provider', [['', 'All enabled'], ...((settings.data?.search_providers ?? []).map((p: string) => [p, p]))] as [string, string][])}
        {select('timelimit', since.label, since.options!)}
        {select('region', region.label, region.options!)}
        <label className="lbl">{site.label}<input className="field" placeholder={site.placeholder} value={f.site} onChange={(e) => set({ ...f, site: e.target.value })} /></label>
        <div className="md:col-span-5"><button className="btn btn-primary" disabled={busy}>{busy ? 'Searching…' : 'Search'}</button></div>
      </form>
      <Err msg={error} />
      {res?.warnings.map((w: string) => <Err key={w} msg={w} />)}
      {res && !res.results.length && <Empty>No results. Try fewer words or another provider.</Empty>}
      {res?.results.map((h: any) => (
        <article key={h.url} className="flex max-w-[80ch] gap-3">
          {safeHref(h.image) && <img src={h.image} alt="" className="h-20 w-28 rounded object-cover" referrerPolicy="no-referrer" />}
          <div className="min-w-0"><a href={safeHref(h.url)} target="_blank" rel="noopener noreferrer" className="font-serif text-lg">{h.title}</a>
            <div className="muted truncate text-xs">{h.url} {h.date}</div><p>{h.snippet}</p></div>
        </article>
      ))}
    </Page>
  )
}

export function Documents() {
  const { data: docs, error, reload } = useData<any[]>('/documents')
  const [picked, setPicked] = useState<string[]>([])
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    const form = new FormData()
    Array.from(files).forEach((f) => form.append('files', f))
    setBusy(true); setMsg('Reading files…')
    try {
      const out = await api<any[]>('/documents', 'POST', form)
      setMsg(out.filter((d) => d.status === 'failed').map((d) => `${d.name}: ${d.error}`).join(' | ') || `${out.length} file(s) added.`)
    } catch (e) { setMsg((e as Error).message) }
    setBusy(false); reload()
  }
  return (
    <Page title="Documents" intro="PDF, Word, Excel, PowerPoint, CSV, text and images. Files stay on this computer unless you have set up a cloud AI provider.">
      <label className="sheet flex cursor-pointer flex-col items-center gap-2 !border-dashed p-8" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files) }}>
        <strong>{busy ? 'Reading…' : 'Drop files here or choose them'}</strong>
        <input type="file" multiple disabled={busy} onChange={(e) => upload(e.target.files)} />
      </label>
      {msg && <p role="status">{msg}</p>}<Err msg={error} />
      {docs && !docs.length && <Empty>No documents yet. Add some above, then ask questions across them.</Empty>}
      {!!docs?.length && <ul className="sheet p-3">{docs.map((d) => (
        <li key={d.id} className="flex items-center gap-3 py-1">
          <input type="checkbox" aria-label={`Select ${d.name}`} disabled={d.status !== 'ready'} checked={picked.includes(d.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, d.id] : picked.filter((x) => x !== d.id))} />
          <span className="mr-auto break-all">{d.name} <span className="muted text-xs">{d.status === 'ready' ? `${d.pages} page(s)` : d.error}</span></span>
          <button className="btn" onClick={async () => { if (confirm(`Delete ${d.name}?`)) { await api(`/documents/${d.id}`, 'DELETE'); setPicked(picked.filter((x) => x !== d.id)); reload() } }}>Delete</button>
        </li>))}</ul>}
      <p className="muted">{picked.length ? `${picked.length} selected.` : 'With nothing selected, all documents are used.'}</p>
      <JobForm kind="documents" key={picked.join()} submit="Run" initial={{ mode: 'ask', doc_ids: picked }}
        fields={[{ name: 'mode', label: 'Task', type: 'select', options: [['ask', 'Answer a question'], ['summarize', 'Summarize'], ['compare', 'Compare']] },
        { name: 'query', label: 'Question', wide: true, placeholder: 'What delivery time was quoted?' }]} />
      <History kind="documents" />
    </Page>
  )
}

export function Projects() {
  const { data, error, reload } = useData<any[]>('/projects')
  const [name, setName] = useState('')
  const [open, setOpen] = useState('')
  const project = data?.find((p) => p.id === open)
  return (
    <Page title="Research projects" intro="Keep runs, notes, links and findings together.">
      <form className="flex gap-2" onSubmit={async (e) => { e.preventDefault(); const r = await api('/projects', 'POST', { name }); setName(''); await reload(); setOpen(r.id) }}>
        <input className="field max-w-xs" required placeholder="New project name" value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn btn-primary">Create project</button>
      </form>
      <Err msg={error} />
      {data && !data.length && <Empty>No projects yet. Create one, then move research runs into it.</Empty>}
      <div className="flex flex-wrap gap-2">{data?.map((p) => <button key={p.id} className={`btn ${open === p.id ? 'btn-primary' : ''}`} onClick={() => setOpen(p.id)}>{p.name} ({p.jobs})</button>)}</div>
      {project && <ProjectDetail key={project.id} project={project} changed={() => reload()} />}
    </Page>
  )
}

function ProjectDetail({ project, changed }: { project: any; changed: () => void }) {
  const items = useData<any[]>(`/projects/${project.id}/items`)
  const jobs = useData<Job[]>(`/jobs?project_id=${project.id}`)
  const [p, setP] = useState({ name: project.name, tags: project.tags, notes: project.notes })
  const [item, setItem] = useState({ url: '', content: '', tags: '' })
  const [msg, setMsg] = useState('')
  return (
    <>
      <section className="sheet grid gap-3 p-4">
        <label className="lbl">Name<input className="field" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></label>
        <label className="lbl">Tags<input className="field" value={p.tags} onChange={(e) => setP({ ...p, tags: e.target.value })} /></label>
        <label className="lbl">Notes<textarea className="field" rows={4} value={p.notes} onChange={(e) => setP({ ...p, notes: e.target.value })} /></label>
        <div className="flex items-center gap-2"><button className="btn btn-primary" onClick={async () => { await api(`/projects/${project.id}`, 'PUT', p); setMsg('Saved.'); changed() }}>Save project</button>
          <button className="btn" onClick={async () => { if (confirm('Delete this project and its saved items? Research runs are kept.')) { await api(`/projects/${project.id}`, 'DELETE'); changed() } }}>Delete project</button><span className="muted">{msg}</span></div>
      </section>
      <form className="flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); await api('/items', 'POST', { project_id: project.id, type: item.url ? 'url' : 'note', title: item.content.slice(0, 80) || item.url, ...item }); setItem({ url: '', content: '', tags: '' }); items.reload() }}>
        <input className="field !w-64" type="url" placeholder="Link (optional)" value={item.url} onChange={(e) => setItem({ ...item, url: e.target.value })} />
        <input className="field !w-72" placeholder="Note" value={item.content} onChange={(e) => setItem({ ...item, content: e.target.value })} />
        <button className="btn" disabled={!item.url && !item.content}>Save to project</button>
      </form>
      {items.data?.map((i) => <div key={i.id} className="sheet flex gap-3 p-3"><div className="mr-auto min-w-0"><span className="muted text-xs">{i.type}</span><p className="break-words">{i.content}</p>{safeHref(i.url) && <a className="break-all" href={i.url} target="_blank" rel="noopener noreferrer">{i.url}</a>}</div><button className="btn self-start" onClick={async () => { await api(`/items/${i.id}`, 'DELETE'); items.reload() }}>Remove</button></div>)}
      <h2 className="text-xl font-semibold">Runs in this project</h2>
      <JobList jobs={jobs.data} empty="Open a research run and choose this project from its menu." />
    </>
  )
}

export function Schedules() {
  const { data, error, reload } = useData<any[]>('/schedules', 5000)
  const [f, set] = useState({ name: '', kind: 'research', target: '', freq: 'daily', at: '08:00', every_minutes: 60 })
  const [msg, setMsg] = useState('')
  const isUrl = f.kind === 'monitor' || f.kind === 'price'
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); setMsg(''); reload() } catch (e) { setMsg((e as Error).message) } }
  return (
    <Page title="Scheduled research" intro="Schedules run while the app is running. Missed runs happen once at next start. Page monitors notify you only on a change.">
      <form className="sheet grid gap-3 p-5 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); act(async () => { await api('/schedules', 'POST', { name: f.name, kind: f.kind === 'price' ? 'monitor' : f.kind, params: isUrl ? { url: f.target, watch: f.kind === 'price' ? 'price' : '' } : { query: f.target }, freq: f.freq, at: f.at, every_minutes: f.every_minutes }); set({ ...f, name: '', target: '' }) }) }}>
        <label className="lbl">Name<input className="field" required value={f.name} onChange={(e) => set({ ...f, name: e.target.value })} /></label>
        <label className="lbl">Type<select className="field" value={f.kind} onChange={(e) => set({ ...f, kind: e.target.value })}><option value="research">Research update</option><option value="company">New companies</option><option value="github">GitHub repositories</option><option value="academic">New papers</option><option value="product">Product prices</option><option value="monitor">Watch a web page</option><option value="price">Watch a price on a page</option></select></label>
        <label className="lbl">{isUrl ? 'Page address' : 'What to search for'}<input className="field" required type={isUrl ? 'url' : 'text'} value={f.target} onChange={(e) => set({ ...f, target: e.target.value })} /></label>
        <label className="lbl">Repeat<select className="field" value={f.freq} onChange={(e) => set({ ...f, freq: e.target.value })}><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="interval">Every N minutes</option></select></label>
        {f.freq === 'interval' ? <label className="lbl">Minutes (at least 5)<input className="field" type="number" min={5} value={f.every_minutes} onChange={(e) => set({ ...f, every_minutes: +e.target.value })} /></label>
          : <label className="lbl">Time<input className="field" type="time" required value={f.at} onChange={(e) => set({ ...f, at: e.target.value })} /></label>}
        <div className="self-end"><button className="btn btn-primary">Create schedule</button></div>
      </form>
      <Err msg={msg || error} />
      {data && !data.length && <Empty>No schedules yet.</Empty>}
      {data?.map((s) => (
        <section key={s.id} className="sheet flex flex-wrap items-center gap-3 p-4">
          <div className="mr-auto"><strong>{s.name}</strong><div className="muted text-xs">{s.kind}, {s.freq === 'interval' ? `every ${s.every_minutes} min` : `${s.freq} at ${s.at}`}. {s.paused ? 'Paused' : `Next ${when(s.next_run)}`}</div>
            <div className="flex flex-wrap gap-3 text-xs">{s.runs.map((r: any) => <a key={r.id} href={`#/job/${r.id}`}>{when(r.created)}: {r.status}</a>)}</div></div>
          <button className="btn" onClick={() => act(async () => { location.hash = `#/job/${(await api(`/schedules/${s.id}/run`, 'POST')).id}` })}>Run now</button>
          <button className="btn" onClick={() => act(() => api(`/schedules/${s.id}/${s.paused ? 'resume' : 'pause'}`, 'POST'))}>{s.paused ? 'Resume' : 'Pause'}</button>
          <button className="btn" onClick={() => confirm('Delete this schedule?') && act(() => api(`/schedules/${s.id}`, 'DELETE'))}>Delete</button>
        </section>
      ))}
    </Page>
  )
}

export function Exports() {
  const [q, setQ] = useState('')
  const { data, error } = useData<Job[]>(`/jobs?limit=200&q=${encodeURIComponent(q)}`)
  const done = data?.filter((j) => j.status === 'done')
  return (
    <Page title="Export center" intro="Download any finished research in any format.">
      <input className="field max-w-sm" placeholder="Find by title" value={q} onChange={(e) => setQ(e.target.value)} />
      <Err msg={error} />
      {done && !done.length && <Empty>No finished research to export yet.</Empty>}
      {done?.map((j) => <section key={j.id} className="sheet flex flex-wrap items-center gap-2 p-3"><a className="mr-auto font-serif text-base" href={`#/job/${j.id}`}>{j.title}</a>
        {FORMATS.map((f) => <a key={f} className="btn uppercase no-underline" style={{ color: 'var(--ink)' }} href={`/api/jobs/${j.id}/export/${f}`}>{f}</a>)}</section>)}
    </Page>
  )
}

export function Dashboard() {
  const { data, error } = useData<any>('/dashboard', 4000)
  return (
    <Page title="What do you want to find out?" intro="Search anything, research everything, and keep the evidence.">
      <JobForm kind="research" submit="Start research" fields={[{ name: 'query', label: 'Research objective', type: 'textarea', placeholder: 'Find makers of heat pumps and compare what they publish' }]} />
      <Err msg={error} />
      {data && <>
        <p className="muted">{data.counts.jobs} runs, {data.counts.completed} completed, {data.counts.documents} documents, {data.counts.projects} projects. Search: {data.search_providers.join(', ')}. AI: {data.ai.model ? `${data.ai.provider} ${data.ai.model}` : <a href="#/settings">not set up (quotes sources without interpreting them)</a>}.</p>
        {data.active.length > 0 && <><h2 className="text-xl font-semibold">Running now</h2><JobList jobs={data.active} empty="" /></>}
        <h2 className="text-xl font-semibold">Recent research</h2>
        <JobList jobs={data.recent} empty="Your research history will appear here." />
        <div className="grid gap-4 md:grid-cols-3">
          <section className="sheet p-4"><h3 className="text-lg font-semibold">Projects</h3>{data.projects.length ? data.projects.map((p: any) => <a key={p.id} className="block" href="#/projects">{p.name}</a>) : <p className="muted">None yet.</p>}</section>
          <section className="sheet p-4"><h3 className="text-lg font-semibold">Scheduled</h3>{data.schedules.length ? data.schedules.map((s: any) => <a key={s.id} className="block" href="#/schedules">{s.name}{s.paused ? ' (paused)' : ''}</a>) : <p className="muted">None yet.</p>}</section>
          <section className="sheet p-4"><h3 className="text-lg font-semibold">AI usage</h3>{data.usage.length ? data.usage.map((u: any) => <p key={u.provider + u.model}>{u.model}: {u.calls} calls, {u.tokens_in ?? '?'} in, {u.tokens_out ?? '?'} out</p>) : <p className="muted">No AI calls made.</p>}</section>
        </div>
      </>}
    </Page>
  )
}
