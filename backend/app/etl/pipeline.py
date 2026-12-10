"""ETL: coleta via conector, normaliza e grava no modelo unificado.
Modo demo apenas registra a execucao. Em modo live:
  custos      -> cost_monthly (agregado conta x servico x mes), rateado por empresa via company_map_rule
  recursos    -> resource (upsert por external_id), com estado/tags p/ governanca
  recomendacoes e achados de inventario -> opportunity
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime

from ..connectors.factory import get_connector
from ..db import engine, execute, q, q1
from ..security import decrypt
from ..services.common import add_months, org_id, reference_month, reset_org_code, set_org_code
from ..services.mapping import load_rules, resolve_company_id, tag_value
from sqlalchemy import text

log = logging.getLogger(__name__)

_IDLE_STATES = {"STOPPED", "TERMINATED", "SUSPENDED", "INACTIVE", "DELETED"}
# recomendacao do conector -> opp_type do catalogo FlipOps
_REC_TYPE_MAP = {"rightsizing": "rightsizing", "idle": "idle_resources", "idle_resources": "idle_resources",
                 "orphan": "orphan_resources", "orphan_resources": "orphan_resources",
                 "storage": "storage_tiering", "storage_tiering": "storage_tiering",
                 "savings_plan": "savings_plans", "savings_plans": "savings_plans",
                 "reserved": "reserved_instances", "reserved_instances": "reserved_instances",
                 "graviton": "graviton", "off_hours": "off_hours", "log_retention": "log_retention",
                 "modernization": "modernization"}
_OPP_META = {"idle_resources": ("Baixo", 10, "Médio"), "orphan_resources": ("Baixo", 7, "Baixo"),
             "rightsizing": ("Médio", 30, "Médio"), "storage_tiering": ("Baixo", 20, "Baixo"),
             "savings_plans": ("Baixo", 15, "Médio"), "reserved_instances": ("Baixo", 15, "Médio"),
             "graviton": ("Alto", 90, "Médio"), "off_hours": ("Baixo", 15, "Baixo"),
             "log_retention": ("Baixo", 10, "Médio"), "modernization": ("Alto", 180, "Alto")}


def _finish(conn_id: int, run_id: int, status: str, msg: str, costs=0, res=0, recs=0):
    with engine.begin() as c:
        c.execute(text("UPDATE etl_run SET finished_at=now(), status=:s, message=:m, rows_cost=:a, rows_resources=:b, rows_recs=:r WHERE id=:i"),
                  dict(s=status, m=msg, a=costs, b=res, r=recs, i=run_id))
        c.execute(text("UPDATE cloud_connection SET last_sync_at=now(), status=:s, last_message=:m WHERE id=:i"),
                  dict(s="connected" if status == "success" else "error", m=msg, i=conn_id))


def _progress(run_id: int, **kv) -> None:
    """Merge de progresso em etl_run.stats — lido pela UI durante o sync."""
    cur = q1("SELECT stats FROM etl_run WHERE id=:i", i=run_id).get("stats") or {}
    cur.update(kv)
    execute("UPDATE etl_run SET stats=CAST(:s AS jsonb) WHERE id=:i", s=json.dumps(cur), i=run_id)


def sync_connection_bg(conn_id: int, org: str) -> None:
    """Sync em background (BackgroundTasks): fixa a org do request para o contexto da task."""
    token = set_org_code(org)
    try:
        sync_connection(conn_id)
    finally:
        reset_org_code(token)


def sync_connection(conn_id: int) -> dict:
    row = q1("SELECT * FROM cloud_connection WHERE id=:i", i=conn_id)
    with engine.begin() as c:
        run_id = c.execute(text("INSERT INTO etl_run (connection_id, status) VALUES (:i,'running') RETURNING id"), dict(i=conn_id)).scalar()
    if row["mode"] == "demo":
        n = q1("""SELECT COUNT(*) AS n FROM cost_monthly cm JOIN resource r ON r.id=cm.resource_id
                  WHERE r.company_id=:c AND r.cloud_code=:cl""", c=row["company_id"], cl=row["cloud_code"])["n"]
        k = q1("SELECT COUNT(*) AS n FROM resource WHERE company_id=:c AND cloud_code=:cl", c=row["company_id"], cl=row["cloud_code"])["n"]
        _progress(run_id, phase="done")
        _finish(conn_id, run_id, "success", "Sincronização de demonstração (dados simulados já carregados)", n, k, 0)
        return {"status": "success", "mode": "demo", "rows_cost": n, "rows_resources": k}
    conn = None
    try:
        conn = get_connector(row["cloud_code"], row["config"], decrypt(row["secret_enc"]))
        end = date.today().replace(day=1)
        rules = load_rules(org_id(), row["cloud_code"])
        _progress(run_id, phase="costs")
        costs = conn.fetch_costs(add_months(end, -12), end)
        _progress(run_id, phase="resources", cost_rows=len(costs))

        def _res_progress(done: int, total: int, n: int) -> None:
            _progress(run_id, compartments_done=done, compartments_total=total, resources=n)

        resources = conn.fetch_resources(on_progress=_res_progress)
        _progress(run_id, phase="recs", resources=len(resources))
        recs = conn.fetch_recommendations()
        _progress(run_id, phase="saving", recs=len(recs))
        fx = float(row["config"].get("fx_usd_brl", 5.0))
        acc_cache: dict = {}
        loaded = load_costs(row, costs, fx, rules, acc_cache)
        nres = load_resources(row, resources, rules, acc_cache)
        nrecs = load_recommendations(row, recs, fx, rules)
        nengine = detect_opportunities(row, rules)
        extra = f"; {nengine} oportunidade(s) detectada(s)" if nengine else ""
        _progress(run_id, phase="done")
        _finish(conn_id, run_id, "success",
                f"Coleta concluída: {len(costs)} linhas de custo, {len(resources)} recursos, {len(recs)} recomendações{extra}",
                loaded, nres, nrecs + nengine)
        return {"status": "success", "mode": "live", "rows_cost": loaded, "rows_resources": nres,
                "rows_recs": nrecs + nengine}
    except Exception as e:  # erro de credencial, SDK ausente, API indisponivel...
        log.exception("sync_connection %s falhou", conn_id)
        # junta os erros parciais do conector (ex.: endpoints que falharam sem abortar o sync)
        partial = getattr(conn, "errors", None) or []
        detail = str(e)[:300]
        if partial:
            detail = f"{detail} | avisos do conector: {'; '.join(str(x)[:120] for x in partial[:8])}"[:900]
        _progress(run_id, phase="error")
        _finish(conn_id, run_id, "error", detail)
        return {"status": "error", "message": detail}


def _ensure_account(c, cache: dict, company_id: int, cloud: str, external_id: str, name: str) -> int:
    """Resolve cloud_account dentro de uma transacao, com cache por sync (evita SELECT/INSERT por linha)."""
    key = (company_id, cloud, external_id)
    if key in cache:
        return cache[key]
    acc = c.execute(text("SELECT id FROM cloud_account WHERE company_id=:c AND cloud_code=:cl AND external_id=:e"),
                    dict(c=company_id, cl=cloud, e=external_id)).scalar()
    if acc is None:
        acc = c.execute(text("""INSERT INTO cloud_account (company_id, cloud_code, external_id, name, env_scope)
                                VALUES (:c,:cl,:e,:n,'live') RETURNING id"""),
                        dict(c=company_id, cl=cloud, e=external_id, n=name or external_id)).scalar()
    cache[key] = acc
    return acc


def load_costs(conn: dict, costs: list[dict], fx: float, rules: list[dict], acc_cache: dict) -> int:
    """Grava custos agregados (conta x servico x mes) rateados por empresa via regras.
    Uma unica transacao para todo o lote."""
    n = 0
    with engine.begin() as c:
        for r in costs:
            amt = r["cost"] * (fx if str(r.get("currency", "")).upper() in ("USD", "US$") else 1.0)
            company = resolve_company_id(rules, r["account"], r.get("account_name"), r.get("tags"), conn["company_id"])
            acc = _ensure_account(c, acc_cache, company, conn["cloud_code"], r["account"],
                                  r.get("account_name") or r["account"])
            name = f"{r['service']} (agregado)"
            rid = c.execute(text("SELECT id FROM resource WHERE account_id=:a AND resource_name=:n AND resource_type='aggregate'"),
                            dict(a=acc, n=name)).scalar()
            if rid is None:
                rid = c.execute(text("""INSERT INTO resource (account_id, company_id, cloud_code, service, resource_type,
                                               resource_name, tags)
                                        VALUES (:a,:c,:cl,:s,'aggregate',:n,CAST(:t AS jsonb)) RETURNING id"""),
                                dict(a=acc, c=company, cl=conn["cloud_code"], s=r["service"], n=name,
                                     t=json.dumps(r.get("tags") or {}))).scalar()
            c.execute(text("""INSERT INTO cost_monthly (resource_id, month, cost_brl) VALUES (:r,:m,:v)
                              ON CONFLICT (resource_id, month) DO UPDATE SET cost_brl=EXCLUDED.cost_brl"""),
                      dict(r=rid, m=r["month"], v=round(amt, 2)))
            n += 1
    return n


def _resource_fields(r: dict) -> dict:
    tags = r.get("tags") or {}
    state = (r.get("state") or "").upper() or None
    created = r.get("created")
    if isinstance(created, str) and created:
        try:
            created = datetime.fromisoformat(created.replace("Z", "+00:00")).date()
        except ValueError:
            created = None
    return {"environment": tag_value(tags, "environment", "ambiente", "env", "Environment"),
            "owner": tag_value(tags, "owner", "responsavel", "Owner"),
            "state": state, "is_idle": state in _IDLE_STATES,
            # orfao so quando o conector conseguir provar (ex.: volume sem anexo); nunca inferir por status
            "is_orphan": bool(r.get("is_orphan")),
            "created_at": created}


def load_resources(conn: dict, resources: list[dict], rules: list[dict], acc_cache: dict) -> int:
    """Upsert idempotente do inventario real (por account_id + external_id). Uma unica transacao."""
    n = 0
    seen_ids: list[int] = []
    month = reference_month() or date.today().replace(day=1)
    with engine.begin() as c:
        for r in resources:
            tags = r.get("tags") or {}
            company = resolve_company_id(rules, r["account"], r.get("account_name"), tags, conn["company_id"])
            acc = _ensure_account(c, acc_cache, company, conn["cloud_code"], r["account"],
                                  r.get("account_name") or r["account"])
            ext = r.get("external_id") or f"{r['type']}:{r.get('name')}"
            f = _resource_fields(r)
            rid = c.execute(text("SELECT id FROM resource WHERE account_id=:a AND external_id=:e"),
                            dict(a=acc, e=ext)).scalar()
            if rid is None:
                rid = c.execute(text("""INSERT INTO resource (account_id, company_id, cloud_code, service, resource_type,
                                               resource_name, region, environment, owner, tags, state, is_idle, is_orphan,
                                               external_id, created_at)
                                        VALUES (:a,:co,:cl,:s,:t,:n,:rg,:ev,:ow,CAST(:tg AS jsonb),:st,:idl,:orf,:ex,:cr)
                                        RETURNING id"""),
                                dict(a=acc, co=company, cl=conn["cloud_code"], s=r["service"], t=r["type"],
                                     n=r.get("name") or ext, rg=r.get("region"), ev=f["environment"], ow=f["owner"],
                                     tg=json.dumps(tags), st=f["state"], idl=f["is_idle"], orf=f["is_orphan"],
                                     ex=ext, cr=f["created_at"])).scalar()
            else:
                c.execute(text("""UPDATE resource SET company_id=:co, service=:s, resource_type=:t, resource_name=:n,
                                 region=:rg, environment=:ev, owner=:ow, tags=CAST(:tg AS jsonb), state=:st,
                                 is_idle=:idl, is_orphan=:orf, retired_at=NULL
                                 WHERE id=:i"""),
                          dict(co=company, s=r["service"], t=r["type"], n=r.get("name") or ext, rg=r.get("region"),
                               ev=f["environment"], ow=f["owner"], tg=json.dumps(tags), st=f["state"],
                               idl=f["is_idle"], orf=f["is_orphan"], i=rid))
            if r.get("monthly_cost"):
                c.execute(text("""INSERT INTO cost_monthly (resource_id, month, cost_brl) VALUES (:r,:m,:v)
                                  ON CONFLICT (resource_id, month) DO UPDATE SET cost_brl=EXCLUDED.cost_brl"""),
                          dict(r=rid, m=month, v=round(float(r["monthly_cost"]), 2)))
            seen_ids.append(rid)
            n += 1
        # recursos que sumiram da nuvem -> retired_at (somente os sincronizados por ETL, nao os agregados de custo)
        if seen_ids:
            c.execute(text("""UPDATE resource SET retired_at=now()
                              WHERE account_id IN (SELECT id FROM cloud_account WHERE company_id=:co AND cloud_code=:cl)
                                AND external_id IS NOT NULL AND retired_at IS NULL AND id <> ALL(:ids)"""),
                      dict(co=conn["company_id"], cl=conn["cloud_code"], ids=seen_ids))
    return n


def load_recommendations(conn: dict, recs: list[dict], fx: float, rules: list[dict]) -> int:
    """Recomendacoes dos conectores (ou providers nativos) viram opportunities.
    Lookup de resource_id em lote (um SELECT para todas as recomendacoes)."""
    parsed = []
    for rec in recs:
        opp = _REC_TYPE_MAP.get(str(rec.get("type") or "").lower())
        if not opp:
            continue
        savings = float(rec.get("savings_monthly") or 0)
        if str(rec.get("currency", "")).upper() in ("USD", "US$"):
            savings *= fx
        if savings <= 0:
            continue
        company = resolve_company_id(rules, rec.get("account") or "", None, {}, conn["company_id"])
        parsed.append((rec, opp, savings, company))

    # mapa (company_id, external_id da conta, resource_name) -> resource.id, numa unica query
    exts = sorted({r.get("account") or "" for r, *_ in parsed})
    names = sorted({r.get("resource") or "" for r, *_ in parsed})
    rmap: dict[tuple, int] = {}
    if exts and names:
        for row in q("""SELECT r.id, ca.company_id AS co, ca.external_id AS acc, r.resource_name AS rn
                         FROM resource r JOIN cloud_account ca ON ca.id = r.account_id
                         WHERE ca.cloud_code = :cl AND ca.external_id = ANY(:exts)
                           AND r.resource_name = ANY(:names)""",
                      cl=conn["cloud_code"], exts=exts, names=names):
            rmap[(row["co"], row["acc"], row["rn"])] = row["id"]

    n = 0
    for rec, opp, savings, company in parsed:
        effort, term, risk = _OPP_META.get(opp, ("Médio", 30, "Médio"))
        title = rec.get("title") or f"{opp} em {rec.get('service') or 'cloud'}"
        key = (company, rec.get("account") or "", rec.get("resource") or "")
        _upsert_opportunity(company, conn["cloud_code"], rec.get("account"), rmap.get(key),
                            opp, title, rec.get("description"), savings, effort, term, risk)
        n += 1
    return n


def detect_opportunities(conn: dict, rules: list[dict]) -> int:
    """Motor de deteccao: recursos sincronizados marcados idle/orphan com custo > 0."""
    rows = q("""SELECT r.id, r.company_id, r.cloud_code, r.account_id, r.resource_name, r.service, r.resource_type, r.state,
                       (SELECT cm.cost_brl FROM cost_monthly cm WHERE cm.resource_id=r.id
                        ORDER BY cm.month DESC LIMIT 1) AS cost
                FROM resource r JOIN cloud_account a ON a.id=r.account_id
                WHERE a.company_id=:co AND r.cloud_code=:cl AND r.external_id IS NOT NULL
                  AND (r.is_idle OR r.is_orphan) AND r.retired_at IS NULL""",
            co=conn["company_id"], cl=conn["cloud_code"])
    n = 0
    for r in rows:
        cost = float(r["cost"] or 0)
        if cost <= 0:
            continue
        opp = "idle_resources" if r["is_idle"] else "orphan_resources"
        kind = "ocioso" if opp == "idle_resources" else "órfão"
        title = f"Recurso {kind}: {r['resource_name']} ({r['service']})"
        effort, term, risk = _OPP_META[opp]
        _upsert_opportunity(r["company_id"], r["cloud_code"], None, r["id"], opp, title,
                            f"Detectado automaticamente pelo ETL do FlipOps ({r['resource_type']}, estado {r['state'] or 'n/a'}).",
                            cost, effort, term, risk)
        n += 1
    return n


def _upsert_opportunity(company_id: int, cloud: str, account_key, resource_id, opp: str,
                        title: str, desc: str | None, savings: float, effort: str, term: int, risk: str):
    """Idempotente por (resource_id|account+title, opp_type): atualiza se ja existe aberta."""
    score = {"Baixo": 1, "Médio": 2, "Alto": 3}[risk] * max(1.0, savings)
    existing = q1("""SELECT id FROM opportunity
                     WHERE company_id=:co AND cloud_code=:cl AND opp_type=:t
                       AND status <> 'Capturada'
                       AND COALESCE(resource_id, -1) = COALESCE(:rid, -1)
                       AND (resource_id IS NOT NULL OR title=:ti)
                     ORDER BY id LIMIT 1""",
                  co=company_id, cl=cloud, t=opp, rid=resource_id, ti=title)
    if existing:
        execute_update = text("""UPDATE opportunity SET title=:ti, description=:d, savings_monthly_brl=:s,
                                 current_cost_brl=:s, savings_pct=100, effort=:ef, term_days=:tm, risk=:rk,
                                 priority_score=:sc, account_id=COALESCE(account_id, :acc) WHERE id=:i""")
        with engine.begin() as c:
            acc = c.execute(text("SELECT id FROM cloud_account WHERE company_id=:co AND cloud_code=:cl AND external_id=:e"),
                            dict(co=company_id, cl=cloud, e=account_key or "")).scalar() if account_key else None
            c.execute(execute_update, dict(ti=title, d=desc, s=round(savings, 2), ef=effort, tm=term, rk=risk,
                                            sc=round(score, 2), acc=acc, i=existing["id"]))
        return
    with engine.begin() as c:
        acc = c.execute(text("SELECT id FROM cloud_account WHERE company_id=:co AND cloud_code=:cl AND external_id=:e"),
                        dict(co=company_id, cl=cloud, e=account_key or "")).scalar() if account_key else None
        c.execute(text("""INSERT INTO opportunity (company_id, cloud_code, account_id, resource_id, opp_type, title,
                         description, current_cost_brl, savings_monthly_brl, savings_pct, effort, term_days,
                         risk, priority_score, status)
                        VALUES (:co,:cl,:acc,:rid,:t,:ti,:d,:s,:s,100,:ef,:tm,:rk,:sc,'Identificada')"""),
                  dict(co=company_id, cl=cloud, acc=acc, rid=resource_id, t=opp, ti=title, d=desc,
                       s=round(savings, 2), ef=effort, tm=term, rk=risk, sc=round(score, 2)))
