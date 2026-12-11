from fastapi import APIRouter, Request
from pydantic import BaseModel
from ..db import q
from ..services.orgs import create_org, delete_org, list_orgs, update_org
from ..services.common import add_months, month_range, org_id, reference_month

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/orgs")
def orgs(request: Request):
    return list_orgs(getattr(request.state, "user", None))


@router.get("/orgs/options")
def org_options():
    """Lista pública de organizações para o seletor da tela de login (sem auth).

    Expõe apenas código/nome/is_demo — nenhum dado de negócio.
    """
    return [{"slug": o["code"], "name": o["name"], "is_demo": o["is_demo"]} for o in list_orgs()]


class OrgIn(BaseModel):
    code: str
    name: str


@router.post("/orgs", status_code=201)
def new_org(body: OrgIn, request: Request):
    return create_org(body.code, body.name, user=getattr(request.state, "user", None))


@router.get("/meta")
def meta():
    ref = reference_month()
    org = q("SELECT code, name, is_demo FROM org WHERE id=:o", o=org_id())[0]
    return {
        "org": org,
        "demo_mode": bool(org.get("is_demo")),
        "reference_month": ref.isoformat(),
        "months": [m.isoformat() for m in month_range()],
        "forecast_months": [add_months(ref, i).isoformat() for i in (1, 2, 3)],
        "companies": q("SELECT code, name, segment, color FROM dim_company WHERE org_id=:o ORDER BY id", o=org_id()),
        "clouds": q("SELECT code, name, color, cost_source FROM dim_cloud ORDER BY code"),
    }


class OrgUpdate(BaseModel):
    name: str


@router.patch("/orgs/{code}")
def edit_org(code: str, body: OrgUpdate, request: Request):
    return update_org(code, body.name, user=getattr(request.state, "user", None))


@router.delete("/orgs/{code}")
def remove_org(code: str, request: Request):
    return delete_org(code, user=getattr(request.state, "user", None))
