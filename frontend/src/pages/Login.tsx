import { useState } from 'react'
import { Box, Button, TextField, Typography } from '@mui/material'
import InsightsIcon from '@mui/icons-material/InsightsOutlined'
import SavingsIcon from '@mui/icons-material/SavingsOutlined'
import CloudQueueIcon from '@mui/icons-material/CloudQueueOutlined'
import { api, clearAuth, setAuthed, setCsrf } from '../api'

const FEATURES = [
  { icon: <CloudQueueIcon />, t: 'Multi-cloud unificado', d: 'AWS, Azure, OCI, Google Cloud e Huawei' },
  { icon: <SavingsIcon />, t: 'Economia rastreável', d: 'Oportunidades, saving capturado e forecast' },
  { icon: <InsightsIcon />, t: 'Showback e chargeback', d: 'Custo por empresa, produto e aplicação' },
]

export default function Login({ onSuccess }: { onSuccess: () => void }) {
  const [user, setUser] = useState('')
  const [pass, setPass] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const s = await api<{ user: unknown; csrf_token: string }>('/api/auth/login', {
        method: 'POST', body: JSON.stringify({ email: user.trim(), password: pass }),
      })
      setCsrf(s.csrf_token); setAuthed(); onSuccess()
    } catch { clearAuth(); setError('E-mail ou senha inválidos') }
    finally { setBusy(false) }
  }

  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1.1fr 1fr' }, bgcolor: '#0A0F1C', color: '#E6EAF2' }}>
      <Box sx={{ display: { xs: 'none', md: 'flex' }, flexDirection: 'column', justifyContent: 'center', p: 8,
        background: 'radial-gradient(900px 500px at 20% 10%, rgba(99,102,241,.35), transparent 60%), radial-gradient(700px 400px at 90% 90%, rgba(16,185,129,.25), transparent 60%), #0B1226' }}>
        <img src="/img/flipops-lockup.svg" alt="FlipOps" style={{ height: 195, alignSelf: 'flex-start', marginBottom: 48 }} />
        <Typography sx={{ fontFamily: '"Sora"', fontWeight: 800, fontSize: 40, lineHeight: 1.15, mb: 2 }}>
          FinOps que transforma<br />custo em decisão.
        </Typography>
        <Typography sx={{ mb: 5, maxWidth: 460, color: '#9AA3B8' }}>Visão executiva, rateio e oportunidades de economia em um só lugar.</Typography>
        {FEATURES.map((f) => (
          <Box key={f.t} sx={{ display: 'flex', gap: 2, mb: 2.5, alignItems: 'center' }}>
            <Box sx={{ width: 44, height: 44, borderRadius: 2.5, display: 'grid', placeItems: 'center', color: '#A5B4FC', bgcolor: 'rgba(99,102,241,.16)', border: '1px solid rgba(129,140,248,.25)' }}>{f.icon}</Box>
            <Box><Typography sx={{ fontWeight: 700 }}>{f.t}</Typography><Typography variant="body2" sx={{ color: '#9AA3B8' }}>{f.d}</Typography></Box>
          </Box>
        ))}
      </Box>
      <Box sx={{ display: 'grid', placeItems: 'center', p: 3 }}>
        <Box component="form" onSubmit={submit} sx={{ width: '100%', maxWidth: 380, display: 'flex', flexDirection: 'column', gap: 2.25 }}>
          <Box>
            <Typography variant="h5" sx={{ color: '#fff' }}>Bem-vindo de volta</Typography>
            <Typography variant="body2" sx={{ color: '#9AA3B8' }}>Acesse o painel FlipOps</Typography>
          </Box>
          <TextField label="E-mail" type="email" required autoFocus value={user} onChange={(e) => setUser(e.target.value)} fullWidth variant="outlined" slotProps={fieldProps} />
          <TextField label="Senha" type="password" required value={pass} onChange={(e) => setPass(e.target.value)} fullWidth slotProps={fieldProps} />
          {error && <Typography color="error" variant="body2">{error}</Typography>}
          <Button type="submit" variant="contained" size="large" disabled={busy} sx={{ py: 1.4, background: 'linear-gradient(90deg,#4F46E5,#6366F1)' }}>{busy ? 'Entrando…' : 'Entrar'}</Button>
          <Box sx={{ mt: 2, pt: 3, borderTop: '1px solid rgba(129,140,248,.16)', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 1.25 }}>
            <img src="/img/neoflip-logo-web.png" alt="NeoFlip" style={{ width: 120, height: 120, borderRadius: 16 }} />
            <Typography variant="caption" align="center" sx={{ color: '#667085', lineHeight: 1.5 }}>
              FlipOps é um produto NeoFlip.<br />© {new Date().getFullYear()} NeoFlip. Todos os direitos reservados.
            </Typography>
          </Box>
        </Box>
      </Box>
    </Box>
  )
}

const fieldProps = {
  inputLabel: { sx: { color: '#9AA3B8' } },
  input: { sx: { color: '#fff', bgcolor: 'rgba(255,255,255,.04)', '& fieldset': { borderColor: 'rgba(129,140,248,.25)' } } },
}
