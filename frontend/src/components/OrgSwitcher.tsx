import { useState } from 'react'
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControl, MenuItem, Select, TextField, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import BusinessIcon from '@mui/icons-material/BusinessOutlined'
import { api, currentOrg, setOrg, useCanWrite } from '../api'

export type OrgOption = { code: string; name: string; is_demo: boolean }
const NEW = '__new__'
const slug = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 30)

export function OrgSwitcher({ orgs, active, demo }: { orgs: OrgOption[]; active: string; demo: boolean }) {
  const can = useCanWrite()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [touched, setTouched] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const create = async () => {
    setBusy(true); setErr('')
    try { const o = await api<OrgOption>('/api/orgs', { method: 'POST', body: JSON.stringify({ code, name }) }); setOrg(o.code) }
    catch (e) { setErr(String((e as Error).message).replace(/^\d+ /, '')) }
    finally { setBusy(false) }
  }

  return (<>
    <FormControl size="small" fullWidth>
      <Select value={currentOrg() || active} onChange={(e) => (e.target.value === NEW ? setOpen(true) : setOrg(e.target.value))}
        inputProps={{ 'aria-label': 'Organização' }}
        renderValue={(v) => {
          const o = orgs.find((x) => x.code === v)
          return (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, overflow: 'hidden' }}>
              <BusinessIcon sx={{ fontSize: 15, color: '#818CF8', flexShrink: 0 }} />
              <Typography variant="caption" noWrap sx={{ fontWeight: 600, color: '#E6EAF2' }}>{o?.name ?? v}{o?.is_demo ? ' (demo)' : ''}</Typography>
            </Box>
          )
        }}
        sx={{ fontSize: 12.5, height: 34, color: '#E6EAF2',
          bgcolor: demo ? 'rgba(251,191,36,.10)' : 'rgba(255,255,255,.05)',
          '& .MuiOutlinedInput-notchedOutline': { borderColor: 'rgba(129,140,248,.2)' },
          '&:hover .MuiOutlinedInput-notchedOutline': { borderColor: 'rgba(129,140,248,.4)' },
          '& .MuiSvgIcon-root': { color: '#818CF8' } }}>
        {orgs.map((o) => <MenuItem key={o.code} value={o.code} sx={{ fontSize: 13 }}>{o.name}{o.is_demo ? ' (demo)' : ''}</MenuItem>)}
        {can && (<><Divider />
        <MenuItem value={NEW} sx={{ fontSize: 13, color: 'primary.main', fontWeight: 600 }}><AddIcon sx={{ fontSize: 16, mr: 0.75 }} />Nova organização</MenuItem></>)}
      </Select>
    </FormControl>
    <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="xs">
      <DialogTitle>Nova organização</DialogTitle>
      <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: '8px !important' }}>
        <TextField label="Nome" size="small" autoFocus value={name} onChange={(e) => { setName(e.target.value); if (!touched) setCode(slug(e.target.value)) }} />
        <TextField label="Código (slug)" size="small" value={code} onChange={(e) => { setTouched(true); setCode(e.target.value) }}
          helperText="Minúsculas, números, '-' ou '_'. Usado para alternar entre organizações." />
        <Alert severity="info" sx={{ py: 0 }}>A organização nasce vazia. Os dados chegam pelas conexões cloud em Configurações.</Alert>
        {err && <Alert severity="error">{err}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button onClick={() => setOpen(false)}>Cancelar</Button>
        <Button variant="contained" disabled={busy || !name.trim() || !code} onClick={create}>Criar e abrir</Button>
      </DialogActions>
    </Dialog>
  </>)
}
