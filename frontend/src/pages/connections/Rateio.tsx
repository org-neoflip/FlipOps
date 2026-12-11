import { useState } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  Divider, IconButton, MenuItem, Paper, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, TextField, Tooltip, Typography
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutlineOutlined'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import CorporateFareIcon from '@mui/icons-material/CorporateFareOutlined'
import RefreshIcon from '@mui/icons-material/Refresh'
import { api, useApi, useCanWrite, useMeta } from '../../api'
import { Grid, InfoHint, Kpi, Loading, Panel } from '../../components/ui'
import { num } from '../../format'
import { C } from '../../theme'

const PROVIDER_LABEL: Record<string, string> = { oci: 'Oracle OCI', gcp: 'Google Cloud', aws: 'AWS', azure: 'Azure', huawei: 'Huawei Cloud' }
const PROVIDER_COLOR: Record<string, { bg: string; text: string; border: string }> = {
  oci: { bg: '#FFF4ED', text: '#B93815', border: '#FECDCA' },
  gcp: { bg: '#EFF8FF', text: '#175CD3', border: '#B2DDFF' },
  aws: { bg: '#FFF6ED', text: '#C4320A', border: '#FEDF89' },
  azure: { bg: '#F0F9FF', text: '#026AA2', border: '#B9E6FE' },
  huawei: { bg: '#FEF3F2', text: '#B42318', border: '#FECDCA' }
}

const COLORS = ['#6366f1', '#0ea5e9', '#10b981', '#f59e0b', '#ef4444', '#ec4899', '#14b8a6', '#8b5cf6']

export default function Rateio({ embedded = false }: { embedded?: boolean }) {
  const meta = useMeta()
  const can = useCanWrite()
  const [msg, setMsg] = useState<{ text: string; err?: boolean } | null>(null)
  const [dlg, setDlg] = useState<'entity' | 'map' | null>(null)
  const [editing, setEditing] = useState<any>(null)
  const [tick, setTick] = useState(0)

  const ents = useApi<any[]>('/api/company', [tick])
  const maps = useApi<any[]>('/api/mapping/rules', [tick])
  const refresh = () => setTick((t) => t + 1)

  const entities = ents.data ?? []
  const items = maps.data ?? []

  const delEntity = async (e: any) => {
    if (!window.confirm(`Excluir a empresa "${e.name}"? As regras de atribuição associadas também serão removidas.`)) return
    try {
      await api(`/api/company/${e.code}`, { method: 'DELETE' })
      setMsg({ text: `Empresa "${e.name}" excluída.` })
      refresh()
    } catch (err: any) {
      setMsg({ text: err.message, err: true })
    }
  }

  const delMap = async (m: any) => {
    try {
      await api(`/api/mapping/rules/${m.id}`, { method: 'DELETE' })
      setMsg({ text: 'Regra de atribuição removida.' })
      refresh()
    } catch (err: any) {
      setMsg({ text: err.message, err: true })
    }
  }

  const headerActions = (
    <>
      <Button size="small" startIcon={<RefreshIcon />} onClick={refresh}>
        Atualizar
      </Button>
      <Button
        size="small"
        variant="outlined"
        startIcon={<AddIcon />}
        onClick={() => { setEditing(null); setDlg('map') }}
        disabled={!can || !entities.length}
      >
        Nova Regra
      </Button>
      <Button
        size="small"
        variant="contained"
        startIcon={<AddIcon />}
        onClick={() => { setEditing(null); setDlg('entity') }}
        disabled={!can}
      >
        Nova Empresa
      </Button>
    </>
  )

  return (
    <>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1.5, mb: 2.5, flexWrap: 'wrap' }}>
        {headerActions}
      </Box>

      {msg && (
        <Alert severity={msg.err ? 'error' : 'success'} onClose={() => setMsg(null)} sx={{ mb: 2 }}>
          {msg.text}
        </Alert>
      )}

      <Grid cols="repeat(auto-fit,minmax(210px,1fr))">
        <Kpi label="Empresas Mapeadas" value={num(entities.length)} accent={C.indigo} sub="entidades de negócio / unidades" />
        <Kpi label="Regras de Atribuição" value={num(items.length)} accent={C.teal} sub="mapeamentos ativos" />
        <Kpi label="Provedores Cobertos" value={num(new Set(items.map((m: any) => m.cloud_code)).size)} sub="com regras de rateio" />
      </Grid>

      <Grid cols="repeat(auto-fit,minmax(420px,1fr))">
        {/* Tabela de Empresas do Grupo */}
        <Panel
          pad={0}
          sx={{
            overflow: 'hidden',
            maxWidth: '100%'
          }}
        >
          <Box
            sx={{
              px: 3,
              py: 2.5,
              borderBottom: '1px solid #EAECF0',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 2,
              flexWrap: 'wrap'
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Typography variant="h6" component="h2" sx={{ fontWeight: 700, fontSize: 18, color: '#101828' }}>
                Empresas do Grupo ({entities.length})
              </Typography>
              <InfoHint title="Empresas do Grupo">Entidades de negócio que recebem rateio de custos cloud (unidades, BU's, centros de custo).</InfoHint>
            </Box>
          </Box>

          {!ents.data ? <Loading error={ents.error} /> : (
            <TableContainer sx={{ maxWidth: '100%', overflowX: 'auto' }}>
              <Table size="small" sx={{ '& th:first-of-type, & td:first-of-type': { pl: 3 }, '& th:last-of-type, & td:last-of-type': { pr: 3 } }}>
                <TableHead>
                  <TableRow sx={{ '& th': { fontWeight: 600, color: '#475467', backgroundColor: '#F9FAFB' } }}>
                    <TableCell>Nome da Empresa / Unidade</TableCell>
                    <TableCell>Segmento</TableCell>
                    <TableCell align="right">Regras</TableCell>
                    <TableCell align="right">Ações</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {entities.map((e: any) => (
                    <TableRow key={e.id} hover>
                      <TableCell>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                          <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: e.color || C.indigo, flexShrink: 0 }} />
                          <CorporateFareIcon sx={{ color: e.color || C.indigo, fontSize: 18 }} />
                          <Box>
                            <Typography variant="body2" sx={{ fontWeight: 600, color: '#101828' }}>
                              {e.name}
                            </Typography>
                            <Typography variant="caption" sx={{ color: '#98A2B3', display: 'block' }}>
                              {e.code}
                            </Typography>
                          </Box>
                        </Box>
                      </TableCell>
                      <TableCell sx={{ color: '#475467', fontSize: 12 }}>{e.segment ?? '—'}</TableCell>
                      <TableCell align="right">
                        <Chip
                          size="small"
                          label={`${num(e.map_count ?? 0)} regra(s)`}
                          sx={{
                            height: 20,
                            fontSize: 11,
                            fontWeight: 600,
                            backgroundColor: (e.map_count ?? 0) > 0 ? '#EEF4FF' : '#F2F4F7',
                            color: (e.map_count ?? 0) > 0 ? '#3538CD' : '#667085'
                          }}
                        />
                      </TableCell>
                      <TableCell align="right">
                        <Tooltip title="Editar empresa">
                          <IconButton size="small" disabled={!can} onClick={() => { setEditing(e); setDlg('entity') }}>
                            <EditOutlinedIcon fontSize="small" />
                          </IconButton>
                        </Tooltip>
                        <Tooltip title="Excluir empresa">
                          <IconButton size="small" disabled={!can} color="error" onClick={() => delEntity(e)}>
                            <DeleteOutlineIcon fontSize="small" />
                          </IconButton>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  ))}
                  {!entities.length && (
                    <TableRow>
                      <TableCell colSpan={4} sx={{ textAlign: 'center', py: 4 }}>
                        <Typography variant="body2" color="text.secondary">
                          Nenhuma empresa cadastrada. Cadastre as empresas do grupo para habilitar o rateio.
                        </Typography>
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Panel>

        {/* Tabela de Regras de Atribuição */}
        <Panel
          pad={0}
          sx={{
            overflow: 'hidden',
            maxWidth: '100%'
          }}
        >
          <Box
            sx={{
              px: 3,
              py: 2.5,
              borderBottom: '1px solid #EAECF0',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 2,
              flexWrap: 'wrap'
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Typography variant="h6" component="h2" sx={{ fontWeight: 700, fontSize: 18, color: '#101828' }}>
                Regras de Atribuição & Rateio ({items.length})
              </Typography>
              <InfoHint title="Regras de Atribuição">Cada regra liga um critério (compartment OCI, conta ou tag) a uma empresa. É o que faz o custo de um recurso cair na empresa certa nas telas de Custos.</InfoHint>
            </Box>
          </Box>

          {!maps.data ? <Loading error={maps.error} /> : (
            <TableContainer sx={{ maxWidth: '100%', overflowX: 'auto' }}>
              <Table size="small" sx={{ '& th:first-of-type, & td:first-of-type': { pl: 3 }, '& th:last-of-type, & td:last-of-type': { pr: 3 } }}>
                <TableHead>
                  <TableRow sx={{ '& th': { fontWeight: 600, color: '#475467', backgroundColor: '#F9FAFB' } }}>
                    <TableCell>Empresa Alvo</TableCell>
                    <TableCell>Nuvem</TableCell>
                    <TableCell>Critério</TableCell>
                    <TableCell>Valor de Match</TableCell>
                    <TableCell align="right">Ação</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {items.map((m: any) => {
                    const pColor = PROVIDER_COLOR[m.cloud_code] ?? { bg: '#F2F4F7', text: '#344054', border: '#D0D5DD' }
                    return (
                      <TableRow key={m.id} hover>
                        <TableCell sx={{ fontWeight: 600, color: '#101828' }}>
                          {m.company_name}
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={PROVIDER_LABEL[m.cloud_code] ?? m.cloud_name ?? m.cloud_code}
                            sx={{
                              backgroundColor: pColor.bg,
                              color: pColor.text,
                              border: `1px solid ${pColor.border}`,
                              fontWeight: 600,
                              fontSize: 11
                            }}
                          />
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            variant="outlined"
                            label={m.match_kind === 'compartment' ? 'Compartment' : m.match_kind === 'account' ? 'Conta' : 'Tag Label'}
                            sx={{ height: 20, fontSize: 11, fontWeight: 500 }}
                          />
                        </TableCell>
                        <TableCell sx={{ maxWidth: 280 }}>
                          <Typography
                            variant="body2"
                            sx={{
                              fontFamily: 'monospace',
                              fontSize: 11,
                              color: '#344054',
                              backgroundColor: '#F8F9FA',
                              p: 0.75,
                              borderRadius: 1,
                              wordBreak: 'break-word',
                              overflowWrap: 'anywhere',
                              display: 'inline-block',
                              maxWidth: '100%'
                            }}
                          >
                            {m.match_value}
                          </Typography>
                        </TableCell>
                        <TableCell align="right">
                          <Tooltip title="Excluir regra">
                            <IconButton size="small" disabled={!can} color="error" onClick={() => delMap(m)}>
                              <DeleteOutlineIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                  {!items.length && (
                    <TableRow>
                      <TableCell colSpan={5} sx={{ textAlign: 'center', py: 4 }}>
                        <Typography variant="body2" color="text.secondary">
                          Nenhuma regra cadastrada. Associe um OCID de compartment ou Tag a uma empresa para ratear custos.
                        </Typography>
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Panel>
      </Grid>

      {/* Dialog Empresa — Idêntico ao EntityDialog do FlipMine */}
      {dlg === 'entity' && (
        <EntityDialog
          entity={editing}
          onClose={(saved) => {
            setDlg(null)
            setEditing(null)
            if (saved) {
              setMsg({ text: editing ? 'Empresa atualizada.' : 'Empresa cadastrada.' })
              refresh()
            }
          }}
        />
      )}

      {/* Dialog Regra de Atribuição — Idêntico ao MapDialog do FlipMine */}
      {dlg === 'map' && (
        <MapDialog
          clouds={meta.clouds}
          entities={entities}
          onClose={(saved) => {
            setDlg(null)
            if (saved) {
              setMsg({ text: 'Regra de atribuição cadastrada.' })
              refresh()
            }
          }}
        />
      )}
    </>
  )
}

function EntityDialog({ entity, onClose }: { entity?: any; onClose: (saved?: boolean) => void }) {
  const [name, setName] = useState(entity?.name ?? '')
  const [code, setCode] = useState(entity?.code ?? '')
  const [segment, setSegment] = useState(entity?.segment ?? '')
  const [color, setColor] = useState(entity?.color ?? COLORS[0])
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const save = async () => {
    setSaving(true)
    setErr(null)
    try {
      if (entity) {
        await api(`/api/company/${entity.code}`, {
          method: 'PATCH',
          body: JSON.stringify({ name: name.trim(), segment: segment.trim() || null, color })
        })
      } else {
        const slug = code.trim().toLowerCase() || name.trim().toLowerCase().replace(/[^a-z0-9_-]/g, '-')
        await api('/api/company', {
          method: 'POST',
          body: JSON.stringify({ code: slug, name: name.trim(), segment: segment.trim() || null, color })
        })
      }
      onClose(true)
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onClose={() => onClose()} maxWidth="xs" fullWidth slotProps={{ paper: { sx: { borderRadius: 2.5 } } }}>
      <DialogTitle sx={{ fontWeight: 700 }}>
        {entity ? `Editar: ${entity.name}` : 'Nova Empresa / Unidade'}
      </DialogTitle>
      <DialogContent sx={{ display: 'grid', gap: 2, pt: '12px !important' }}>
        {!entity && (
          <TextField
            size="small"
            label="Código identificador (slug)"
            placeholder="ex.: movida, jsl, neoflip"
            required
            value={code}
            onChange={(e) => setCode(e.target.value.toLowerCase())}
            helperText="Usado em regras e relatórios. Letras minúsculas, números e hífens."
          />
        )}
        <TextField
          size="small"
          label="Nome da Empresa"
          placeholder="ex.: Movida Locação de Veículos"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <TextField
          size="small"
          label="Segmento de Negócio"
          placeholder="ex.: Logística, Mobilidade, Holding"
          value={segment}
          onChange={(e) => setSegment(e.target.value)}
        />

        <Box>
          <Typography variant="caption" sx={{ fontWeight: 600, color: '#475467', display: 'block', mb: 1 }}>
            Cor de Identificação
          </Typography>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
            {COLORS.map((col) => (
              <Box
                key={col}
                onClick={() => setColor(col)}
                sx={{
                  width: 24,
                  height: 24,
                  borderRadius: '50%',
                  bgcolor: col,
                  cursor: 'pointer',
                  outline: color === col ? `3px solid ${C.navy}` : 'none',
                  outlineOffset: 2,
                  transition: 'outline 0.15s'
                }}
              />
            ))}
          </Box>
        </Box>

        {err && <Alert severity="error">{err}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={() => onClose()}>Cancelar</Button>
        <Button variant="contained" onClick={save} disabled={!name.trim() || (!entity && !code.trim()) || saving}>
          {saving ? 'Salvando…' : 'Salvar Empresa'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

function MapDialog({ clouds, entities, onClose }: { clouds: any[]; entities: any[]; onClose: (saved?: boolean) => void }) {
  const [cloud, setCloud] = useState(clouds[0]?.code ?? 'oci')
  const [company, setCompany] = useState(entities[0]?.code ?? '')
  const [kind, setKind] = useState<'compartment' | 'tag' | 'account'>('tag')
  const [val, setVal] = useState('')
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const save = async () => {
    setSaving(true)
    setErr(null)
    try {
      await api('/api/mapping/rules', {
        method: 'POST',
        body: JSON.stringify({
          cloud_code: cloud,
          company,
          match_kind: kind,
          match_value: val.trim()
        })
      })
      onClose(true)
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onClose={() => onClose()} maxWidth="sm" fullWidth slotProps={{ paper: { sx: { borderRadius: 2.5 } } }}>
      <DialogTitle sx={{ fontWeight: 700 }}>Nova Regra de Atribuição & Rateio</DialogTitle>
      <DialogContent sx={{ display: 'grid', gap: 2, pt: '12px !important' }}>
        <Alert severity="info" sx={{ fontSize: 12 }}>
          Recursos que baterem com este critério terão seus custos alocados à empresa selecionada nas telas executivas.
        </Alert>

        <Box sx={{ display: 'flex', gap: 2 }}>
          <TextField
            select
            size="small"
            label="Provedor de Nuvem"
            value={cloud}
            onChange={(e) => setCloud(e.target.value)}
            sx={{ flex: 1 }}
          >
            {clouds.map((c) => (
              <MenuItem key={c.code} value={c.code}>
                {PROVIDER_LABEL[c.code] ?? c.name}
              </MenuItem>
            ))}
          </TextField>

          <TextField
            select
            size="small"
            label="Empresa Alvo"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            sx={{ flex: 1 }}
          >
            {entities.map((e) => (
              <MenuItem key={e.code} value={e.code}>
                {e.name}
              </MenuItem>
            ))}
          </TextField>
        </Box>

        <TextField
          select
          size="small"
          label="Critério de Atribuição"
          value={kind}
          onChange={(e) => setKind(e.target.value as any)}
        >
          <MenuItem value="tag">Por Tag / Label (Chave=Valor)</MenuItem>
          <MenuItem value="compartment">Por Compartment (OCID OCI)</MenuItem>
          <MenuItem value="account">Por ID Externo da Conta / Projeto</MenuItem>
        </TextField>

        <TextField
          size="small"
          label={
            kind === 'compartment'
              ? 'OCID do Compartment'
              : kind === 'account'
              ? 'ID externo da conta / Projeto GCP'
              : 'Tag no formato Chave=Valor'
          }
          placeholder={
            kind === 'compartment'
              ? 'ocid1.compartment.oc1..aaaaaaa...'
              : kind === 'account'
              ? 'ex.: 123456789012 ou meup-projeto-prod'
              : 'ex.: Empresa=Movida ou cost_center=logistica'
          }
          required
          value={val}
          onChange={(e) => setVal(e.target.value)}
          helperText={
            kind === 'compartment'
              ? 'Todos os recursos deste compartment e sub-compartments serão atribuídos a esta empresa.'
              : kind === 'account'
              ? 'Toda a conta ou projeto será atribuído integralmente a esta empresa.'
              : 'Case-sensitive. Recursos ou compartments que possuam essa tag exata serão rateados.'
          }
        />

        {err && <Alert severity="error">{err}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={() => onClose()}>Cancelar</Button>
        <Button variant="contained" onClick={save} disabled={!val.trim() || saving}>
          {saving ? 'Criando…' : 'Criar Regra'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
