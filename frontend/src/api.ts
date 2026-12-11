import { createContext, useContext, useEffect, useState } from 'react'

const BASE_PATH = import.meta.env.BASE_URL.replace(/\/$/, '')

export const ORG_KEY = 'flipops_org'
export const currentOrg = () => localStorage.getItem(ORG_KEY) || ''
export const setOrg = (code: string) => { localStorage.setItem(ORG_KEY, code); window.location.reload() }

const AUTH_KEY = 'flipops_auth'
export const getAuth = () => sessionStorage.getItem(AUTH_KEY)
export const setAuth = (user: string, pass: string) => sessionStorage.setItem(AUTH_KEY, btoa(unescape(encodeURIComponent(`${user}:${pass}`))))
export const clearAuth = () => sessionStorage.removeItem(AUTH_KEY)
export const AUTH_EVENT = 'flipops:unauthorized'

export async function api<T = any>(url: string, init?: RequestInit): Promise<T> {
  const apiUrl = url.startsWith('/api/') ? `${BASE_PATH}${url}` : url
  const org = currentOrg()
  const r = await fetch(apiUrl, { headers: { 'Content-Type': 'application/json', ...(org ? { 'X-Org-Code': org } : {}), ...(getAuth() ? { Authorization: `Basic ${getAuth()}` } : {}) }, ...init })
  if (r.status === 401) { clearAuth(); window.dispatchEvent(new Event(AUTH_EVENT)) }
  if (!r.ok) {
    let msg = r.statusText
    try { msg = (await r.json()).detail || msg } catch { /* ignore */ }
    throw new Error(`${r.status} ${msg}`)
  }
  return r.json()
}

export function useApi<T = any>(url: string | null, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(!!url)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!url) return
    let alive = true
    setLoading(true)
    api<T>(url).then((d) => { if (alive) { setData(d); setError(null) } })
      .catch((e) => alive && setError(String(e.message || e)))
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, ...deps])
  return { data, loading, error }
}

export const qs = (o: Record<string, any>) => {
  const p = new URLSearchParams()
  Object.entries(o).forEach(([k, v]) => v !== undefined && v !== null && v !== '' && p.set(k, String(v)))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export type Meta = {
  org: { code: string; name: string; is_demo?: boolean }
  demo_mode?: boolean
  reference_month: string
  months: string[]
  companies: { code: string; name: string; segment: string; color: string }[]
  clouds: { code: string; name: string; color: string; cost_source: string }[]
}
export const MetaCtx = createContext<Meta | null>(null)
export const useMeta = () => useContext(MetaCtx)!
