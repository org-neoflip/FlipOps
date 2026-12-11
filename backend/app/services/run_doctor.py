"""Sugestao de correcao para falhas de etl_run: executa um agente/skill do neoflip-framework
(como persona de analise) sobre o erro da execucao, via OpenAI. Somente leitura — nunca altera dados."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import httpx
from fastapi import HTTPException

from ..config import settings, ROOT
from ..db import q1
from .common import org_id


def framework_root() -> Path:
    """Checkout local do neoflip-framework. Override por NEOFLIP_FRAMEWORK_DIR; default: irmao do repo FlipOps."""
    if settings.neoflip_framework_dir:
        return Path(settings.neoflip_framework_dir)
    return ROOT.parent / "neoflip-framework"


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf8", errors="replace")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    fm = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip().strip('"')
    return fm


@lru_cache(maxsize=1)
def list_assets() -> list[dict]:
    """Skills (plugins/neoflip/skills/nf-*/SKILL.md) e agentes (plugins/neoflip/agents/nf-*.md) do framework."""
    root = framework_root()
    out: list[dict] = []
    skills = root / "plugins" / "neoflip" / "skills"
    if skills.is_dir():
        for d in sorted(skills.iterdir()):
            f = d / "SKILL.md"
            if f.is_file():
                fm = _frontmatter(f)
                out.append({"id": d.name, "kind": "skill", "name": fm.get("name", d.name),
                            "description": fm.get("description", "")[:200]})
    agents = root / "plugins" / "neoflip" / "agents"
    if agents.is_dir():
        for f in sorted(agents.glob("nf-*.md")):
            fm = _frontmatter(f)
            text = f.read_text(encoding="utf8", errors="replace")
            title = fm.get("name") or (re.search(r"^#\s+(.+)$", text, re.M) or [None, f.stem])[1]
            desc = fm.get("description", "")
            if not desc:
                m = re.search(r"^##\s*(?:Descrição|Description|Sobre)\s*\n+(.+)", text, re.M | re.I)
                desc = m.group(1).strip() if m else ""
            out.append({"id": f.stem, "kind": "agent", "name": title, "description": desc[:200]})
    return out


def _asset_file(asset_id: str) -> Path:
    for kind, base in (("skill", framework_root() / "plugins" / "neoflip" / "skills"),
                       ("agent", framework_root() / "plugins" / "neoflip" / "agents")):
        f = base / asset_id / "SKILL.md" if kind == "skill" else base / f"{asset_id}.md"
        if f.is_file():
            return f
    raise HTTPException(404, "Agente/skill não encontrado no neoflip-framework")


def _run_context(run_id: int) -> dict:
    run = q1("""SELECT e.id, e.status, e.started_at, e.finished_at, e.message, e.stats,
                       cc.display_name, cc.cloud_code, cc.mode, cc.config, co.name AS company_name
                FROM etl_run e
                JOIN cloud_connection cc ON cc.id = e.connection_id
                JOIN dim_company co ON co.id = cc.company_id
                WHERE e.id = :i AND co.org_id = :o""", i=run_id, o=org_id())
    if not run:
        raise HTTPException(404, "Execução não encontrada")
    cfg = {k: v for k, v in (run.get("config") or {}).items() if k not in ("secret_access_key", "secret_key", "api_key", "password", "token")}
    return {"run": run, "config": cfg}


SYSTEM_BASE = """Você é um agente do framework NeoFlip executando uma skill/analise sobre uma falha de sincronização
do FlipOps (plataforma FinOps multi-cloud). O pipeline fica em backend/app/etl/pipeline.py e os conectores em
backend/app/connectors/<cloud>.py. Responda em português do Brasil, objetivo e acionável, em markdown com:
1. **Causa provável** — hipótese mais provável citando arquivo/função quando possível.
2. **Correção sugerida** — passo a passo (config da conexão, credenciais/permissões ou código).
3. **Precisa alterar código?** — sim/não e onde.
Use somente os dados fornecidos; se faltar informação, diga o que falta."""


def suggest_fix(run_id: int, asset_id: str) -> dict:
    if not settings.openai_api_key:
        raise HTTPException(503, "OPENAI_API_KEY não configurada; análise com IA indisponível")
    ctx = _run_context(run_id)
    run, cfg = ctx["run"], ctx["config"]
    asset_file = _asset_file(asset_id)
    persona = asset_file.read_text(encoding="utf8", errors="replace")[:8000]
    user = (
        f"Conta: {run['display_name']} ({run['company_name']}) · cloud {run['cloud_code']} · modo {run['mode']}\n"
        f"Status: {run['status']} · início {run['started_at']} · fim {run['finished_at']}\n"
        f"Configuração (sem segredos): {cfg}\n"
        f"Stats: {run.get('stats')}\n"
        f"Mensagem/erro da execução:\n{run.get('message') or '(vazia)'}"
    )
    try:
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=60,
                       headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                       json={"model": settings.openai_model, "temperature": 0.2,
                             "messages": [
                                 {"role": "system", "content": SYSTEM_BASE + "\n\n---\n\nINSTRUÇÕES DO ATIVO (skill/agente) SEGUINDO O PAPEL:\n" + persona},
                                 {"role": "user", "content": user}]})
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"].strip()
    except httpx.HTTPError:
        raise HTTPException(502, "Falha ao consultar o modelo de IA; tente novamente")
    meta = next((a for a in list_assets() if a["id"] == asset_id), {"id": asset_id, "kind": "?", "name": asset_id})
    return {"suggestion": text, "asset": meta}
