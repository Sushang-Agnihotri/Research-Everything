import { useEffect, useState } from 'react'
import { api } from './api'
import { Err, Page, useData } from './ui'

export default function Settings() {
  const { data, error } = useData<any>('/settings')
  const [s, setS] = useState<any>()
  const [have, setHave] = useState<Record<string, boolean>>({})
  const [keys, setKeys] = useState<Record<string, string>>({})
  const [models, setModels] = useState<string[]>([])
  const [msg, setMsg] = useState('')
  const [test, setTest] = useState('')
  const log = useData<any[]>('/audit')
  useEffect(() => { if (data) { setS(data.settings); setHave(data.secrets) } }, [data])
  if (!s) return <Page title="Settings"><Err msg={error} /></Page>
  const put = (k: string, v: unknown) => setS({ ...s, [k]: v })
  const save = async (secrets = keys) => {
    try {
      const { task_models, openai_key_origin, ...rest } = s
      const out = await api('/settings', 'PUT', { settings: { ...rest, task_models }, secrets })
      setHave(out.secrets); setKeys({}); setMsg('Settings saved.')
      return true
    } catch (e) { setMsg((e as Error).message); return false }
  }
  const testAI = async (provider: string) => {
    if (!provider) return setTest('Choose a provider first.')
    setTest('Checking…')
    if (!(await save())) return
    const r = await api(`/ai/${provider}/models`)
    setModels(r.models)
    setTest(r.ok ? `Connected. ${r.models.length} model(s) available; pick one in the Model box.` : r.error)
  }
  const text = (k: string, label: string, type = 'text', list?: string) =>
    <label className="lbl">{label}<input className="field" type={type} list={list} step="any" min={0} value={s[k]} onChange={(e) => put(k, type === 'number' ? +e.target.value : e.target.value)} /></label>
  const provider = (k: string, label: string) =>
    <label className="lbl">{label}<select className="field" value={s[k]} onChange={(e) => put(k, e.target.value)}><option value="">None</option>{Object.entries(data.ai_providers).map(([v, l]) => <option key={v} value={v}>{l as string}</option>)}</select></label>
  const secret = (name: string, label: string) => (
    <label key={name} className="lbl">{label} {have[name] && <span className="muted font-normal">saved</span>}
      <span className="flex gap-2"><input className="field" type="password" autoComplete="off" placeholder={have[name] ? 'Leave blank to keep' : 'Paste key'} value={keys[name] ?? ''} onChange={(e) => setKeys({ ...keys, [name]: e.target.value })} />
        {have[name] && <button type="button" className="btn" onClick={() => save({ [name]: '' })}>Remove</button>}</span></label>
  )
  const section = 'sheet grid gap-3 p-5 md:grid-cols-2'
  return (
    <Page title="Settings" intro="Works without any key. Add an AI model for written answers and field extraction. Cloud AI and Brave have their own prices and limits.">
      <form className="flex flex-col gap-5" onSubmit={(e) => { e.preventDefault(); save() }}>
        <section className={section}>
          <h2 className="text-xl font-semibold md:col-span-2">AI model</h2>
          {provider('ai_provider', 'Provider')}{text('ai_model', 'Model', 'text', 'models')}
          {provider('ai_fallback_provider', 'Fallback provider')}{text('ai_fallback_model', 'Fallback model')}
          <datalist id="models">{models.map((m) => <option key={m} value={m} />)}</datalist>
          {text('ollama_url', 'Ollama address')}{text('openai_url', 'OpenAI-compatible address (also llama.cpp, LM Studio). Re-enter the key after changing it')}
          {(['plan', 'extract', 'write'] as const).map((t) => <label key={t} className="lbl">Model for {t === 'plan' ? 'planning' : t === 'extract' ? 'extraction' : 'writing'} (optional, provider:model)<input className="field" value={s.task_models[t] ?? ''} onChange={(e) => put('task_models', { ...s.task_models, [t]: e.target.value })} /></label>)}
          {Object.entries(data.ai_providers).filter(([k]) => k !== 'ollama').map(([k, l]) => secret(k, `${l} key`))}
          <div className="flex flex-wrap items-center gap-3 md:col-span-2"><button type="button" className="btn" onClick={() => testAI(s.ai_provider)}>Save and test connection</button><span role="status">{test}</span></div>
          <p className="muted md:col-span-2">No model is downloaded for you. For local AI, install Ollama and run “ollama pull” with a model that fits your memory.</p>
        </section>
        <section className={section}>
          <h2 className="text-xl font-semibold md:col-span-2">Search providers</h2>
          <div className="flex gap-4 md:col-span-2">{data.search_providers.map((p: string) => <label key={p} className="flex items-center gap-1.5"><input type="checkbox" checked={s.search_providers.includes(p)} onChange={(e) => put('search_providers', e.target.checked ? [...s.search_providers, p] : s.search_providers.filter((x: string) => x !== p))} />{p}</label>)}</div>
          {text('searxng_url', 'SearXNG address (needs JSON format enabled)')}{secret('brave', 'Brave Search API key')}
          {secret('github', 'GitHub token (optional, higher limits)')}{secret('semanticscholar', 'Semantic Scholar key (optional)')}
        </section>
        <section className={section}>
          <h2 className="text-xl font-semibold md:col-span-2">Crawling and limits</h2>
          {text('max_pages', 'Maximum pages per crawl', 'number')}{text('max_depth', 'Maximum crawl depth', 'number')}
          {text('concurrency', 'Concurrent requests', 'number')}{text('crawl_delay', 'Seconds between requests to one site', 'number')}
          {text('request_timeout', 'Request timeout (seconds)', 'number')}{text('max_file_mb', 'Upload size limit (MB)', 'number')}
          <label className="lbl">Allowed domains (empty means any)<input className="field" value={s.allowed_domains.join(', ')} onChange={(e) => put('allowed_domains', e.target.value.split(',').map((x) => x.trim()).filter(Boolean))} /></label>
          {text('report_brand', 'Name printed on reports')}
        </section>
        <div className="flex items-center gap-3"><button className="btn btn-primary">Save settings</button><span role="status">{msg}</span></div>
      </form>
      <details className="sheet p-5"><summary className="cursor-pointer text-xl font-semibold">Activity log</summary>
        <p className="muted mt-2">Kept on this computer: runs, uploads, deletions and key changes.</p>
        <ul className="mt-2 max-h-72 overflow-auto text-xs">{log.data?.map((a, i) => <li key={i}>{new Date(a.ts * 1000).toLocaleString()} <strong>{a.action}</strong> {a.detail}</li>)}</ul>
        {log.data && !log.data.length && <p className="muted">Nothing recorded yet.</p>}
      </details>
    </Page>
  )
}
