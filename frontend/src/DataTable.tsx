import { useMemo, useState } from 'react'
import { safeHref } from './api'

export type Table = { name: string; columns: string[]; rows: Record<string, any>[] }
const show = (v: any) => (Array.isArray(v) ? v.join('; ') : v == null ? '' : String(v))

export default function DataTable({ table }: { table: Table }) {
  const [filter, setFilter] = useState('')
  const [sort, setSort] = useState<{ col: string; dir: 1 | -1 } | null>(null)
  const [onlyGaps, setOnlyGaps] = useState(false)
  const [onlyNew, setOnlyNew] = useState(false)
  const fresh = table.rows.filter((r) => r._new).length
  const gap = (r: any) => table.columns.some((c) => show(r[c]) === '')
  const rows = useMemo(() => {
    let out = table.rows.filter((r) => (!filter || table.columns.some((c) => show(r[c]).toLowerCase().includes(filter.toLowerCase()))) && (!onlyGaps || gap(r)) && (!onlyNew || r._new))
    if (sort) out = [...out].sort((a, b) => sort.dir * show(a[sort.col]).localeCompare(show(b[sort.col]), undefined, { numeric: true }))
    return out
  }, [table, filter, sort, onlyGaps, onlyNew])
  const gaps = table.rows.filter(gap).length
  return (
    <section className="sheet">
      <div className="flex flex-wrap items-center gap-3 p-3">
        <h3 className="mr-auto text-lg font-semibold">{table.name} <span className="muted text-sm">{rows.length} of {table.rows.length}</span></h3>
        {fresh > 0 && <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={onlyNew} onChange={(e) => setOnlyNew(e.target.checked)} />{fresh} new</label>}
        {gaps > 0 && <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={onlyGaps} onChange={(e) => setOnlyGaps(e.target.checked)} />{gaps} rows with missing values</label>}
        <input className="field !w-48" placeholder="Filter rows" aria-label={`Filter ${table.name}`} value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <div className="max-h-[560px] overflow-auto">
        <table className="data">
          <thead><tr>
            {table.columns.map((c) => <th key={c} onClick={() => setSort((s) => ({ col: c, dir: s?.col === c && s.dir === 1 ? -1 : 1 }))}>{c}{sort?.col === c ? (sort.dir === 1 ? ' ▲' : ' ▼') : ''}</th>)}
            <th>source</th>
          </tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {table.columns.map((c) => {
                  const v = show(r[c])
                  return <td key={c}>{v === '' ? <span className="muted italic">not found</span> : safeHref(v) && !v.includes(' ') ? <a href={v} target="_blank" rel="noopener noreferrer">{v}</a> : v.length > 260 ? <details><summary>{v.slice(0, 200)}…</summary>{v}</details> : v}</td>
                })}
                <td className="text-xs">
                  {safeHref(r._source) && <a href={r._source} target="_blank" rel="noopener noreferrer">open</a>}
                  {r._new && <div className="font-semibold" style={{ color: 'var(--teal)' }}>new</div>}
                  {r._invalid?.length > 0 && <div style={{ color: 'var(--bad)' }}>check: {r._invalid.join(', ')}</div>}
                  {r._duplicate_of && <div style={{ color: 'var(--bad)' }}>duplicate</div>}
                  {r._duplicates > 0 && <div className="muted">{r._duplicates} merged</div>}
                  {r._note && <div className="muted">{r._note}</div>}
                  {r._error && <div style={{ color: 'var(--bad)' }}>{r._error}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
