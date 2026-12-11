import { createTheme } from '@mui/material/styles'

export const C = { ink: '#101828', slate: '#475467', mute: '#98A2B3', line: '#E4E7EC', bg: '#F3F5FA', panel: '#FFFFFF',
  indigo: '#4F46E5', teal: '#0E9F8E', amber: '#F59E0B', rose: '#E11D48', navy: '#0B1220' }

export const theme = createTheme({
  palette: { primary: { main: C.indigo }, secondary: { main: C.teal }, background: { default: C.bg, paper: C.panel },
    text: { primary: C.ink, secondary: C.slate }, divider: C.line },
  shape: { borderRadius: 14 },
  typography: { fontFamily: '"Inter","Segoe UI",system-ui,sans-serif', h4: { fontFamily: '"Sora","Inter",sans-serif', fontWeight: 700, letterSpacing: '-0.02em' },
    h5: { fontFamily: '"Sora","Inter",sans-serif', fontWeight: 700, letterSpacing: '-0.01em' }, h6: { fontWeight: 650 }, button: { textTransform: 'none', fontWeight: 600 } },
  components: {
    MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } },
    MuiCard: { styleOverrides: { root: { border: `1px solid ${C.line}`, boxShadow: '0 1px 2px rgba(16,24,40,.04), 0 4px 16px rgba(16,24,40,.04)', transition: 'box-shadow .2s, transform .2s', '&:hover': { boxShadow: '0 6px 24px rgba(79,70,229,.10)' } } } },
    MuiTableCell: { styleOverrides: { root: { borderColor: C.line, padding: '9px 12px' },
      head: { fontSize: 11, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: C.slate, background: '#FAFAFB' } } },
    MuiButton: { styleOverrides: { root: { borderRadius: 10 } } },
    MuiChip: { styleOverrides: { root: { fontWeight: 600 } } },
    MuiTab: { styleOverrides: { root: { minHeight: 40 } } },
  },
})
