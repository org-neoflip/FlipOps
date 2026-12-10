"""Regras de mapeamento empresa<->cloud (rateio de custos e escopo de visao)."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from ..db import execute, insert_returning, q, q1
from ..services.common import org_id

router = APIRouter(prefix="/api/mapping", tags=["mapeamento"])
KINDS = ("account", "compartment", "tag")


class RuleIn(BaseModel):
    cloud_code: str
    match_kind: str = Field(pattern="^(account|compartment|tag)$")
    match_value: str = Field(min_length=1, max_length=500)
    company: str  # company_code


def _company(code: str) -> int:
    r = q1("SELECT id FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=code)
    if not r:
        raise HTTPException(404, "Empresa não encontrada")
    return r["id"]


@router.get("/rules")
def rules(cloud: str | None = None):
    w, p = "r.org_id=:o", {"o": org_id()}
    if cloud:
        w += " AND r.cloud_code=:cl"
        p["cl"] = cloud
    return q(f"""SELECT r.id, r.cloud_code, cl.name AS cloud_name, r.match_kind, r.match_value,
                       r.company_id, co.code AS company_code, co.name AS company_name
                FROM company_map_rule r
                JOIN dim_cloud cl ON cl.code=r.cloud_code
                JOIN dim_company co ON co.id=r.company_id
                WHERE {w} ORDER BY r.cloud_code, r.match_kind, r.match_value""", **p)


@router.post("/rules")
def create_rule(body: RuleIn):
    cid = _company(body.company)
    try:
        rid = insert_returning("""INSERT INTO company_map_rule (org_id, cloud_code, match_kind, match_value, company_id)
                                   VALUES (:o,:cl,:k,:v,:c) RETURNING id""",
                                o=org_id(), cl=body.cloud_code, k=body.match_kind,
                                v=body.match_value.strip(), c=cid)
    except IntegrityError:
        raise HTTPException(409, "Regra duplicada para esta cloud")
    return {"id": rid}


@router.delete("/rules/{rid}")
def delete_rule(rid: int):
    n = q1("SELECT COUNT(*) AS n FROM company_map_rule WHERE id=:i AND org_id=:o", i=rid, o=org_id())
    if not n["n"]:
        raise HTTPException(404, "Regra não encontrada")
    execute("DELETE FROM company_map_rule WHERE id=:i", i=rid)
    return {"ok": True}
