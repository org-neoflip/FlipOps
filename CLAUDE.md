CONFIDENCIAL | Propriedade intelectual da NeoFlip. © 2026 NeoFlip. Todos os direitos reservados.

# FlipOps — guia para Claude Code

Plataforma executiva de FinOps multicloud (AWS, Azure, OCI, Google Cloud, Huawei Cloud). Os dados da demonstração são fictícios. Documentação em `docs/` (ARCHITECTURE, DATA_MODEL, UX_UI, ROADMAP, RUN, DEPLOYMENT).

## Stack
Backend: Python 3.12 · FastAPI · SQLAlchemy 2 · Pydantic v2 · PostgreSQL (`database/schema.sql` e `views.sql`). Frontend: React 19 · TypeScript · Vite · MUI · Recharts. Conectores de custo por provedor em `backend/app/connectors/`.

## Comandos
`./scripts/run_demo.sh` · `make db seed` · `make api` (:8000) · `make web` (:5173).

## Standards NeoFlip
Este repositório adota o plugin `neoflip-standards` (declarado em `.claude/settings.json`) e as decisões de engenharia D-ENG registradas em `docs/DECISIONS.md` do repositório `org-neoflip/neoflip-engineering-standards`.
- **Perfil de implantação:** produto de mercado; SaaS multi-tenant e instalação na conta do cliente com o mesmo código (ADR-0002, ADR-0005).
- **Para chegar ao padrão (ADR-0006 e ADR-0008):** adotar Alembic no lugar do `schema.sql`, `audit_log` em toda escrita e RLS por `org_id` no padrão do hub e do FlipGuard.
- **Frontend (ADR-0007):** MUI congelado; telas alteradas migram para o `@neoflip/ui` quando o pacote existir.
- **Conectores:** SDKs de nuvem só dentro de `connectors/`; credenciais com chave por cliente.

---
CONFIDENCIAL | Propriedade intelectual da NeoFlip. © 2026 NeoFlip. Todos os direitos reservados.
