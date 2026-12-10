"""Gerador deterministico da base de demonstracao (dados 100% ficticios)."""
from __future__ import annotations

import json
import math
import random
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from ..config import ROOT
from ..db import engine
from .catalog import (CLOUDS, COMMITMENT_KINDS, COMPANIES, COST_CENTERS, OPP_TYPES, PRODUCTS,
                      REGION_W, REGIONS, SERVICE_CAT, SERVICES, SHARED_POOLS, SHARED_SHARE_OF_TOTAL,
                      TOTAL_REF_MONTH)

DB_DIR = ROOT / "database"
TAG_KEYS = ["owner", "product", "application", "cost-center", "environment"]
ENV_VARIANTS = {"prod": ["Production", "producao", "PRD", "Prod"], "hml": ["homolog", "Staging", "HML"],
                "dev": ["development", "Dev", "desenvolvimento"]}
UNIT_PRICE = {"compute": 0.55, "db": 1.6, "k8s": 2.9, "block": 0.55, "object": 0.12, "logs": 0.9, "other": 1.0}
UNIT_NAME = {"compute": "horas", "db": "horas", "k8s": "horas-nó", "block": "GB-mês", "object": "GB-mês",
             "logs": "GB ingeridos", "other": "unidades"}
STATUS_W = [("Identificada", 52), ("Em análise", 15), ("Aprovada", 9), ("Em execução", 8), ("Capturada", 16)]
EFFORT_I = {"Baixo": 1, "Médio": 2, "Alto": 3}
OPP_AUTH = {"aws": "IAM Role (AssumeRole)", "azure": "Service Principal", "oci": "API Key",
            "gcp": "Service Account", "huawei": "AK/SK"}


def add_months(d: date, n: int) -> date:
    y = d.year + (d.month - 1 + n) // 12
    return date(y, (d.month - 1 + n) % 12 + 1, 1)


def default_ref() -> date:
    t = date.today()
    return add_months(date(t.year, t.month, 1), -1)   # ultimo mes fechado


def reset_schema() -> None:
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        cur.execute((DB_DIR / "schema.sql").read_text(encoding="utf-8"))
        cur.execute((DB_DIR / "views.sql").read_text(encoding="utf-8"))
        raw.commit()
    finally:
        raw.close()


def _weighted(rnd: random.Random, pairs):
    tot = sum(w for _, w in pairs)
    x = rnd.random() * tot
    for v, w in pairs:
        x -= w
        if x <= 0:
            return v
    return pairs[-1][0]


@dataclass
class _Ctx:
    """Estado compartilhado entre as etapas do seed (ordem de consumo do rnd e' determinante)."""
    ref: date
    rnd: random.Random
    months: list[date]
    budget_months: list[date]
    org_code: str
    org_name: str
    is_demo: bool
    id_offset: int
    org_id: int = 0
    comp: dict = field(default_factory=dict)
    accounts: dict = field(default_factory=dict)          # (company_code, cloud) -> [(acc_id, scope)]
    apps: dict = field(default_factory=dict)              # company -> [dict(app/product/cc/owner)]
    prod_rows: list = field(default_factory=list)
    app_rows: list = field(default_factory=list)
    cc_rows: list = field(default_factory=list)
    res: list = field(default_factory=list)
    opps: list = field(default_factory=list)
    monthly_actual: dict = field(default_factory=dict)    # company -> [12 custos mensais c/ rateio]


class _Writer:
    """Conexao + COPY em lote usados por todas as etapas de insert."""

    def __init__(self):
        self.raw = engine.raw_connection()
        self.cur = self.raw.cursor()

    def copy(self, table: str, cols: list[str], rows: list[tuple]):
        if not rows:
            return
        with self.cur.copy(f"COPY {table} ({','.join(cols)}) FROM STDIN") as cp:
            for r in rows:
                cp.write_row(r)

    def close(self):
        self.raw.commit()
        self.raw.close()


def _growth(c: dict, k: int) -> float:
    return (1 + c["growth"]) ** (k - 11) * (1 + 0.015 * math.sin(2 * math.pi * k / 12))


def _cost_at(r: dict, c: dict, k: int) -> float:
    if k < r["start_k"] or k > r["end_k"]:
        return 0.0
    ramp = 0.55 if k == r["start_k"] and r["start_k"] > 0 else 1.0
    return r["base"] * _growth(c, k) * r["noise"][k] * ramp


# ---------------------------------------------------------------- org / dimensoes
def _seed_accounts(ctx: _Ctx, w: _Writer) -> None:
    rnd = ctx.rnd
    accounts, acc_rows, acc_id = {}, [], ctx.id_offset
    for c in ctx.comp.values():
        for cloud in c["mix"]:
            lst = []
            for scope in ["prod", "hml", "dev"] + (["shared"] if rnd.random() < 0.3 else []):
                acc_id += 1
                if cloud == "aws":
                    ext = "".join(rnd.choice("0123456789") for _ in range(12))
                elif cloud == "azure":
                    ext = str(uuid.UUID(int=rnd.getrandbits(128)))
                elif cloud == "oci":
                    ext = "ocid1.compartment.oc1..aaaa" + "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz234567") for _ in range(20))
                elif cloud == "gcp":
                    ext = f"{c['code']}-{scope}-{rnd.randint(100000, 999999)}"
                else:
                    ext = "".join(rnd.choice("0123456789abcdef") for _ in range(32))
                acc_rows.append((acc_id, c["id"], cloud, ext, f"{c['code']}-{cloud}-{scope}", scope, "active"))
                lst.append((acc_id, scope))
            accounts[(c["code"], cloud)] = lst
    ctx.accounts = accounts
    w.copy("cloud_account", ["id", "company_id", "cloud_code", "external_id", "name", "env_scope", "status"], acc_rows)


def _seed_dimensions(ctx: _Ctx, w: _Writer) -> None:
    rnd = ctx.rnd
    prod_rows, app_rows, cc_rows = [], [], []
    apps = {}          # company -> list of dict(app_id, product_id, weight, cc_id, owner, code)
    pid = aid = ccid = ctx.id_offset
    for c in ctx.comp.values():
        ccs = []
        for code, nm in COST_CENTERS[: 4 + rnd.randint(0, 2)]:
            ccid += 1
            cc_rows.append((ccid, c["id"], f"{c['code'].upper()}-{code}", nm))
            ccs.append(ccid)
        apps[c["code"]] = []
        for k, (pcode, pname, powner, cb, alist) in enumerate(PRODUCTS[c["code"]]):
            pid += 1
            prod_rows.append((pid, c["id"], pcode, pname, powner, cb))
            for acode, aname, crit, wgt in alist:
                aid += 1
                app_rows.append((aid, c["id"], pid, acode, aname, crit))
                apps[c["code"]].append(dict(app_id=aid, product_id=pid, weight=wgt, cc_id=ccs[k % len(ccs)],
                                            owner=powner, code=acode, ccs=ccs))
    ctx.prod_rows, ctx.app_rows, ctx.cc_rows, ctx.apps = prod_rows, app_rows, cc_rows, apps
    w.copy("dim_product", ["id", "company_id", "code", "name", "owner", "chargeback_enabled"], prod_rows)
    w.copy("dim_application", ["id", "company_id", "product_id", "code", "name", "criticality"], app_rows)
    w.copy("dim_cost_center", ["id", "company_id", "code", "name"], cc_rows)


# ---------------------------------------------------------------- geracao (pass 1)
def _generate_resources(ctx: _Ctx) -> None:
    """Gera o inventario: atributos, tags, custo base por recurso."""
    rnd = ctx.rnd
    direct_total = TOTAL_REF_MONTH * (1 - SHARED_SHARE_OF_TOTAL)
    res = []
    rid = ctx.id_offset
    for c in ctx.comp.values():
        for cloud, cshare in c["mix"].items():
            ctarget = direct_total * c["share"] * cshare
            svcs = list(SERVICES[cloud])
            if cloud == "oci" and c["code"] != "simpar":
                svcs = [(n, w * (0.55 if n == "Exadata Database Service" else 1), t, ty) for n, w, t, ty in svcs]
            wsum = sum(s[1] for s in svcs)
            for svc, w, typical, rtype in svcs:
                target = ctarget * w / wsum
                n = max(1, min(700, round(target / typical)))
                if svc == "Exadata Database Service":
                    n = max(1, min(n, 6))
                sigma = 0.35 if svc == "Exadata Database Service" else 1.0
                raw_w = [rnd.lognormvariate(0, sigma) for _ in range(n)]
                sw = sum(raw_w)
                cat = SERVICE_CAT.get(svc, "other")
                for j in range(n):
                    rid += 1
                    env = _weighted(rnd, [("prod", 0.58), ("hml", 0.19), ("dev", 0.23)])
                    emult = {"prod": 1.0, "hml": 0.55, "dev": 0.4}[env]
                    scope_accs = [a for a, s in ctx.accounts[(c["code"], cloud)] if s == env] or [ctx.accounts[(c["code"], cloud)][0][0]]
                    app = rnd.choices(ctx.apps[c["code"]], weights=[a["weight"] for a in ctx.apps[c["code"]]])[0]
                    cc_id = app["cc_id"] if rnd.random() > 0.15 else rnd.choice(app["ccs"])
                    complete = rnd.random() < c["cov"]
                    missing = set()
                    if not complete:
                        k = _weighted(rnd, [(1, 45), (2, 30), (3, 15), (4, 10)])
                        keys = list(TAG_KEYS)
                        wts = [25, 20, 25, 20, 10]
                        while len(missing) < k:
                            missing.add(rnd.choices(keys, weights=wts)[0])
                        if "product" in missing and rnd.random() < 0.7:
                            missing.add("application")
                    env_tag = env
                    if "environment" not in missing and rnd.random() < 0.08:
                        env_tag = rnd.choice(ENV_VARIANTS[env])
                    owner = None if "owner" in missing else app["owner"]
                    product_id = None if "product" in missing else app["product_id"]
                    application_id = None if "application" in missing else app["app_id"]
                    cost_center_id = None if "cost-center" in missing else cc_id
                    environment = None if "environment" in missing else env_tag
                    tags = {}
                    if owner:
                        tags["owner"] = owner
                    if product_id:
                        tags["product"] = next(p[2] for p in ctx.prod_rows if p[0] == product_id)
                    if application_id:
                        tags["application"] = app["code"]
                    if cost_center_id:
                        tags["cost-center"] = next(x[2] for x in ctx.cc_rows if x[0] == cost_center_id)
                    if environment:
                        tags["environment"] = environment
                    naming_ok = rnd.random() < (0.93 if complete else 0.66)
                    slug = svc.lower().replace(" ", "-").replace("/", "-")
                    name = (f"{c['code']}-{app['code']}-{env}-{slug}-{j + 1:03d}" if naming_ok
                            else rnd.choice(["srv-teste", "vm-novo", "tmp-recurso", "Servidor_", "test-"]) + str(rnd.randint(1, 999)))
                    cpu = None
                    state = "running"
                    is_idle = is_orphan = False
                    if cat in ("compute", "db", "k8s"):
                        u = rnd.random()
                        cpu = (rnd.uniform(0.5, 4) if u < 0.10 else rnd.uniform(5, 25) if u < 0.36 else
                               rnd.uniform(25, 65) if u < 0.86 else rnd.uniform(65, 90))
                        is_idle = cpu < 4 and svc != "Exadata Database Service"
                    elif cat == "block" and rnd.random() < 0.11:
                        state, is_orphan = "unattached", True
                    arch = ("arm" if rnd.random() < 0.12 else "x86") if cat in ("compute", "db") else None
                    created = date.today() - timedelta(days=rnd.randint(40, 1100))
                    u = rnd.random()
                    start_k, end_k = 0, 11
                    if u < 0.12:
                        start_k = rnd.randint(1, 10)
                        created = ctx.months[start_k]
                    elif u < 0.17:
                        end_k = rnd.randint(2, 9)
                    region = rnd.choices(REGIONS[cloud], weights=REGION_W[: len(REGIONS[cloud])])[0]
                    base = target * raw_w[j] / sw * emult
                    res.append(dict(
                        id=rid, account_id=rnd.choice(scope_accs), company=c["code"],
                        company_id=c["id"], cloud=cloud, service=svc, rtype=rtype, name=name, region=region,
                        env=env, environment=environment, owner=owner, product_id=product_id,
                        application_id=application_id, cost_center_id=cost_center_id, tags=tags, state=state,
                        cpu=cpu, arch=arch, is_idle=is_idle, is_orphan=is_orphan, is_optimized=False,
                        naming_ok=naming_ok, created=created, retired=(ctx.months[end_k] + timedelta(days=27)) if end_k < 11 else None,
                        base=base, start_k=start_k, end_k=end_k, cat=cat,
                        noise=[rnd.lognormvariate(0, 0.035) for _ in range(12)], captured_k=None, cap_pct=0.0,
                        cap_zero=False))
    ctx.res = res


def _scale_resources(ctx: _Ctx) -> None:
    """Escala o custo base de cada empresa para bater o alvo do mes de referencia."""
    direct_total = TOTAL_REF_MONTH * (1 - SHARED_SHARE_OF_TOTAL)
    for c in ctx.comp.values():
        rs = [r for r in ctx.res if r["company"] == c["code"]]
        tot = sum(_cost_at(r, c, 11) for r in rs)
        f = direct_total * c["share"] / tot
        for r in rs:
            r["base"] *= f


# ---------------------------------------------------------------- oportunidades
def _mk_opp(ctx: _Ctx, r: dict, typ: str, pct: float, cost_ref: float, title: str, desc: str,
            status: str | None = None) -> dict:
    _, _, effort, term, risk, _ = {t[0]: t for t in OPP_TYPES}[typ]
    rnd = ctx.rnd
    if typ in ("rightsizing", "off_hours") and r["env"] != "prod":
        risk = "Baixo"
    if typ == "rightsizing" and rnd.random() < 0.25:
        effort = "Baixo"
    term = max(5, int(term * rnd.uniform(0.8, 1.3)))
    st = status or _weighted(rnd, STATUS_W)
    o = dict(company=r["company"], company_id=r["company_id"], cloud=r["cloud"], account_id=r["account_id"],
             resource=r, rid=r["id"], typ=typ, title=title, desc=desc, cost=cost_ref,
             sav=cost_ref * pct, pct=pct * 100, effort=effort, term=term, risk=risk, status=st,
             owner=r["owner"], captured_k=None)
    ctx.opps.append(o)
    return o


def _generate_opps(ctx: _Ctx) -> None:
    """Oportunidades por recurso (exclusivas: sem dupla contagem)."""
    rnd = ctx.rnd
    opp_def = {t[0]: t for t in OPP_TYPES}
    for r in ctx.res:
        if r["end_k"] < 11:
            continue
        c = ctx.comp[r["company"]]
        cost_ref = _cost_at(r, c, 11)
        if cost_ref <= 0:
            continue
        cat, svc, env = r["cat"], r["service"], r["env"]
        o = None
        if r["is_idle"]:
            o = _mk_opp(ctx, r, "idle_resources", rnd.uniform(0.9, 1.0), cost_ref, f"Desligar {r['name']} (sem uso)",
                        f"CPU média de {r['cpu']:.1f}% nos últimos 30 dias em {svc}; sem tráfego relevante.")
        elif r["is_orphan"]:
            o = _mk_opp(ctx, r, "orphan_resources", 1.0, cost_ref, f"Remover volume órfão {r['name']}",
                        f"Volume não anexado a nenhuma instância em {svc}; validar snapshot antes de excluir.")
        elif env in ("dev", "hml") and cat in ("compute", "db", "k8s") and svc != "Exadata Database Service" and rnd.random() < 0.75:
            o = _mk_opp(ctx, r, "off_hours", rnd.uniform(0.55, 0.65), cost_ref, f"Desligar {r['name']} fora do expediente",
                        f"Ambiente {env} ativo 24x7; agendar desligamento noturno e em fins de semana.")
        elif cat in ("compute", "db", "k8s") and r["cpu"] and 5 <= r["cpu"] < 25 and rnd.random() < 0.7:
            o = _mk_opp(ctx, r, "rightsizing", rnd.uniform(0.25, 0.45), cost_ref, f"Rightsizing de {r['name']}",
                        f"CPU média de {r['cpu']:.0f}%; reduzir uma ou duas famílias de tamanho em {svc}.")
        elif cat == "object" and rnd.random() < 0.6:
            o = _mk_opp(ctx, r, "storage_tiering", rnd.uniform(0.30, 0.55), cost_ref, f"Tiering de dados frios em {r['name']}",
                        "Parcela relevante dos objetos sem acesso há mais de 90 dias; aplicar lifecycle para classe fria.")
        elif cat == "logs" and rnd.random() < 0.8:
            o = _mk_opp(ctx, r, "log_retention", rnd.uniform(0.35, 0.55), cost_ref, f"Reduzir retenção de logs em {r['name']}",
                        "Retenção acima do necessário e logs de baixo valor; revisar com Segurança/Compliance.")
        elif cat in ("compute", "db") and r["arch"] == "x86" and env != "dev" and rnd.random() < {
                "aws": 0.5, "azure": 0.2, "oci": 0.2, "gcp": 0.15, "huawei": 0.25}[r["cloud"]]:
            arch = {"aws": "Graviton", "azure": "Ampere/Cobalt", "oci": "Ampere A1", "gcp": "Tau T2A",
                    "huawei": "Kunpeng"}[r["cloud"]]
            o = _mk_opp(ctx, r, "graviton", rnd.uniform(0.15, 0.22), cost_ref, f"Migrar {r['name']} para {arch}",
                        f"Carga compatível com ARM; avaliar migração para {arch} com teste de desempenho.")
        elif cat in ("compute", "db") and env == "prod" and cost_ref > 4000 and rnd.random() < 0.14:
            o = _mk_opp(ctx, r, "modernization", rnd.uniform(0.25, 0.40), cost_ref, f"Modernizar {r['name']}",
                        "Candidato a serviço gerenciado, containers ou serverless; exige refatoração.")
        if o and o["status"] == "Capturada":
            o["captured_k"] = rnd.randint(3, 11)


def _apply_captured(ctx: _Ctx) -> None:
    """Aplica a reducao de custo de oportunidades capturadas e marca recursos otimizados."""
    for o in ctx.opps:
        if o["status"] == "Capturada":
            r = o["resource"]
            r["captured_k"], r["cap_pct"] = o["captured_k"], o["pct"] / 100
            r["is_optimized"] = True
            if o["typ"] in ("idle_resources", "orphan_resources"):
                r["is_idle"] = r["is_orphan"] = False
                r["cap_zero"] = True


# ---------------------------------------------------------------- inserts
_OPP_COLS = ["id", "company_id", "cloud_code", "account_id", "resource_id", "opp_type", "title",
             "description", "current_cost_brl", "savings_monthly_brl", "savings_pct", "effort", "term_days",
             "risk", "priority_score", "status", "owner", "captured_month", "created_at"]
_CAP_COLS = ["month", "opportunity_id", "company_id", "cloud_code", "opp_type", "amount_brl"]


def _insert_resources_and_costs(ctx: _Ctx, w: _Writer) -> None:
    res_rows, cost_rows = [], []
    for r in ctx.res:
        res_rows.append((r["id"], r["account_id"], r["company_id"], r["cloud"], r["service"], r["rtype"], r["name"],
                         r["region"], r["environment"], r["owner"], r["product_id"], r["application_id"],
                         r["cost_center_id"], json.dumps(r["tags"], ensure_ascii=False),
                         "terminated" if r["end_k"] < 11 else r["state"], r["cpu"], r["arch"], r["is_idle"],
                         r["is_orphan"], r["is_optimized"], r["naming_ok"], r["created"], r["retired"]))
    w.copy("resource", ["id", "account_id", "company_id", "cloud_code", "service", "resource_type", "resource_name",
                        "region", "environment", "owner", "product_id", "application_id", "cost_center_id", "tags",
                        "state", "cpu_avg", "arch", "is_idle", "is_orphan", "is_optimized", "naming_ok", "created_at",
                        "retired_at"], res_rows)
    w.cur.execute("SELECT setval(pg_get_serial_sequence('resource','id'), (SELECT max(id) FROM resource))")
    monthly_actual = {c: [0.0] * 12 for c in ctx.comp}
    for r in ctx.res:
        c = ctx.comp[r["company"]]
        for k in range(12):
            v = _cost_at(r, c, k)
            if v <= 0:
                continue
            if r["captured_k"] is not None and k >= r["captured_k"]:
                v *= (1 - r["cap_pct"])
            if v < 0.5:
                continue
            monthly_actual[r["company"]][k] += v
            qty = v / UNIT_PRICE.get(r["cat"], 1.0)
            cost_rows.append((r["id"], ctx.months[k], round(v, 2), round(qty, 2), UNIT_NAME.get(r["cat"], "unidades")))
    ctx.monthly_actual = monthly_actual
    w.copy("cost_monthly", ["resource_id", "month", "cost_brl", "usage_qty", "usage_unit"], cost_rows)
    ctx.cost_rows_count = len(cost_rows)


def _seed_shared(ctx: _Ctx, w: _Writer) -> None:
    rnd = ctx.rnd
    pool_rows, pcost_rows = [], []
    direct_snapshot = {code: list(v) for code, v in ctx.monthly_actual.items()}   # custo direto por empresa/mes
    shared_total = TOTAL_REF_MONTH * SHARED_SHARE_OF_TOTAL
    for i, (code, name, desc, share) in enumerate(SHARED_POOLS, start=1):
        pool_id = i + ctx.id_offset
        pool_rows.append((pool_id, ctx.comp["simpar"]["id"], code, name, None, desc))
        for k in range(12):
            v = shared_total * share * (1.008 ** (k - 11)) * rnd.lognormvariate(0, 0.02)
            pcost_rows.append((pool_id, ctx.months[k], round(v, 2)))
            dsum = sum(direct_snapshot[cc][k] for cc in ctx.comp)
            for cc in ctx.comp:                       # budget considera o custo com rateio proporcional
                ctx.monthly_actual[cc][k] += v * direct_snapshot[cc][k] / dsum
    w.copy("shared_pool", ["id", "company_id", "code", "name", "cloud_code", "description"], pool_rows)
    w.copy("shared_cost_monthly", ["pool_id", "month", "cost_brl"], pcost_rows)
    rules = [(ctx.id_offset + j, m, wgt) for j, (m, wgt) in enumerate([
        ("proportional", "{}"), ("even", "{}"), ("proportional", "{}"),
        ("fixed", json.dumps({"simpar": 0.20, "movida": 0.25, "jsl": 0.20, "vamos": 0.12, "automob": 0.07,
                              "csinfra": 0.08, "csbrasil": 0.08})),
        ("proportional", "{}")], start=1)]
    w.copy("allocation_rule", ["pool_id", "method", "weights"], rules)


def _seed_budget(ctx: _Ctx, w: _Writer) -> None:
    """Budget: plano com crescimento uniforme; vies por empresa."""
    bud_rows = []
    for c in ctx.comp.values():
        b0 = ctx.monthly_actual[c["code"]][0] * (1 + c["bias"])
        for i, m in enumerate(ctx.budget_months):
            bud_rows.append((c["id"], m, round(b0 * (1.010 ** i), 2)))
    w.copy("budget", ["company_id", "month", "amount_brl"], bud_rows)


def _seed_commitments(ctx: _Ctx, w: _Writer) -> dict:
    """Compromissos (SP/RI/CUD...) e cobertura; devolve cov p/ oportunidades de conta."""
    rnd = ctx.rnd
    commit_rows, cov = [], {}
    cid = ctx.id_offset
    for c in ctx.comp.values():
        for cloud in c["mix"]:
            rs = [r for r in ctx.res if r["company"] == c["code"] and r["cloud"] == cloud and r["cat"] in ("compute", "db")
                  and r["end_k"] == 11 and r["env"] == "prod"]
            spend = sum(_cost_at(r, c, 11) for r in rs)
            if spend < 20000:
                continue
            prod_acc = next(a for a, s in ctx.accounts[(c["code"], cloud)] if s == "prod")
            kinds = COMMITMENT_KINDS[cloud][: 1 + (1 if rnd.random() < 0.7 else 0)]
            covs = []
            for kind, term in kinds:
                cid += 1
                coverage = rnd.uniform(22, 68)
                util = rnd.uniform(80, 99)
                covs.append(coverage)
                commit_rows.append((cid, c["id"], prod_acc, cloud, kind, term,
                                    round(spend * coverage / 100 * 0.6 / len(kinds), 2), round(coverage, 2),
                                    round(util, 2), add_months(ctx.ref, rnd.randint(2, 30))))
            cov[(c["code"], cloud)] = (sum(covs) / len(covs) / 100, spend, prod_acc)
    w.copy("commitment", ["id", "company_id", "account_id", "cloud_code", "kind", "term_months", "monthly_commit_brl",
                          "coverage_pct", "utilization_pct", "expires_on"], commit_rows)
    ctx.commitments_count = len(commit_rows)
    return cov


def _generate_commitment_opps(ctx: _Ctx, cov: dict) -> None:
    """Oportunidades de compromisso (nivel de conta) com cobertura alvo de 80%."""
    rnd = ctx.rnd

    class _R(dict):
        pass

    for (ccode, cloud), (coverage, spend, acc) in cov.items():
        gap = max(0.0, 0.85 - coverage)
        if gap < 0.04:
            continue
        comp_c = ctx.comp[ccode]
        for typ, share_, disc, label in (("savings_plans", 0.7, 0.26, "compromisso de compute"),
                                         ("reserved_instances", 0.3, 0.33, "reservas de banco de dados")):
            base_cost = spend * gap * share_
            if base_cost < 5000:
                continue
            fake = _R(company=ccode, company_id=comp_c["id"], cloud=cloud, account_id=acc, id=None,
                      owner="Squad FinOps", env="prod")
            o = _mk_opp(ctx, fake, typ, disc, base_cost,
                        f"Ampliar cobertura de {label} em {cloud.upper()} ({ccode})",
                        f"Cobertura atual de {coverage * 100:.0f}% para meta de 85%; elevar compromissos sobre carga estável.")
            o["rid"] = None
            o["resource"] = None
            if o["status"] == "Capturada":
                o["captured_k"] = rnd.randint(4, 11)


def _insert_opportunities(ctx: _Ctx, w: _Writer) -> None:
    """Score de prioridade, inserts de oportunidades e economia capturada."""
    savs = sorted(o["sav"] for o in ctx.opps)
    s95 = savs[int(len(savs) * 0.95)] if savs else 1.0
    now = datetime.now(timezone.utc)
    opp_rows, cap_rows = [], []
    for i, o in enumerate(ctx.opps, start=1):
        o["id"] = i + ctx.id_offset
        score = 100 * (0.5 * min(1.0, o["sav"] / s95) + 0.25 * (1 - (EFFORT_I[o["effort"]] - 1) / 2)
                       + 0.15 * (1 - (EFFORT_I[o["risk"]] - 1) / 2) + 0.10 * (1 - min(o["term"], 180) / 180))
        cmonth = ctx.months[o["captured_k"]] if o["captured_k"] is not None else None
        opp_rows.append((o["id"], o["company_id"], o["cloud"], o["account_id"], o["rid"], o["typ"], o["title"], o["desc"],
                         round(o["cost"], 2), round(o["sav"], 2), round(o["pct"], 2), o["effort"], o["term"], o["risk"],
                         round(score, 2), o["status"], o["owner"], cmonth, now))
        if cmonth:
            for k in range(o["captured_k"], 12):
                cap_rows.append((ctx.months[k], o["id"], o["company_id"], o["cloud"], o["typ"], round(o["sav"], 2)))
    w.copy("opportunity", _OPP_COLS, opp_rows)
    w.cur.execute("SELECT setval(pg_get_serial_sequence('opportunity','id'), (SELECT max(id) FROM opportunity))")
    w.copy("savings_captured", _CAP_COLS, cap_rows)


def _seed_connections(ctx: _Ctx, w: _Writer) -> int:
    """Conexoes (modo demo) e execucoes de ETL."""
    rnd = ctx.rnd
    cloud_names = dict((x[0], x[1]) for x in CLOUDS)
    conn_rows, etl_rows, n = [], [], ctx.id_offset
    now = datetime.now(timezone.utc)
    for c in ctx.comp.values():
        for cloud in c["mix"]:
            n += 1
            ok = rnd.random() > 0.08
            conn_rows.append((n, c["id"], cloud, f"{c['name']} · {cloud_names[cloud]}",
                              OPP_AUTH[cloud],
                              json.dumps({"accounts": len(ctx.accounts[(c["code"], cloud)])}), None, "demo",
                              "connected" if ok else "error", True,
                              now - timedelta(hours=rnd.randint(1, 20)),
                              "Sincronização de demonstração concluída" if ok else "Credencial expirada (simulado)", now))
            for h in range(3):
                etl_rows.append((n, now - timedelta(days=h, hours=2), now - timedelta(days=h, hours=2) + timedelta(minutes=3),
                                 "success" if (ok or h > 0) else "error", rnd.randint(2000, 9000), rnd.randint(100, 900),
                                 rnd.randint(5, 80), "ok"))
    w.copy("cloud_connection", ["id", "company_id", "cloud_code", "display_name", "auth_type", "config", "secret_enc", "mode",
                                "status", "sync_enabled", "last_sync_at", "last_message", "created_at"], conn_rows)
    w.cur.execute("SELECT setval(pg_get_serial_sequence('cloud_connection','id'), (SELECT max(id) FROM cloud_connection))")
    w.copy("etl_run", ["connection_id", "started_at", "finished_at", "status", "rows_cost", "rows_resources", "rows_recs",
                       "message"], etl_rows)
    return n


def _sync_sequences(w: _Writer) -> None:
    """Sequences dessincronizadas pelo COPY com ids explicitos: realinha todas."""
    for t in ("dim_company", "cloud_account", "dim_product", "dim_application", "dim_cost_center",
              "shared_pool", "commitment", "tag_policy"):
        w.cur.execute(f"SELECT setval(pg_get_serial_sequence('{t}','id'), (SELECT max(id) FROM {t}))")


# ---------------------------------------------------------------- orquestracao
def seed_database(ref: date | None = None, seed: int = 42, verbose: bool = True,
                  org_code: str = "simpar", org_name: str = "Grupo Simpar",
                  is_demo: bool = False, id_offset: int = 0, reset: bool = True) -> dict:
    ref = ref or default_ref()
    ctx = _Ctx(ref=ref, rnd=random.Random(seed),
               months=[add_months(ref, -11 + i) for i in range(12)],
               budget_months=[add_months(ref, -11 + i) for i in range(15)],
               org_code=org_code, org_name=org_name, is_demo=is_demo, id_offset=id_offset)
    log = print if verbose else (lambda *a, **k: None)

    if reset:
        reset_schema()
    w = _Writer()

    # ---- org, clouds, companies
    w.cur.execute("INSERT INTO org (code, name, is_demo) VALUES (%s,%s,%s) RETURNING id",
                  (org_code, org_name, is_demo))
    ctx.org_id = w.cur.fetchone()[0]
    if reset:
        w.copy("dim_cloud", ["code", "name", "color", "cost_source"], CLOUDS)
    for i, c in enumerate(COMPANIES, start=1):
        ctx.comp[c[0]] = dict(id=i + id_offset, code=c[0], name=c[1], seg=c[2], color=c[3], share=c[4], growth=c[5], bias=c[6],
                              cov=c[7], mix=c[8])
    w.copy("dim_company", ["id", "org_id", "code", "name", "segment", "color"],
           [(v["id"], ctx.org_id, v["code"], v["name"], v["seg"], v["color"]) for v in ctx.comp.values()])

    # ---- tag policy
    pol = [("owner", True, None, "Equipe responsavel pelo recurso"),
           ("product", True, None, "Produto de negocio atendido"),
           ("application", True, None, "Aplicacao proprietaria do recurso"),
           ("cost-center", True, None, "Centro de custo contabil"),
           ("environment", True, json.dumps(["prod", "hml", "dev"]), "Ambiente: prod, hml ou dev")]
    w.copy("tag_policy", ["org_id", "tag_key", "required", "allowed_values", "description"],
           [(ctx.org_id, k, r, a, d) for k, r, a, d in pol])

    _seed_accounts(ctx, w)
    _seed_dimensions(ctx, w)
    _generate_resources(ctx)
    if verbose:
        log(f"recursos gerados: {len(ctx.res)}")
    _scale_resources(ctx)
    _generate_opps(ctx)
    _apply_captured(ctx)
    _insert_resources_and_costs(ctx, w)
    if verbose:
        log(f"linhas de custo: {ctx.cost_rows_count}")
    _seed_shared(ctx, w)
    _seed_budget(ctx, w)
    cov = _seed_commitments(ctx, w)
    _generate_commitment_opps(ctx, cov)
    _insert_opportunities(ctx, w)
    n = _seed_connections(ctx, w)
    _sync_sequences(w)

    w.close()
    summary = dict(reference_month=ref.isoformat(), resources=len(ctx.res), cost_rows=ctx.cost_rows_count,
                   opportunities=len(ctx.opps), commitments=ctx.commitments_count, connections=n)
    log("seed concluido:", summary)
    return summary
