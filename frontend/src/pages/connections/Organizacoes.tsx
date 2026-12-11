import { useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Paper, Snackbar, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutlineOutlined'
import OpenInNewIcon from '@mui/icons-material/OpenInNewOutlined'
import { api, currentOrg, setOrg, useCanWrite } from '../../api'
import { Panel } from '../../components/ui'

export type Org = { code: string; name: string; is_demo: boolean }
const slug = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 30)

export default function Organizacoes() {
  const can = useCanWrite()
  const [orgs, setOrgs] = useState<Org[]>([])
  const [loaded, setLoaded] = useState(false)
  const [dlg, setDlg] = useState<{ mode: 'new' | 'edit'; code: string; name: string } | null>(null)
  const [delOrg, setDelOrg] = useState<Org | null>(null)
  const [confirmCode, setConfirmCode] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [touched, setTouched] = useState(false)

  const load = async () => { setOrgs(await api<Org[]>('/api/orgs')); setLoaded(true) }
  useEffect(() => { void load() }, [])

  const save = async () => {
    if (!dlg) return
    setBusy(true); setErr('')
    try {
      if (dlg.mode === 'new') {
        const o = await api<Org>('/api/orgs', { method: 'POST', body: JSON.stringify({ code: dlg.code, name: dlg.name }) })
        setMsg(`Organização "${o.name}" criada — abrindo…`)
        setTimeout(() => setOrg(o.code), 600)
      } else {
        await api(`/api/orgs/${dlg.code}`, { method: 'PATCH', body: JSON.stringify({ name: dlg.name }) })
        setMsg('Organização renomeada.')
        setDlg(null); void load()
      }
    } catch (e) { setErr(String((e as Error).message).replace(/^\d+ /, '')) }
    finally { setBusy(false) }
  }

  const remove = async () => {
    if (!delOrg) return
    setBusy(true); setErr('')
    try {
      await api(`/api/orgs/${delOrg.code}`, { method: 'DELETE' })
      const rest = orgs.filter((o) => o.code !== delOrg.code)
      setDelOrg(null)
      if (currentOrg() === delOrg.code || !currentOrg()) {
        setMsg('Organização excluída — abrindo outra…')
        setTimeout(() => setOrg(rest[0]?.code ?? ''), 600)
      } else { setMsg('Organização excluída.'); void load() }
    } catch (e) { setErr(String((e as Error).message).replace(/^\d+ /, '')) }
    finally { setBusy(false) }
  }

  const active = currentOrg()
  return (
    <>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 2.5 }}>
        <Button size="small" variant="contained" startIcon={<AddIcon />} disabled={!can}
          onClick={() => { setDlg({ mode: 'new', code: '', name: '' }); setTouched(false); setErr('') }}>Nova organização</Button>
      </Box>
      <Panel title="Organizações (tenants)" subtitle="Cada organização é uma base isolada: conexões, empresas, custos e inventário próprios. A organização demo pode ser usada para apresentações.">
        <Paper variant="outlined">
          <Table size="small">
            <TableHead><TableRow>
              <TableCell>Nome</TableCell><TableCell>Código</TableCell><TableCell>Tipo</TableCell><TableCell align="right">Ações</TableCell>
            </TableRow></TableHead>
            <TableBody>
              {orgs.map((o) => (
                <TableRow key={o.code} selected={o.code === active}>
                  <TableCell>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>{o.name}</Typography>
                    {o.code === active && <Chip size="small" label="ativa" color="primary" variant="outlined" sx={{ ml: 1, height: 18, fontSize: 10 }} />}
                  </TableCell>
                  <TableCell><Typography variant="body2" color="text.secondary" sx={{ fontFamily: 'monospace' }}>{o.code}</Typography></TableCell>
                  <TableCell>{o.is_demo ? <Chip size="small" label="demo" color="warning" variant="outlined" /> : <Chip size="small" label="real" variant="outlined" />}</TableCell>
                  <TableCell align="right">
                    <Tooltip title="Abrir esta organização"><span>
                      <IconButton size="small" disabled={o.code === active} onClick={() => setOrg(o.code)}><OpenInNewIcon fontSize="small" /></IconButton>
                    </span></Tooltip>
                    <Tooltip title="Renomear"><span>
                      <IconButton size="small" disabled={!can} onClick={() => { setDlg({ mode: 'edit', code: o.code, name: o.name }); setErr('') }}><EditOutlinedIcon fontSize="small" /></IconButton>
                    </span></Tooltip>
                    <Tooltip title="Excluir organização e todos os dados"><span>
                      <IconButton size="small" color="error" disabled={!can || orgs.length <= 1} onClick={() => { setDelOrg(o); setConfirmCode(''); setErr('') }}><DeleteOutlineIcon fontSize="small" /></IconButton>
                    </span></Tooltip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      </Panel>

      <Dialog open={!!dlg} onClose={() => setDlg(null)} fullWidth maxWidth="xs">
        <DialogTitle>{dlg?.mode === 'new' ? 'Nova organização' : 'Renomear organização'}</DialogTitle>
        <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: '8px !important' }}>
          <TextField label="Nome" size="small" autoFocus value={dlg?.name ?? ''}
            onChange={(e) => setDlg((d) => d && { ...d, name: e.target.value, code: d.mode === 'new' && !touched ? slug(e.target.value) : d.code })} />
          {dlg?.mode === 'new' && (
            <TextField label="Código (slug)" size="small" value={dlg.code}
              onChange={(e) => { setTouched(true); setDlg((d) => d && { ...d, code: e.target.value }) }}
              helperText="Minúsculas, números, '-' ou '_'. Não pode ser alterado depois." />)}
          {dlg?.mode === 'new' && <Alert severity="info" sx={{ py: 0 }}>A organização nasce vazia. Os dados chegam pelas conexões cloud na aba Contas Cloud.</Alert>}
          {err && <Alert severity="error">{err}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDlg(null)}>Cancelar</Button>
          <Button variant="contained" disabled={busy || !dlg?.name.trim() || (dlg?.mode === 'new' && !dlg?.code)} onClick={save}>
            {dlg?.mode === 'new' ? 'Criar e abrir' : 'Salvar'}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!delOrg} onClose={() => setDelOrg(null)} fullWidth maxWidth="xs">
        <DialogTitle>Excluir organização</DialogTitle>
        <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: '8px !important' }}>
          <Alert severity="error">
            Excluir <b>{delOrg?.name}</b> remove definitivamente todas as conexões cloud, empresas, custos, inventário e regras de rateio dela. Essa ação não pode ser desfeita.
          </Alert>
          <TextField size="small" label={`Digite "${delOrg?.code}" para confirmar`} value={confirmCode} onChange={(e) => setConfirmCode(e.target.value)} />
          {err && <Alert severity="error">{err}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDelOrg(null)}>Cancelar</Button>
          <Button variant="contained" color="error" disabled={busy || confirmCode !== delOrg?.code} onClick={remove}>Excluir definitivamente</Button>
        </DialogActions>
      </Dialog>

      <Snackbar open={!!msg} autoHideDuration={5000} onClose={() => setMsg('')} message={msg} />
    </>
  )
}
