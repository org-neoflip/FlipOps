import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Box, Tab, Tabs } from '@mui/material'
import CloudQueueIcon from '@mui/icons-material/CloudQueueOutlined'
import AccountTreeIcon from '@mui/icons-material/AccountTreeOutlined'
import CorporateFareIcon from '@mui/icons-material/CorporateFareOutlined'
import { PageHeader } from '../components/ui'
import Contas from './connections/Contas'
import Rateio from './connections/Rateio'
import Organizacoes from './connections/Organizacoes'

export default function Connections() {
  const [params, setParams] = useSearchParams()
  const valid = ['contas', 'mapeamento', 'orgs'] as const
  type Tab = (typeof valid)[number]
  const p = params.get('tab')
  const initialTab: Tab = (valid as readonly string[]).includes(p ?? '') ? (p as Tab) : 'contas'
  const [tab, setTab] = useState<Tab>(initialTab)

  const handleTabChange = (_: any, newTab: Tab) => {
    setTab(newTab)
    setParams({ tab: newTab })
  }

  return (
    <>
      <PageHeader
        title="FlipOps — Configurações"
        subtitle="Organizações (tenants), conexões multicloud (credenciais read-only) e mapeamento de empresas para rateio de custos"
        help={"Central de configuração do módulo FlipOps.\n\n• Organizações: gestão dos tenants (bases isoladas de dados) — criar, renomear, abrir ou excluir uma organização.\n• Contas Cloud: cadastro e validação das credenciais de acesso às clouds (OCI, GCP, AWS, Azure), agendamento e histórico de sincronizações.\n• Empresas & Rateio: definição das entidades de negócio do grupo e regras de atribuição (via tags ou compartments) para alocação automática de custos e inventário."}
      />

      <Box sx={{ borderBottom: 1, borderColor: 'divider', mb: 3 }}>
        <Tabs value={tab} onChange={handleTabChange} aria-label="Abas de configuração do FlipOps">
          <Tab
            value="contas"
            label="Contas Cloud"
            icon={<CloudQueueIcon sx={{ fontSize: 20 }} />}
            iconPosition="start"
            sx={{ fontWeight: 600, textTransform: 'none', fontSize: 14 }}
          />
          <Tab
            value="orgs"
            label="Organizações"
            icon={<CorporateFareIcon sx={{ fontSize: 20 }} />}
            iconPosition="start"
            sx={{ fontWeight: 600, textTransform: 'none', fontSize: 14 }}
          />
          <Tab
            value="mapeamento"
            label="Empresas & Rateio"
            icon={<AccountTreeIcon sx={{ fontSize: 20 }} />}
            iconPosition="start"
            sx={{ fontWeight: 600, textTransform: 'none', fontSize: 14 }}
          />
        </Tabs>
      </Box>

      {tab === 'contas' && <Contas embedded />}
      {tab === 'mapeamento' && <Rateio embedded />}
      {tab === 'orgs' && <Organizacoes />}
    </>
  )
}
