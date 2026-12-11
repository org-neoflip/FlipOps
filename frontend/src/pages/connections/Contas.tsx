import { useEffect, useRef, useState } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  Divider, IconButton, LinearProgress, MenuItem, Paper, Table, TableBody, TableCell,
  TableContainer, TableHead, TableRow, TextField, Tooltip, Typography
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import RefreshIcon from '@mui/icons-material/Refresh'
import SyncIcon from '@mui/icons-material/Sync'
import NetworkCheckIcon from '@mui/icons-material/NetworkCheck'
import HistoryIcon from '@mui/icons-material/History'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import PowerSettingsNewIcon from '@mui/icons-material/PowerSettingsNew'
import CloudQueueIcon from '@mui/icons-material/CloudQueueOutlined'
import LockOutlinedIcon from '@mui/icons-material/LockOutlined'
import CloseIcon from '@mui/icons-material/CloseOutlined'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutlineOutlined'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import { api, useApi, useCanWrite, useMeta } from '../../api'
import { Grid, InfoHint, Kpi, Loading, Panel, StatusChip } from '../../components/ui'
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

const dt = (s?: string) => (s ? new Date(s).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—')

export default function Contas({ embedded = false }: { embedded?: boolean }) {
  const meta = useMeta()
  const can = useCanWrite()
  const [rev, setRev] = useState(0)
  const [msg, setMsg] = useState<{ text: string; ok?: boolean } | null>(null)
  const [dlg, setDlg] = useState<'new' | 'edit' | null>(null)
  const [editing, setEditing] = useState<any>(null)
  const [live, setLive] = useState<Record<number, { done: number; total: number | null; resources: number }>>({})
  const [runsDlg, setRunsDlg] = useState<any>(null)
  const [runsData, setRunsData] = useState<any[]>([])
  const [fix, setFix] = useState<{ run: any; assets: any[]; asset: string; busy: boolean; result: any; err: string | null } | null>(null)
  const timers = useRef<Record<number, ReturnType<typeof setInterval>>>({})

  const conns = useApi<any[]>('/api/connections', [rev])
  const prov = useApi<any[]>('/api/connections/providers', [])
  const refresh = () => setRev((r) => r + 1)

  const items = conns.data ?? []
  const specs = prov.data ?? []

  const act = async (fn: () => Promise<any>, okText: string) => {
    try {
      const r = await fn()
      setMsg({ text: r?.message ?? okText, ok: r?.ok ?? true })
      refresh()
    } catch (e: any) {
      setMsg({ text: e.message, ok: false })
    }
  }

  const test = (c: any) => act(() => api(`/api/connections/${c.id}/test`, { method: 'POST' }), 'Conexão validada com sucesso.')

  const toggle = async (c: any) => {
    const next = !c.sync_enabled
    await api(`/api/connections/${c.id}/toggle?sync_enabled=${next}`, { method: 'PATCH' })
    setMsg({ text: `Conexão ${c.display_name} ${next ? 'ativada' : 'desativada'}.`, ok: true })
    refresh()
  }

  const del = async (c: any) => {
    if (!window.confirm(`Excluir a conexão "${c.display_name}"?`)) return
    try {
      await api(`/api/connections/${c.id}`, { method: 'DELETE' })
      setMsg({ text: `Conexão "${c.display_name}" excluída.`, ok: true })
      refresh()
    } catch (e: any) {
      setMsg({ text: e.message, ok: false })
    }
  }

  const openRuns = async (c: any) => {
    setRunsDlg(c)
    try {
      const data = await api(`/api/connections/runs?connection_id=${c.id}&limit=15`)
      setRunsData(data)
    } catch {
      setRunsData([])
    }
  }

  const openFix = async (r: any) => {
    setFix({ run: r, assets: [], asset: '', busy: true, result: null, err: null })
    try {
      const assets: any[] = await api('/api/connections/framework-assets')
      setFix((f) => f && { ...f, assets, asset: assets[0]?.id ?? '', busy: false })
    } catch (e: any) {
      setFix((f) => f && { ...f, busy: false, err: e.message })
    }
  }

  const askFix = async () => {
    if (!fix?.asset) return
    setFix((f) => f && { ...f, busy: true, err: null, result: null })
    try {
      const result = await api(`/api/connections/runs/${fix.run.id}/suggest-fix`, { method: 'POST', body: JSON.stringify({ asset: fix.asset }) })
      setFix((f) => f && { ...f, busy: false, result })
    } catch (e: any) {
      setFix((f) => f && { ...f, busy: false, err: e.message })
    }
  }

  const pollRun = (cid: number, afterId: number) => {
    if (timers.current[cid]) return
    let misses = 0
    const tick = async () => {
      try {
        const runs: any[] = await api(`/api/connections/runs?connection_id=${cid}&limit=5`)
        const r = (runs || []).find((x: any) => x.id > afterId)
        if (!r) {
          if (++misses > 240) { clearInterval(timers.current[cid]); delete timers.current[cid] }
          return
        }
        misses = 0
        if (r.status === 'running') {
          const st = r.stats || {}
          setLive((prev) => ({
            ...prev,
            [cid]: {
              done: st.compartments_done ?? 0,
              total: st.compartments_total ?? null,
              resources: st.resources ?? 0,
            }
          }))
        } else {
          clearInterval(timers.current[cid]); delete timers.current[cid]
          setLive((prev) => { const n = { ...prev }; delete n[cid]; return n })
          const st = r.stats || {}
          setMsg(r.status === 'success'
            ? { text: `Sync concluído (${r.status}): ${num(st.resources ?? r.rows_resources ?? 0)} recursos, ${num(st.cost_rows ?? r.rows_cost ?? 0)} custos.`, ok: true }
            : { text: `Sync ${r.status}: ${r.message || 'Erro na execução'} — veja detalhes em Execuções.`, ok: false })
          refresh()
          if (r.status === 'error') {
            const current = items.find((x: any) => x.id === cid)
            openRuns(current ?? { id: cid, display_name: 'conexão' })
          }
        }
      } catch { /* retry */ }
    }
    tick()
    timers.current[cid] = setInterval(tick, 2500)
  }

  const sync = async (c: any) => {
    try {
      const prev: any[] = await api(`/api/connections/runs?connection_id=${c.id}&limit=1`).catch(() => [])
      await api(`/api/connections/${c.id}/sync`, { method: 'POST' })
      setLive((prevLive) => ({ ...prevLive, [c.id]: { done: 0, total: null, resources: 0 } }))
      pollRun(c.id, prev?.[0]?.id ?? 0)
      setMsg({ text: 'Sincronização iniciada.', ok: true })
    } catch (e: any) {
      setMsg({ text: e.message, ok: false })
    }
  }

  // KPIs
  const totalAccounts = items.length
  const totalResources = items.reduce((acc, x) => acc + (x.resource_count || 0), 0)
  const connectedCount = items.filter((x) => x.status === 'connected').length
  const liveCount = items.filter((x) => x.mode === 'live').length

  return (
    <>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1.5, mb: 2.5 }}>
        <Button size="small" startIcon={<RefreshIcon />} onClick={refresh}>Atualizar</Button>
        <Button size="small" variant="contained" startIcon={<AddIcon />} disabled={!can} onClick={() => setDlg('new')}>Nova conta</Button>
      </Box>

      {msg && (
        <Alert severity={msg.ok === false ? 'error' : 'success'} sx={{ mb: 2 }} onClose={() => setMsg(null)}>
          {msg.text}
        </Alert>
      )}

      <Grid cols="repeat(auto-fit,minmax(200px,1fr))">
        <Kpi label="Contas conectadas" value={num(totalAccounts)} sub={`${num(connectedCount)} ativas`} accent={C.indigo} />
        <Kpi label="Recursos inventariados" value={num(totalResources)} sub="inventário coletado" accent={C.teal} />
        <Kpi label="Modo Live" value={num(liveCount)} sub={`${num(totalAccounts - liveCount)} em demonstração`} accent={C.amber} />
        <Kpi label="Status geral" value={connectedCount === totalAccounts && totalAccounts > 0 ? 'CONECTADO' : totalAccounts === 0 ? 'SEM CONTAS' : 'ATENÇÃO'} sub="estado das conexões" />
      </Grid>

      {/* Cards de Contas Conectadas */}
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
              Contas configuradas ({items.length})
            </Typography>
            <InfoHint title="Contas configuradas">Cada linha é uma conta cloud conectada. As colunas mostram provedor, identificador (tenancy/conta), quantidade de recursos inventariados, última sincronização e status da credencial.</InfoHint>
          </Box>
        </Box>

        {!conns.data ? <Loading error={conns.error} /> : (
          <TableContainer sx={{ maxWidth: '100%', overflowX: 'auto' }}>
            <Table size="small" sx={{ '& th:first-of-type, & td:first-of-type': { pl: 3 }, '& th:last-of-type, & td:last-of-type': { pr: 3 } }}>
              <caption style={{ position: 'absolute', left: -9999 }}>Contas cloud conectadas</caption>
              <TableHead>
                <TableRow sx={{ '& th': { fontWeight: 600, color: '#475467', backgroundColor: '#F9FAFB' } }}>
                  <TableCell>Conta / Tenancy</TableCell>
                  <TableCell>Provedor</TableCell>
                  <TableCell>Identificador / Região</TableCell>
                  <TableCell align="right">Recursos</TableCell>
                  <TableCell>Último sync</TableCell>
                  <TableCell>Status da execução</TableCell>
                  <TableCell align="center">Credencial</TableCell>
                  <TableCell align="right">Ações</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {items.map((a: any) => {
                  const pColor = PROVIDER_COLOR[a.cloud_code] ?? { bg: '#F2F4F7', text: '#344054', border: '#D0D5DD' }
                  const isLive = !!live[a.id]
                  const region = a.config?.region ?? 'região global'
                  return (
                    <TableRow
                      key={a.id}
                      hover
                      sx={{
                        opacity: a.sync_enabled ? 1 : 0.6,
                        transition: 'background-color 0.15s'
                      }}
                    >
                      <TableCell>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.2 }}>
                          <CloudQueueIcon sx={{ color: C.indigo, fontSize: 20 }} />
                          <Box>
                            <Typography variant="body2" sx={{ fontWeight: 600, color: '#101828' }}>
                              {a.display_name}
                            </Typography>
                            {a.company_name && (
                              <Typography variant="caption" sx={{ color: '#667085' }}>
                                empresa: {a.company_name}
                              </Typography>
                            )}
                            {!a.sync_enabled && (
                              <Chip size="small" label="desativada" sx={{ height: 18, fontSize: 10, ml: 0.5, backgroundColor: '#F2F4F7', color: '#667085' }} />
                            )}
                            {a.mode === 'demo' && (
                              <Chip size="small" label="demo" sx={{ height: 18, fontSize: 10, ml: 0.5, backgroundColor: '#FEF3F2', color: '#B42318' }} />
                            )}
                          </Box>
                        </Box>
                      </TableCell>

                      <TableCell>
                        <Chip
                          size="small"
                          label={PROVIDER_LABEL[a.cloud_code] ?? a.cloud_code}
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
                        <Tooltip title={a.external_id ?? a.config?.tenancy ?? a.config?.project_id ?? ''}>
                          <Typography
                            variant="body2"
                            sx={{
                              fontFamily: 'monospace',
                              fontSize: 11,
                              color: '#344054',
                              maxWidth: 180,
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap'
                            }}
                          >
                            {a.external_id ? (a.external_id.length > 24 ? `${a.external_id.slice(0, 12)}…${a.external_id.slice(-8)}` : a.external_id) : (a.config?.tenancy ? `${a.config.tenancy.slice(0, 12)}…${a.config.tenancy.slice(-8)}` : '—')}
                          </Typography>
                        </Tooltip>
                        <Typography variant="caption" sx={{ color: '#667085', display: 'block' }}>
                          {region}
                        </Typography>
                      </TableCell>

                      <TableCell align="right">
                        <Typography variant="body2" sx={{ fontWeight: 600 }}>
                          {num(a.resource_count ?? 0)}
                        </Typography>
                      </TableCell>

                      <TableCell>
                        <Typography variant="body2" sx={{ fontSize: 12 }}>
                          {dt(a.last_sync_at)}
                        </Typography>
                      </TableCell>

                      <TableCell>
                        {isLive ? (
                          <Box sx={{ minWidth: 150 }}>
                            <Typography variant="caption" sx={{ color: C.indigo, fontWeight: 600, display: 'block', mb: 0.5 }}>
                              {live[a.id].total ? `${live[a.id].done}/${live[a.id].total} compartments` : `${num(live[a.id].resources)} recursos`}
                            </Typography>
                            <LinearProgress
                              variant={live[a.id].total ? 'determinate' : 'indeterminate'}
                              value={live[a.id].total ? Math.min(100, Math.round((100 * live[a.id].done) / live[a.id].total)) : undefined}
                              sx={{ height: 6, borderRadius: 3 }}
                            />
                          </Box>
                        ) : (
                          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                            {a.status ? <StatusChip v={a.status} /> : <Typography variant="caption" sx={{ color: '#98A2B3' }}>nunca executado</Typography>}
                          </Box>
                        )}
                      </TableCell>

                      <TableCell align="center">
                        {a.has_secret ? (
                          <Tooltip title="Chave criptografada com Fernet e armazenada em cofre interno">
                            <Chip
                              size="small"
                              icon={<LockOutlinedIcon sx={{ fontSize: '13px !important' }} />}
                              label="ativa"
                              sx={{ backgroundColor: '#ECFDF3', color: '#027A48', height: 22, fontSize: 11 }}
                            />
                          </Tooltip>
                        ) : (
                          <Chip size="small" label="ausente" sx={{ height: 22, fontSize: 11, backgroundColor: '#FEF3F2', color: '#B42318' }} />
                        )}
                      </TableCell>

                      <TableCell align="right">
                        <Box sx={{ display: 'inline-flex', gap: 0.5 }}>
                          <Tooltip title="Testar conectividade">
                            <Button size="small" variant="outlined" startIcon={<NetworkCheckIcon />} onClick={() => test(a)} disabled={!can}>
                              Testar
                            </Button>
                          </Tooltip>

                          {a.sync_enabled && (
                            <Tooltip title="Sincronizar inventário e custos agora">
                              <Button size="small" variant="contained" startIcon={<SyncIcon />} onClick={() => sync(a)} disabled={isLive || !can}>
                                Sync
                              </Button>
                            </Tooltip>
                          )}

                          <Tooltip title="Histórico de execuções">
                            <IconButton size="small" onClick={() => openRuns(a)}>
                              <HistoryIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>

                          <Tooltip title="Editar configurações da conta">
                            <IconButton size="small" disabled={!can} onClick={() => { setEditing(a); setDlg('edit') }}>
                              <EditOutlinedIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>

                          <Tooltip title={a.sync_enabled ? 'Desativar sincronização' : 'Reativar sincronização'}>
                            <IconButton size="small" disabled={!can} color={a.sync_enabled ? 'default' : 'primary'} onClick={() => toggle(a)}>
                              <PowerSettingsNewIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>

                          <Tooltip title="Excluir conexão">
                            <IconButton size="small" disabled={!can} color="error" onClick={() => del(a)}>
                              <DeleteOutlineIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        </Box>
                      </TableCell>
                    </TableRow>
                  )
                })}

                {!items.length && (
                  <TableRow>
                    <TableCell colSpan={8} sx={{ textAlign: 'center', py: 4 }}>
                      <Typography variant="body2" color="text.secondary">
                        Nenhuma conta cloud configurada neste tenant. Clique em "Nova conta" para conectar sua primeira nuvem.
                      </Typography>
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Panel>

      {/* Dialog Nova / Editar Conta — Idêntico ao AccountDialog do FlipMine */}
      {dlg && (
        <AccountDialog
          specs={specs}
          account={dlg === 'edit' ? editing : undefined}
          onClose={(done) => {
            setDlg(null)
            setEditing(null)
            if (done) refresh()
          }}
        />
      )}

      {/* Dialog Histórico de Execuções — Idêntico ao RunsDialog do FlipMine */}
      {runsDlg && (
        <Dialog open onClose={() => setRunsDlg(null)} fullWidth maxWidth="md" slotProps={{ paper: { sx: { borderRadius: 2.5 } } }}>
          <DialogTitle sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', pb: 1.5, borderBottom: '1px solid #EAECF0' }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <HistoryIcon sx={{ color: C.indigo }} />
              <Typography variant="h6" sx={{ fontWeight: 700, fontSize: 17 }}>
                Histórico de execuções — {runsDlg?.display_name ?? ''}
              </Typography>
            </Box>
            <IconButton size="small" onClick={() => setRunsDlg(null)}><CloseIcon fontSize="small" /></IconButton>
          </DialogTitle>

          <DialogContent dividers sx={{ p: 2 }}>
            {!runsData.length && (
              <Typography color="text.secondary" sx={{ py: 3, textAlign: 'center' }}>
                Nenhuma execução registrada para esta conta.
              </Typography>
            )}
            <Box sx={{ display: 'grid', gap: 1.5 }}>
              {runsData.map((r: any) => {
                const st = r.stats || {}
                const isError = r.status === 'error'
                return (
                  <Paper key={r.id} variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1, mb: 1 }}>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                        <StatusChip v={r.status} />
                        <Typography variant="body2" sx={{ fontWeight: 600 }}>
                          {dt(r.started_at)}
                        </Typography>
                      </Box>
                      <Typography variant="caption" color="text.secondary">
                        {r.finished_at ? `Duração: ${Math.max(1, Math.round((new Date(r.finished_at).getTime() - new Date(r.started_at).getTime()) / 1000))}s` : 'em andamento'}
                      </Typography>
                    </Box>

                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2, my: 1, fontSize: 13 }}>
                      <Box sx={{ display: 'flex', gap: 2.5, flexWrap: 'wrap' }}>
                        <span><strong>{num(r.rows_resources ?? st.resources ?? 0)}</strong> recursos descobertos</span>
                        {st.compartments_done !== undefined && (
                          <span><strong>{st.compartments_done}</strong> compartments processados</span>
                        )}
                        <span><strong>{num(r.rows_cost ?? st.cost_rows ?? 0)}</strong> linhas de custo coletadas</span>
                        <span><strong>{num(r.rows_recs ?? st.recs ?? 0)}</strong> recomendações</span>
                      </Box>
                    </Box>

                    {r.message && (
                      <Box sx={{ mt: 1.5, p: 1.5, backgroundColor: isError ? '#FEF3F2' : '#F9FAFB', borderRadius: 1.5, border: `1px solid ${isError ? '#FECDCA' : '#EAECF0'}` }}>
                        <Typography variant="caption" sx={{ fontWeight: 700, color: isError ? '#B42318' : '#344054', display: 'block', mb: 0.5 }}>
                          {isError ? 'Erro da execução:' : 'Log / Mensagem:'}
                        </Typography>
                        <Typography
                          variant="body2"
                          sx={{
                            fontFamily: 'monospace',
                            fontSize: 12,
                            whiteSpace: 'pre-wrap',
                            wordBreak: 'break-word',
                            overflowWrap: 'anywhere',
                            color: isError ? '#B42318' : '#344054',
                            lineHeight: 1.45
                          }}
                        >
                          {r.message}
                        </Typography>
                      </Box>
                    )}

                    {isError && (
                      <Box sx={{ mt: 1.5, display: 'flex', justifyContent: 'flex-end' }}>
                        <Button size="small" variant="outlined" color="warning" startIcon={<AutoAwesomeIcon />} onClick={() => openFix(r)} disabled={!can}>
                          Analisar erro com IA
                        </Button>
                      </Box>
                    )}
                  </Paper>
                )
              })}
            </Box>
          </DialogContent>
          <DialogActions sx={{ px: 3, py: 1.5 }}>
            <Button onClick={() => setRunsDlg(null)}>Fechar</Button>
          </DialogActions>
        </Dialog>
      )}

      {/* Dialog Sugestão de correção por agente/skill do neoflip-framework */}
      {fix && (
        <Dialog open onClose={() => setFix(null)} fullWidth maxWidth="md" slotProps={{ paper: { sx: { borderRadius: 2.5 } } }}>
          <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1, pb: 1.5, borderBottom: '1px solid #EAECF0' }}>
            <AutoAwesomeIcon sx={{ color: C.amber }} />
            <Typography variant="h6" sx={{ fontWeight: 700, fontSize: 17 }}>
              Sugestão de correção — {fix.run?.display_name ?? ''}
            </Typography>
          </DialogTitle>
          <DialogContent dividers sx={{ p: 2.5, display: 'grid', gap: 2 }}>
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'flex-end', flexWrap: 'wrap' }}>
              <TextField select size="small" label="Agente / skill do neoflip-framework" value={fix.asset} onChange={(e) => setFix({ ...fix, asset: e.target.value })} sx={{ minWidth: 320 }} disabled={fix.busy}>
                {fix.assets.map((a) => <MenuItem key={a.id} value={a.id}>{a.name} ({a.kind})</MenuItem>)}
              </TextField>
              <Button variant="contained" startIcon={<AutoAwesomeIcon />} onClick={askFix} disabled={fix.busy || !fix.asset || !can}>
                {fix.busy ? 'Analisando…' : 'Sugerir correção'}
              </Button>
            </Box>
            {fix.err && <Alert severity="error">{fix.err}</Alert>}
            {fix.busy && <LinearProgress />}
            {fix.result?.suggestion && (
              <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, backgroundColor: '#F9FAFB' }}>
                <Typography variant="caption" sx={{ fontWeight: 700, color: '#475467', display: 'block', mb: 1 }}>
                  Análise gerada por {fix.result.asset?.name ?? fix.asset}
                </Typography>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', lineHeight: 1.6 }}>{fix.result.suggestion}</Typography>
              </Paper>
            )}
          </DialogContent>
          <DialogActions sx={{ px: 3, py: 1.5 }}>
            <Button onClick={() => setFix(null)}>Fechar</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  )
}

function AccountDialog({ specs, account, onClose }: { specs: any[]; account?: any; onClose: (done?: boolean) => void }) {
  const { data: fresh } = useApi<any[]>('/api/company')
  const companies = fresh ?? []
  const [provider, setProvider] = useState(account?.cloud_code ?? 'oci')
  const [company, setCompany] = useState(account?.company_code ?? '')
  const [mode, setMode] = useState<'live' | 'demo'>(account?.mode ?? 'live')
  const spec = specs.find((s) => s.cloud === provider)
  const [name, setName] = useState(account?.display_name ?? '')
  const [config, setConfig] = useState<Record<string, string>>(() => {
    const init: Record<string, string> = {}
    for (const f of spec?.fields ?? []) {
      init[f.key] = account?.config?.[f.key] ?? ''
    }
    return init
  })
  const [secrets, setSecrets] = useState<Record<string, string>>({})
  const [err, setErr] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!company && companies.length) setCompany(companies[0].code)
  }, [company, companies])

  const save = async () => {
    setSaving(true)
    setErr(null)
    try {
      if (account) {
        await api(`/api/connections/${account.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            company,
            display_name: name.trim(),
            mode,
            config,
            secrets
          })
        })
      } else {
        await api('/api/connections', {
          method: 'POST',
          body: JSON.stringify({
            company,
            cloud: provider,
            display_name: name.trim() || `${company} · ${provider.toUpperCase()}`,
            mode,
            config,
            secrets
          })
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
    <Dialog open onClose={() => onClose()} fullWidth maxWidth="sm" slotProps={{ paper: { sx: { borderRadius: 2.5 } } }}>
      <DialogTitle sx={{ fontWeight: 700 }}>
        {account ? `Editar conta: ${account.display_name}` : 'Conectar nova conta cloud'}
      </DialogTitle>
      <DialogContent sx={{ display: 'grid', gap: 1.8, pt: '8px !important' }}>
        <Box sx={{ display: 'flex', gap: 1.5 }}>
          <TextField
            select
            size="small"
            label="Provedor de nuvem"
            value={provider}
            disabled={!!account}
            sx={{ flex: 1 }}
            onChange={(e) => {
              const nextP = e.target.value
              setProvider(nextP)
              setConfig({})
              setSecrets({})
            }}
          >
            {specs.map((s) => (
              <MenuItem key={s.cloud} value={s.cloud}>
                {PROVIDER_LABEL[s.cloud] ?? s.name} ✅
              </MenuItem>
            ))}
          </TextField>

          <TextField
            select
            size="small"
            label="Empresa padrão"
            value={company}
            sx={{ flex: 1 }}
            onChange={(e) => setCompany(e.target.value)}
            error={!companies.length}
            helperText={companies.length ? undefined : 'Cadastre uma empresa em Configurações → Empresas'}
          >
            {companies.map((c) => (
              <MenuItem key={c.code} value={c.code}>
                {c.name}
              </MenuItem>
            ))}
          </TextField>
        </Box>

        <Alert severity="info" sx={{ fontSize: 12 }}>
          Conexão estritamente <strong>somente leitura (read-only)</strong>. Credenciais são criptografadas (Fernet) e nunca retornam pela API.
        </Alert>

        <TextField
          size="small"
          label="Nome amigável da conta"
          placeholder="ex.: NeoFlip — Tenancy Principal OCI"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
        />

        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
          <Typography variant="body2" sx={{ fontSize: 13, color: '#475467' }}>Modo de operação:</Typography>
          <Button
            size="small"
            variant={mode === 'live' ? 'contained' : 'outlined'}
            onClick={() => setMode('live')}
            sx={{ textTransform: 'none', fontSize: 12 }}
          >
            Live (API real)
          </Button>
          <Button
            size="small"
            variant={mode === 'demo' ? 'contained' : 'outlined'}
            onClick={() => setMode('demo')}
            sx={{ textTransform: 'none', fontSize: 12 }}
          >
            Demonstração
          </Button>
        </Box>

        <Divider sx={{ my: 0.5 }} />

        <Typography variant="caption" sx={{ fontWeight: 700, color: '#475467', textTransform: 'uppercase', letterSpacing: 0.5 }}>
          Parâmetros do conector ({PROVIDER_LABEL[provider] ?? provider})
        </Typography>

        {(spec?.fields ?? []).map((f: any) => (
          <TextField
            key={f.key}
            size="small"
            label={f.secret ? (account ? `Novo valor: ${f.label}` : f.label) : f.label}
            placeholder={f.placeholder}
            type={f.secret ? 'password' : 'text'}
            autoComplete="off"
            multiline={f.secret || f.key.includes('json') || f.key === 'private_key'}
            minRows={f.secret || f.key.includes('json') || f.key === 'private_key' ? 3 : undefined}
            value={f.secret ? (secrets[f.key] ?? '') : (config[f.key] ?? '')}
            helperText={f.secret && account ? 'Deixe em branco para manter a credencial atual sem alterações.' : undefined}
            onChange={(e) => {
              const val = e.target.value
              if (f.secret) setSecrets({ ...secrets, [f.key]: val })
              else setConfig({ ...config, [f.key]: val })
            }}
          />
        ))}

        {err && <Alert severity="error">{err}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={() => onClose()}>Cancelar</Button>
        <Button variant="contained" onClick={save} disabled={!name.trim() || !company || saving}>
          {saving ? 'Salvando…' : 'Salvar conta'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
