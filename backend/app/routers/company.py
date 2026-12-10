import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..db import execute, insert_returning, q, q1
from ..services import kpis as K
from ..services.common import add_months, org_id, parse_month, pct_change

router = APIRouter(prefix="/api/company", tags=["cio-empresa"])

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,30}$")


class CompanyIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    segment: str | None = None
    color: str | None = None


class CompanyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    segment: str | None = None
    color: str | None = None


@router.get("")
def list_companies():
    return q("""SELECT c.id, c.code, c.name, c.segment, c.color,
                       (SELECT COUNT(*)::int FROM cloud_connection cc WHERE cc.company_id=c.id) AS connections,
                       (SELECT COUNT(*)::int FROM resource r WHERE r.company_id=c.id) AS resources,
                       (SELECT COUNT(*)::int FROM company_map_rule mr WHERE mr.company_id=c.id) AS map_count
                FROM dim_company c WHERE c.org_id=:o ORDER BY c.id""", o=org_id())


@router.post("", status_code=201)
def create_company(body: CompanyIn):
    code = body.code.strip().lower()
    if not _CODE_RE.match(code):
        raise HTTPException(422, "Código inválido: use letras minúsculas, números, '-' ou '_' (ex.: neoflip)")
    if q1("SELECT 1 AS x FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=code):
        raise HTTPException(409, "Já existe uma empresa com esse código")
    cid = insert_returning("""INSERT INTO dim_company (org_id, code, name, segment, color)
                              VALUES (:o,:c,:n,:s,:cl) RETURNING id""",
                           o=org_id(), c=code, n=body.name.strip(), s=body.segment, cl=body.color or "#6366f1")
    return {"id": cid, "code": code}


@router.patch("/{code}")
def update_company(code: str, body: CompanyPatch):
    if not q1("SELECT 1 AS x FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=code):
        raise HTTPException(404, "Empresa não encontrada")
    sets, p = [], {"o": org_id(), "c": code}
    for col, val in (("name", body.name), ("segment", body.segment), ("color", body.color)):
        if val is not None:
            sets.append(f"{col}=:{col}")
            p[col] = val.strip() if isinstance(val, str) else val
    if sets:
        execute(f"UPDATE dim_company SET {', '.join(sets)} WHERE org_id=:o AND code=:c", **p)
    return {"ok": True}


@router.delete("/{code}")
def delete_company(code: str):
    co = q1("SELECT id FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=code)
    if not co:
        raise HTTPException(404, "Empresa não encontrada")
    refs = q1("""SELECT (SELECT COUNT(*) FROM resource WHERE company_id=:i)
                      + (SELECT COUNT(*) FROM cloud_connection WHERE company_id=:i)
                      + (SELECT COUNT(*) FROM cloud_account WHERE company_id=:i)
                      + (SELECT COUNT(*) FROM dim_product WHERE company_id=:i)
                      + (SELECT COUNT(*) FROM opportunity WHERE company_id=:i)
                      + (SELECT COUNT(*) FROM budget WHERE company_id=:i) AS n""", i=co["id"])
    if refs["n"]:
        raise HTTPException(409, "Empresa possui dados vinculados (recursos, conexões ou oportunidades). Remova-os antes de excluir.")
    execute("DELETE FROM dim_company WHERE id=:i", i=co["id"])
    return {"ok": True}


@router.get("/{code}/overview")
def overview(code: str, month: str | None = None):
    co = q1("SELECT code, name, segment, color FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=code)
    if not co:
        raise HTTPException(404, "Empresa não encontrada")
    m = parse_month(month)
    dims = {d: K.breakdown(d, m, code) for d in ("cloud", "product", "application", "cost_center", "environment", "owner", "service")}
    # desvios: aplicacao x cloud com maior variacao absoluta vs. mes anterior
    prev = add_months(m, -1)
    dev = q("""SELECT COALESCE(application_name,'Sem aplicação') AS application, cloud_code,
                      COALESCE(SUM(cost_brl) FILTER (WHERE month=:m),0) AS cost,
                      COALESCE(SUM(cost_brl) FILTER (WHERE month=:p),0) AS prev
               FROM v_cost WHERE org_id=:o AND company_code=:c AND month IN (:m,:p)
               GROUP BY 1,2 HAVING COALESCE(SUM(cost_brl) FILTER (WHERE month=:m),0) + COALESCE(SUM(cost_brl) FILTER (WHERE month=:p),0) > 0""",
            o=org_id(), c=code, m=m, p=prev)
    deviations = []
    for d in dev:
        delta = d["cost"] - d["prev"]
        pc = pct_change(d["cost"], d["prev"])
        if abs(delta) >= 1500 and (pc is None or abs(pc) >= 5):
            deviations.append({**d, "delta": round(delta, 2), "pct": pc, "cost": round(d["cost"], 2), "prev": round(d["prev"], 2),
                               "severity": "alta" if abs(delta) >= 15000 else "média"})
    deviations.sort(key=lambda x: -abs(x["delta"]))
    opps = q("""SELECT id, title, opp_type, cloud_code, savings_monthly_brl, savings_pct, effort, term_days, risk, status, priority_score
                FROM v_opportunity WHERE org_id=:o AND company_code=:c AND status <> 'Capturada'
                ORDER BY savings_monthly_brl DESC LIMIT 8""", o=org_id(), c=code)
    quick = q("""SELECT id, title, opp_type, cloud_code, savings_monthly_brl, savings_pct, effort, term_days, risk, status
                 FROM v_opportunity WHERE org_id=:o AND company_code=:c AND status <> 'Capturada' AND effort='Baixo' AND term_days <= 20
                 ORDER BY savings_monthly_brl DESC LIMIT 6""", o=org_id(), c=code)
    by_type = q("""SELECT opp_type, SUM(savings_monthly_brl) AS savings, COUNT(*) AS n FROM v_opportunity
                   WHERE org_id=:o AND company_code=:c AND status <> 'Capturada' GROUP BY 1 ORDER BY 2 DESC""", o=org_id(), c=code)
    return {"company": co, "month": m.isoformat(), "kpis": K.kpi_block(m, code), "trend": K.trend(code), "breakdown": dims,
            "by_cloud_share": dims["cloud"], "deviations": deviations[:8], "opportunities": opps, "quick_wins": quick,
            "opportunities_by_type": by_type, "savings": K.savings_series(code)}
