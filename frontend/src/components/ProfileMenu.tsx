import { useState, type MouseEvent } from 'react'
import { NavLink } from 'react-router-dom'
import { Box, Divider, Popover, Tooltip } from '@mui/material'
import LogoutIcon from '@mui/icons-material/LogoutOutlined'
import SettingsIcon from '@mui/icons-material/SettingsOutlined'
import UnfoldIcon from '@mui/icons-material/UnfoldMoreOutlined'
import { useMeta } from '../api'
import { C } from '../theme'
import type { SideUser } from './Sidebar'

/*
 * Perfil no rodapé da barra lateral, no mesmo padrão do NeoFlip Hub:
 * avatar, nome e papel sempre visíveis; clique abre a janela da conta com ações.
 */
const ROLE: Record<string, string> = { admin: 'Administrador', editor: 'Editor', leitor: 'Leitor' }

const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join('') || '?'

const Avatar = ({ name, size = 32 }: { name: string; size?: number }) => (
  <Box aria-hidden sx={{ width: size, height: size, flexShrink: 0, borderRadius: '50%', display: 'grid', placeItems: 'center',
    bgcolor: 'rgba(79,70,229,.9)', color: '#fff', fontSize: size * 0.4, fontWeight: 700 }}>{initials(name)}</Box>
)

const menuItemSx = {
  display: 'flex', alignItems: 'center', gap: 1.25, width: '100%', px: 1.25, py: 1, border: 0, borderRadius: 1.5, bgcolor: 'transparent',
  font: 'inherit', fontSize: 14, color: C.slate, textDecoration: 'none', cursor: 'pointer', textAlign: 'left',
  '&:hover': { bgcolor: '#F2F4F7', color: C.ink }, '&:focus-visible': { outline: `2px solid ${C.indigo}`, outlineOffset: -2 },
}

export default function ProfileMenu({ collapsed, user, onLogout }: { collapsed: boolean; user: SideUser; onLogout: () => void }) {
  const meta = useMeta()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  if (!user) return null
  const role = ROLE[user.role] ?? user.role
  const close = () => setAnchor(null)

  const button = (
    <Box component="button" type="button" onClick={(e: MouseEvent<HTMLElement>) => setAnchor(e.currentTarget)}
      aria-haspopup="dialog" aria-expanded={!!anchor} aria-label={`Perfil de ${user.name}, ${role}. Abrir opções da conta`}
      sx={{ display: 'flex', alignItems: 'center', gap: 1.25, width: '100%', p: collapsed ? 0.75 : 1, border: 0, borderRadius: 2,
        justifyContent: collapsed ? 'center' : 'flex-start', bgcolor: anchor ? 'rgba(255,255,255,.08)' : 'transparent', color: '#fff',
        cursor: 'pointer', font: 'inherit', textAlign: 'left',
        '&:hover': { bgcolor: 'rgba(255,255,255,.08)' }, '&:focus-visible': { outline: '2px solid #A5B4FC' } }}>
      <Avatar name={user.name} />
      {!collapsed && <>
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Box sx={{ fontSize: 14, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{user.name}</Box>
          <Box sx={{ fontSize: 12, color: '#C7CDD9' }}>{role}</Box>
        </Box>
        <UnfoldIcon fontSize="small" sx={{ color: '#8B93A7' }} aria-hidden />
      </>}
    </Box>
  )

  return (
    <>
      {collapsed ? <Tooltip title={user.name} placement="right">{button}</Tooltip> : button}
      <Popover open={!!anchor} anchorEl={anchor} onClose={close}
        anchorOrigin={{ vertical: 'top', horizontal: collapsed ? 'right' : 'left' }}
        transformOrigin={{ vertical: 'bottom', horizontal: 'left' }}
        slotProps={{ paper: { role: 'dialog', 'aria-label': 'Conta e preferências',
          sx: { width: 280, p: 1, mt: -1, ml: collapsed ? 1 : 0, borderRadius: 3, border: `1px solid ${C.line}`, boxShadow: '0 12px 32px rgba(16,24,40,.18)' } } as any }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, p: 1 }}>
          <Avatar name={user.name} size={38} />
          <Box sx={{ minWidth: 0 }}>
            <Box sx={{ fontSize: 14, fontWeight: 700, color: C.ink, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user.name}</Box>
            <Box sx={{ fontSize: 12.5, color: C.slate, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user.email}</Box>
          </Box>
        </Box>
        <Box sx={{ display: 'flex', gap: 0.75, px: 1, pb: 1, fontSize: 12, color: C.slate }}>
          <span>{role}</span><span aria-hidden>·</span><span>{meta?.org.name ?? 'FlipOps'}</span>
        </Box>
        <Divider sx={{ my: 0.5 }} />
        {user.role === 'admin' && (
          <Box component={NavLink} to="/usuarios" onClick={close} sx={menuItemSx}>
            <SettingsIcon fontSize="small" aria-hidden />Usuários e acessos
          </Box>
        )}
        <Box component="button" type="button" onClick={() => { close(); onLogout() }} sx={menuItemSx}>
          <LogoutIcon fontSize="small" aria-hidden />Sair
        </Box>
      </Popover>
    </>
  )
}
