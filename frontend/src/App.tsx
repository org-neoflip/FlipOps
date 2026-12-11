import { useEffect, useState } from 'react'
import { Route, Routes, Navigate, useLocation } from 'react-router-dom'
import { Box, Chip, Tooltip, Typography } from '@mui/material'
import DashboardIcon from '@mui/icons-material/SpaceDashboardOutlined'
import BusinessIcon from '@mui/icons-material/BusinessOutlined'
import AccountTreeIcon from '@mui/icons-material/AccountTreeOutlined'
import SavingsIcon from '@mui/icons-material/SavingsOutlined'
import GavelIcon from '@mui/icons-material/GavelOutlined'
import Inventory2Icon from '@mui/icons-material/Inventory2Outlined'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesomeOutlined'
import CableIcon from '@mui/icons-material/CableOutlined'
import { api, AUTH_EVENT, clearAuth, getAuth, Meta, MetaCtx } from './api'
import { mlong } from './format'
import { C } from './theme'
import { DemoChip, Loading } from './components/ui'
import { OrgSwitcher } from './components/OrgSwitcher'
import { Sidebar, NavItem } from './components/Sidebar'
import Login from './pages/Login'
import Executive from './pages/Executive'
import Company from './pages/Company'
import Showback from './pages/Showback'
import Opportunities from './pages/Opportunities'
import Governance from './pages/Governance'
import Inventory from './pages/Inventory'
import Copilot from './pages/Copilot'
import Connections from './pages/Connections'

const NAV: NavItem[] = [
  { to: '/executivo', sub: 'Visão consolidada', label: 'Executivo · CIO Grupo', icon: <DashboardIcon /> },
  { to: '/empresa', sub: 'Por empresa', label: 'CIO Empresa', icon: <BusinessIcon /> },
  { to: '/showback', sub: 'Rateio de custos', label: 'Showback e Chargeback', icon: <AccountTreeIcon /> },
  { to: '/oportunidades', sub: 'Economia potencial', label: 'FinOps Opportunities', icon: <SavingsIcon /> },
  { to: '/governanca', sub: 'Tags e políticas', label: 'Governança', icon: <GavelIcon /> },
  { to: '/inventario', sub: 'Recursos em nuvem', label: 'Inventário Multicloud', icon: <Inventory2Icon /> },
  { to: '/copilot', sub: 'Assistente de IA', label: 'IA FinOps Copilot', icon: <AutoAwesomeIcon /> },
  { to: '/conexoes', sub: 'Contas e rateio', label: 'Configurações', icon: <CableIcon /> },
]

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [orgs, setOrgs] = useState<{ code: string; name: string; is_demo: boolean }[]>([])
  const [err, setErr] = useState<string | null>(null)
  const [authed, setAuthed] = useState<boolean>(!!getAuth())
  const loc = useLocation()
  useEffect(() => {
    const out = () => { setMeta(null); setAuthed(false) }
    window.addEventListener(AUTH_EVENT, out)
    return () => window.removeEventListener(AUTH_EVENT, out)
  }, [])
  useEffect(() => {
    if (authed === false) return
    api<Meta>('/api/meta').then((m) => { setMeta(m); setAuthed(true) }).catch((e) => setErr(String(e.message)))
    api<any[]>('/api/orgs').then(setOrgs).catch(() => {})
  }, [authed])
  const logout = () => { clearAuth(); setMeta(null); setAuthed(false) }
  if (authed === false) return <Login onSuccess={() => { setErr(null); setAuthed(true) }} />
  if (!meta) return <Loading error={err ? `Não foi possível carregar a API: ${err}. Verifique se o backend está em execução.` : null} />
  const title = NAV.find((n) => loc.pathname.startsWith(n.to))?.label ?? ''
  return (
    <MetaCtx.Provider value={meta}>
      <Box sx={{ display: 'flex', minHeight: '100vh' }}>
        <Sidebar items={NAV} orgName={meta.org.name} onLogout={logout} />
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box component="header" sx={{ height: 56, px: 3, display: 'flex', alignItems: 'center', justifyContent: 'space-between', bgcolor: 'rgba(255,255,255,.85)', backdropFilter: 'blur(8px)', borderBottom: `1px solid ${C.line}`, position: 'sticky', top: 0, zIndex: 5 }}>
            <Typography sx={{ fontWeight: 700, color: C.ink, fontSize: 14, fontFamily: '"Sora",sans-serif' }}>{title}</Typography>
            <Box sx={{ display: 'flex', gap: 1.25, alignItems: 'center' }}>
              <OrgSwitcher orgs={orgs} active={meta.org.code} demo={meta.demo_mode} />
              <DemoChip />
              <Tooltip title="Mês fechado de referência dos dados"><Chip size="small" variant="outlined" label={`Referência: ${mlong(meta.reference_month)}`} /></Tooltip>
              <Chip size="small" variant="outlined" label="BRL" />
            </Box>
          </Box>
          <Box sx={{ p: 3, maxWidth: 1680, mx: 'auto' }}>
            <Routes>
              <Route path="/" element={<Navigate to="/executivo" replace />} />
              <Route path="/executivo" element={<Executive />} />
              <Route path="/empresa" element={<Company />} />
              <Route path="/empresa/:code" element={<Company />} />
              <Route path="/showback" element={<Showback />} />
              <Route path="/oportunidades" element={<Opportunities />} />
              <Route path="/governanca" element={<Governance />} />
              <Route path="/inventario" element={<Inventory />} />
              <Route path="/copilot" element={<Copilot />} />
              <Route path="/conexoes" element={<Connections />} />
            </Routes>
          </Box>
        </Box>
      </Box>
    </MetaCtx.Provider>
  )
}
