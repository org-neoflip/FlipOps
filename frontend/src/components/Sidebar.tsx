import { ReactNode, useState } from 'react'
import { NavLink } from 'react-router-dom'
import { Box, IconButton, List, ListItemButton, ListItemIcon, Tooltip, Typography } from '@mui/material'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import LogoutIcon from '@mui/icons-material/LogoutOutlined'

export type NavItem = { to: string; label: string; sub: string; icon: ReactNode }
export type SideUser = { name: string; email: string; role: string } | null

const ROLE_PT: Record<string, string> = { admin: 'Admin', editor: 'Editor', leitor: 'Leitor' }

const KEY = 'flipops.sidebar.collapsed'
const W_OPEN = 272
const W_MINI = 78

export function Sidebar({ items, user, onLogout }: { items: NavItem[]; user: SideUser; onLogout: () => void }) {
  const [mini, setMini] = useState(() => {
    const saved = localStorage.getItem(KEY)
    return saved ? saved === '1' : window.innerWidth < 1100
  })
  const toggle = () => setMini((m) => { localStorage.setItem(KEY, m ? '0' : '1'); return !m })
  const w = mini ? W_MINI : W_OPEN
  return (
    <Box component="aside" sx={{ width: w, flexShrink: 0, transition: 'width .22s ease', position: 'sticky', top: 0, height: '100vh', zIndex: 10,
      background: 'linear-gradient(180deg,#0E1630 0%,#0A0F1C 100%)', color: '#fff', display: 'flex', flexDirection: 'column', borderRight: '1px solid rgba(129,140,248,.14)' }}>
      <Tooltip title={mini ? 'Expandir menu' : 'Recolher menu'} placement="right">
        <IconButton onClick={toggle} aria-label="Alternar menu" size="small" sx={{ position: 'absolute', top: 30, right: -14, zIndex: 20, width: 28, height: 28,
          bgcolor: '#4F46E5', color: '#fff', boxShadow: '0 2px 10px rgba(79,70,229,.5)', '&:hover': { bgcolor: '#4338CA' } }}>
          <ChevronLeftIcon sx={{ fontSize: 18, transition: 'transform .22s', transform: mini ? 'rotate(180deg)' : 'none' }} />
        </IconButton>
      </Tooltip>
      <Box sx={{ pt: 3, pb: 2, display: 'flex', justifyContent: 'center', minHeight: 96, alignItems: 'center', borderBottom: '1px solid rgba(129,140,248,.14)', mx: mini ? 1 : 2 }}>
        {mini
          ? <img src="/img/flipops-icon.svg" alt="FlipOps" style={{ width: 48, height: 48 }} />
          : <img src="/img/flipops-lockup.svg" alt="FlipOps" style={{ width: 215, height: 'auto' }} />}
      </Box>
      <List sx={{ px: 1.25, py: 1.5, flex: 1, overflowY: 'auto', overflowX: 'hidden' }}>
        {items.map((n) => (
          <Tooltip key={n.to} title={mini ? n.label : ''} placement="right">
            <ListItemButton component={NavLink} to={n.to} sx={{ borderRadius: 2, mb: 0.75, py: 1.1, px: mini ? 1.25 : 1.5, color: '#9AA3B8', position: 'relative', overflow: 'hidden',
              '&:hover': { bgcolor: 'rgba(255,255,255,.06)', color: '#fff' },
              '&.active': { background: 'linear-gradient(90deg,rgba(99,102,241,.30),rgba(99,102,241,.06))', color: '#fff',
                '&::before': { content: '""', position: 'absolute', left: 0, top: 8, bottom: 8, width: 3, borderRadius: 2, bgcolor: '#818CF8' } } }}>
              <ListItemIcon sx={{ minWidth: mini ? 0 : 40, color: 'inherit', justifyContent: 'center' }}>{n.icon}</ListItemIcon>
              {!mini && (
                <Box sx={{ minWidth: 0 }}>
                  <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600, color: 'inherit' }}>{n.label}</Typography>
                  <Typography noWrap sx={{ fontSize: 11, color: '#667085' }}>{n.sub}</Typography>
                </Box>
              )}
            </ListItemButton>
          </Tooltip>
        ))}
      </List>
      <Box sx={{ p: 1.5, borderTop: '1px solid rgba(129,140,248,.14)', display: 'flex', alignItems: 'center', gap: 1.25, justifyContent: mini ? 'center' : 'flex-start', flexDirection: mini ? 'column' : 'row' }}>
        <Tooltip title={user?.name ?? ''}>
          <Box sx={{ width: 36, height: 36, borderRadius: '50%', display: 'grid', placeItems: 'center', fontWeight: 700, fontSize: 14, flexShrink: 0,
            background: 'linear-gradient(135deg,#6366F1,#10B981)' }}>{(user?.name ?? '?').slice(0, 1).toUpperCase()}</Box>
        </Tooltip>
        {!mini && (
          <Box sx={{ minWidth: 0 }}>
            <Typography noWrap sx={{ fontSize: 13, fontWeight: 600 }}>{user?.name ?? '—'}</Typography>
            <Typography noWrap sx={{ fontSize: 11, color: '#667085' }}>{user ? `${ROLE_PT[user.role] ?? user.role} · ${user.email}` : ''}</Typography>
          </Box>
        )}
        <Tooltip title="Sair"><IconButton onClick={onLogout} aria-label="Sair" size="small" sx={{ color: '#9AA3B8', ml: mini ? 0 : 'auto' }}><LogoutIcon fontSize="small" /></IconButton></Tooltip>
      </Box>
    </Box>
  )
}
