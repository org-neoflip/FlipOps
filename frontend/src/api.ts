import { createContext, useContext, useEffect, useState } from 'react'

const BASE_PATH = import.meta.env.BASE_URL.replace(/\/$/, '')

export const ORG_KEY = 'flipops_org'
export const currentOrg = () => localStorage.getItem(ORG_KEY) || ''
export const rememberOrg = (code: string) => localStorage.setItem(ORG_KEY, code)
export const setOrg = (code: string) => { rememberOrg(code); window.location.reload() }

// Sessão autenticada por cookie (HttpOnly) + CSRF por header; o usuário/perfil vem do banco.
const AUTH_KEY = 'flipops_auth'
const CSRF_KEY = 'flipops_csrf'
export const isAuthed = () => sessionStorage.getItem(AUTH_KEY) === '1'
export const setAuthed = () => sessionStorage.setItem(AUTH_KEY, '1')
export const getCsrf = () => sessionStorage.getItem(CSRF_KEY) || ''
export const setCsrf = (t: string) => sessionStorage.setItem(CSRF_KEY, t)
export const clearAuth = () => { sessionStorage.removeItem(AUTH_KEY); sessionStorage.removeItem(CSRF_KEY) }
export const AUTH_EVENT = 'flipops:unauthorized'

export class ApiError extends Error {
  status: number
  data?: unknown
  constructor(status: number, message: string, data?: unknown) {
    super(message)
    this.status = status
    this.data = data
  }
}

export interface SessionUser {
  id: number
  org_id?: number
  org_code?: string
  org_name?: string
  email: string
  name: string
  role: 'admin' | 'editor' | 'leitor'
}
export const SessionCtx = createContext<SessionUser | null>(null)
export const useSession = () => useContext(SessionCtx)
export const useCanWrite = () => {
  const s = useSession()
  return !!s && s.role !== 'leitor'
}

export async function api<T = any>(url: string, init?: RequestInit): Promise<T> {
  const apiUrl = url.startsWith('/api/') ? `${BASE_PATH}${url}` : url
  const org = currentOrg()
  const method = (init?.method || 'GET').toUpperCase()
  const r = await fetch(apiUrl, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(org ? { 'X-Org-Code': org } : {}),
      ...(method !== 'GET' && method !== 'HEAD' ? { 'X-CSRF-Token': getCsrf() } : {}),
    },
    ...init,
  })
  if (r.status === 401 && !url.startsWith('/api/auth/login')) { clearAuth(); window.dispatchEvent(new Event(AUTH_EVENT)) }
  if (!r.ok) {
    let detail: unknown = r.statusText
    try {
      const body = await r.json()
      detail = body.detail ?? detail
    } catch { /* resposta não-JSON */ }
    const structured = typeof detail === 'object' && detail !== null ? detail : undefined
    const msg = typeof detail === 'string' ? detail : ((detail as { message?: string }).message ?? JSON.stringify(detail))
    throw new ApiError(r.status, `${r.status} ${msg}`, structured)
  }
  if (r.status === 204) return null as T
  const text = await r.text()
  return (text ? JSON.parse(text) : null) as T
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
