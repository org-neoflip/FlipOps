import { useState } from 'react'
import {
  Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton,
  MenuItem, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/EditOutlined'
import DeleteIcon from '@mui/icons-material/DeleteOutlineOutlined'
import { PageHeader, Panel } from '../components/ui'
import { api, useApi, useSession, SessionUser } from '../api'
import { C } from '../theme'

type AppUser = { id: number; email: string; name: string; role: SessionUser['role']; is_active: boolean; created_at?: string }
const ROLE_LABEL: Record<string, string> = { admin: 'Admin', editor: 'Editor', leitor: 'Leitor' }
const ROLE_COLOR: Record<string, 'error' | 'warning' | 'default'> = { admin: 'error', editor: 'warning', leitor: 'default' }

interface FormState { name: string; email: string; password: string; role: string; is_active: boolean }
const emptyForm: FormState = { name: '', email: '', password: '', role: 'leitor', is_active: true }
const post = (url: string, body: unknown, method = 'POST') =>
  api(url, { method, body: JSON.stringify(body) })

function UserDialog({ user, onClose, onSaved }: { user: AppUser | null; onClose: () => void; onSaved: () => void }) {
  const isNew = user === null
  const [v, setV] = useState<FormState>(user
    ? { name: user.name, email: user.email, password: '', role: user.role, is_active: user.is_active }
    : emptyForm)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const save = async () => {
    setBusy(true); setErr('')
    try {
      if (isNew) {
        await post('/api/auth/users', { name: v.name, email: v.email, password: v.password, role: v.role })
      } else {
        const body: Record<string, unknown> = { name: v.name, role: v.role, is_active: v.is_active }
        if (v.password) body.password = v.password
        await post(`/api/auth/users/${user.id}`, body, 'PATCH')
      }
      onSaved()
    } catch (e: any) {
      setErr(e.message)
    } finally { setBusy(false) }
  }

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle sx={{ fontWeight: 700 }}>{isNew ? 'Novo usuário' : `Editar ${user?.name}`}</DialogTitle>
      <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }}>
        <TextField size="small" label="Nome" required value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} />
        <TextField size="small" label="E-mail" type="email" required disabled={!isNew} value={v.email}
          onChange={(e) => setV({ ...v, email: e.target.value })} helperText={isNew ? undefined : 'E-mail não pode ser alterado'} />
        <TextField size="small" label={isNew ? 'Senha (mín. 8 caracteres)' : 'Nova senha (deixe vazio para manter)'} type="password" required={isNew}
          value={v.password} onChange={(e) => setV({ ...v, password: e.target.value })} />
        <TextField size="small" select label="Perfil" value={v.role} onChange={(e) => setV({ ...v, role: e.target.value })}>
          {Object.keys(ROLE_LABEL).map((r) => <MenuItem key={r} value={r}>{ROLE_LABEL[r]}</MenuItem>)}
        </TextField>
        {!isNew && (
          <TextField size="small" select label="Status" value={v.is_active ? 'ativo' : 'inativo'}
            onChange={(e) => setV({ ...v, is_active: e.target.value === 'ativo' })}>
            <MenuItem value="ativo">Ativo</MenuItem>
            <MenuItem value="inativo">Inativo</MenuItem>
          </TextField>
        )}
        {err && <Typography variant="body2" color="error">{err}</Typography>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose}>Cancelar</Button>
        <Button variant="contained" onClick={save} disabled={busy || !v.name.trim() || (isNew && (!v.email.trim() || v.password.length < 8))}>
          {busy ? 'Salvando…' : 'Salvar'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default function Usuarios() {
  const me = useSession()
  const [rev, setRev] = useState(0)
  const { data: users, error } = useApi<AppUser[]>('/api/auth/users', [rev])
  const [dlg, setDlg] = useState<'new' | AppUser | null>(null)
  const [err, setErr] = useState('')

  if (me?.role !== 'admin') {
    return <Typography color="text.secondary" sx={{ p: 3 }}>Apenas administradores podem gerenciar usuários.</Typography>
  }

  const refresh = () => setRev((r) => r + 1)
  const remove = async (u: AppUser) => {
    if (!window.confirm(`Excluir o usuário "${u.name}"? Ele perde o acesso imediatamente.`)) return
    setErr('')
    try { await api(`/api/auth/users/${u.id}`, { method: 'DELETE' }); refresh() }
    catch (e: any) { setErr(e.message) }
  }

  return (
    <Box>
      <PageHeader title="Usuários" subtitle="Perfis de acesso ao FlipOps — permissões resolvidas por sessão"
        help={'Gestão de acessos ao FlipOps.\n\n• Perfil — papel do usuário (admin, editor, leitor), define o que ele pode ver e alterar.\n• Status — Ativo pode entrar; Inativo tem o acesso suspenso sem apagar o histórico.\n\nContas são compartilhadas: alterações valem para todos os ambientes que usam o mesmo banco.'}
        actions={<Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => setDlg('new')}>Novo usuário</Button>} />
      {error && <Typography color="error" variant="body2" sx={{ mb: 2 }}>{error}</Typography>}
      {err && <Typography color="error" variant="body2" sx={{ mb: 2 }}>{err}</Typography>}
      <Panel pad={0}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700, color: C.slate }}>Nome</TableCell>
              <TableCell sx={{ fontWeight: 700, color: C.slate }}>E-mail</TableCell>
              <TableCell sx={{ fontWeight: 700, color: C.slate }}>Perfil</TableCell>
              <TableCell sx={{ fontWeight: 700, color: C.slate }}>Status</TableCell>
              <TableCell sx={{ fontWeight: 700, color: C.slate }} align="right">Ações</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {(users ?? []).map((u) => (
              <TableRow key={u.id} hover>
                <TableCell sx={{ fontWeight: 600 }}>
                  {u.name}{u.id === me?.id && <Chip size="small" label="você" sx={{ ml: 1, height: 18, fontSize: 10 }} />}
                </TableCell>
                <TableCell sx={{ color: C.slate }}>{u.email}</TableCell>
                <TableCell><Chip size="small" label={ROLE_LABEL[u.role] ?? u.role} color={ROLE_COLOR[u.role] ?? 'default'} variant="outlined" /></TableCell>
                <TableCell><Chip size="small" label={u.is_active ? 'Ativo' : 'Inativo'} color={u.is_active ? 'success' : 'default'} variant="outlined" /></TableCell>
                <TableCell align="right">
                  <Tooltip title="Editar"><IconButton size="small" onClick={() => setDlg(u)}><EditIcon fontSize="small" /></IconButton></Tooltip>
                  {u.id !== me?.id && (
                    <Tooltip title="Excluir"><IconButton size="small" color="error" onClick={() => remove(u)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                  )}
                </TableCell>
              </TableRow>
            ))}
            {!users?.length && <TableRow><TableCell colSpan={5} sx={{ textAlign: 'center', py: 4, color: C.mute }}>Nenhum usuário cadastrado.</TableCell></TableRow>}
          </TableBody>
        </Table>
      </Panel>
      {dlg && (dlg === 'new'
        ? <UserDialog key="new" user={null} onClose={() => setDlg(null)} onSaved={() => { setDlg(null); refresh() }} />
        : <UserDialog key={dlg.id} user={dlg} onClose={() => setDlg(null)} onSaved={() => { setDlg(null); refresh() }} />)}
    </Box>
  )
}
