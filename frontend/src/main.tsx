import '@fontsource-variable/inter'
import '@fontsource-variable/source-serif-4'
import { BookOpen, Building2, CalendarClock, Download, FileText, FolderOpen, Globe, GraduationCap, LayoutDashboard, Menu, Moon, Package, Search as SearchIcon, Settings as Cog, Sun, Table2, Bell } from 'lucide-react'
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, when } from './api'
import './index.css'
import JobView from './JobView'
import * as P from './pages'
import Settings from './Settings'
import { useData } from './ui'

const NAV = [
  ['', 'Dashboard', LayoutDashboard, P.Dashboard], ['research', 'AI research', BookOpen, P.Research], ['search', 'Web search', SearchIcon, P.Search],
  ['company', 'Company intelligence', Building2, P.Company], ['crawler', 'Website crawler', Globe, P.Crawler], ['extractor', 'Data extractor', Table2, P.Extractor],
  ['product', 'Product research', Package, P.Product], ['academic', 'Academic research', GraduationCap, P.Academic], ['documents', 'Documents', FileText, P.Documents],
  ['projects', 'Research projects', FolderOpen, P.Projects], ['schedules', 'Scheduled research', CalendarClock, P.Schedules], ['exports', 'Export center', Download, P.Exports],
  ['settings', 'Settings', Cog, Settings],
] as const

function Notifications() {
  const { data, reload } = useData<any[]>('/notifications', 10000)
  const unread = data?.filter((n) => !n.read).length ?? 0
  return (
    <details className="relative" onToggle={(e) => { if (!(e.target as HTMLDetailsElement).open && unread) api('/notifications/read', 'POST').then(reload) }}>
      <summary className="btn list-none" aria-label={`${unread} unread notifications`}><Bell size={15} />{unread || ''}</summary>
      <div className="sheet absolute bottom-full left-0 z-20 mb-1 max-h-80 w-72 overflow-auto p-2">
        {!data?.length && <p className="muted p-2">No notifications. Scheduled runs report here.</p>}
        {data?.map((n) => <a key={n.id} href={n.job_id ? `#/job/${n.job_id}` : '#/schedules'} className={`block p-2 no-underline ${n.read ? 'opacity-60' : ''}`}><strong>{n.title}</strong><div className="text-xs">{n.body}</div><div className="muted text-xs">{when(n.created ?? n.ts)}</div></a>)}
      </div>
    </details>
  )
}

function Login() {
  const [password, set] = useState('')
  const [error, setError] = useState('')
  return (
    <form className="sheet mx-auto mt-24 flex max-w-xs flex-col gap-3 p-6" onSubmit={async (e) => { e.preventDefault(); try { await api('/login', 'POST', { password }); location.reload() } catch (err) { setError((err as Error).message) } }}>
      <h1 className="text-2xl font-semibold">Research Everything</h1>
      <label className="lbl">App password<input className="field" type="password" value={password} onChange={(e) => set(e.target.value)} /></label>
      <button className="btn btn-primary">Sign in</button><p style={{ color: 'var(--bad)' }}>{error}</p>
    </form>
  )
}

function App() {
  const [route, setRoute] = useState(location.hash.slice(2))
  const [dark, setDark] = useState(() => (localStorage.theme ? localStorage.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches))
  const [menu, setMenu] = useState(false)
  const [login, setLogin] = useState(false)
  useEffect(() => {
    const onHash = () => { setRoute(location.hash.slice(2)); setMenu(false); scrollTo(0, 0) }
    const onLogin = () => setLogin(true)
    addEventListener('hashchange', onHash); addEventListener('re-login', onLogin)
    return () => { removeEventListener('hashchange', onHash); removeEventListener('re-login', onLogin) }
  }, [])
  useEffect(() => { document.documentElement.classList.toggle('dark', dark); localStorage.theme = dark ? 'dark' : 'light' }, [dark])
  if (login) return <Login />
  const View = NAV.find((n) => n[0] === route)?.[3] ?? P.Dashboard
  return (
    <div className="md:flex">
      <aside className="shrink-0 border-b p-3 md:sticky md:top-0 md:flex md:h-screen md:w-60 md:flex-col md:border-b-0 md:border-r" style={{ borderColor: 'var(--line)', background: 'var(--sheet)' }}>
        <div className="flex items-center justify-between gap-2">
          <a href="#/" className="font-serif text-lg font-bold no-underline" style={{ color: 'var(--ink)' }}><mark>Research</mark> Everything</a>
          <button className="btn md:hidden" onClick={() => setMenu(!menu)} aria-label="Menu" aria-expanded={menu}><Menu size={16} /></button>
        </div>
        <nav className={`${menu ? 'flex' : 'hidden'} mt-4 flex-col gap-0.5 overflow-auto md:flex md:flex-1`}>
          {NAV.map(([path, label, Icon]) => (
            <a key={path} href={`#/${path}`} aria-current={route === path ? 'page' : undefined} className="flex items-center gap-2.5 rounded-md px-2.5 py-2 no-underline"
              style={route === path ? { background: 'var(--teal)', color: 'var(--teal-ink)' } : { color: 'var(--ink)' }}>
              <Icon size={16} />{label}
            </a>
          ))}
        </nav>
        <div className={`${menu ? 'flex' : 'hidden'} mt-3 gap-2 md:flex`}>
          <button className="btn" onClick={() => setDark(!dark)} aria-label={dark ? 'Use light theme' : 'Use dark theme'}>{dark ? <Sun size={15} /> : <Moon size={15} />}</button>
          <Notifications />
        </div>
      </aside>
      <div className="min-w-0 flex-1">{route.startsWith('job/') ? <JobView key={route} id={route.slice(4)} /> : <View />}</div>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
