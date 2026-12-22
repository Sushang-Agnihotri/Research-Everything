export async function api<T = any>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let res: Response
  try {
    res = await fetch('/api' + path, {
      method,
      headers: { 'X-RE': '1', ...(body && !form ? { 'Content-Type': 'application/json' } : {}) },
      body: form ? body : body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Cannot reach the server. Is it running? Start it with start.bat.')
  }
  const data = await res.json().catch(() => ({}))
  if (res.status === 401) window.dispatchEvent(new Event('re-login'))
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${res.status})`)
  return data as T
}

export type Job = { id: string; kind: string; title: string; status: string; progress: number; stage: string; error?: string; created: number; project_id?: string }
export const when = (ts: number) => (ts ? new Date(ts * 1000).toLocaleString() : '')
export const safeHref = (u: string) => (/^https?:\/\//i.test(u || '') ? u : undefined)
