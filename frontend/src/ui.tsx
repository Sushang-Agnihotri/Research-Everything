import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { api, when, type Job } from './api'

/** Load from the API; optionally poll. */
export function useData<T>(path: string | null, every = 0) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const reload = useCallback(async () => {
    if (!path) return
    try { setData(await api<T>(path)); setError('') } catch (e) { setError((e as Error).message) }
  }, [path])
  useEffect(() => {
    setData(undefined); reload()
    if (!every) return
    const t = setInterval(reload, every)
    return () => clearInterval(t)
  }, [reload, every])
  return { data, error, reload }
}

export function Page({ title, intro, children, actions }: { title: string; intro?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-5 p-4 md:p-8">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-3xl font-semibold">{title}</h1>{intro && <p className="muted mt-1 max-w-[70ch]">{intro}</p>}</div>
        {actions}
      </header>
      {children}
    </main>
  )
}

export const Err = ({ msg }: { msg?: string }) => (msg ? <p role="alert" style={{ color: 'var(--bad)' }}>{msg}</p> : null)
export const Empty = ({ children }: { children: ReactNode }) => <p className="muted sheet p-6">{children}</p>

export function Status({ s }: { s: string }) {
  const color = s === 'done' ? 'var(--teal)' : s === 'failed' ? 'var(--bad)' : 'var(--muted)'
  return <span className="font-semibold" style={{ color }}>{s}</span>
}

export function JobList({ jobs, empty }: { jobs?: Job[]; empty: string }) {
  if (!jobs) return <p className="muted">Loading…</p>
  if (!jobs.length) return <Empty>{empty}</Empty>
  return (
    <ul className="sheet divide-y" style={{ borderColor: 'var(--line)' }}>
      {jobs.map((j) => (
        <li key={j.id} style={{ borderColor: 'var(--line)' }}>
          <a href={`#/job/${j.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 no-underline" style={{ color: 'var(--ink)' }}>
            <span className="font-serif text-base">{j.title}</span>
            <span className="muted flex gap-3 text-xs"><span>{j.kind}</span><Status s={j.status} />{j.status === 'running' && <span>{j.progress}%</span>}<span>{when(j.created)}</span></span>
          </a>
        </li>
      ))}
    </ul>
  )
}
