import json

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from ..connectors.base import ConnectorUnavailable
from ..connectors.factory import CONNECTORS, get_connector, provider_specs
from ..db import execute, insert_returning, q, q1
from ..etl.pipeline import sync_connection_bg
from ..security import decrypt, encrypt
from ..services.common import org_code, org_id

router = APIRouter(prefix="/api/connections", tags=["conexoes"])


class ConnectionIn(BaseModel):
    company: str
    cloud: str
    display_name: str
    mode: str = "demo"
    config: dict = {}
    secrets: dict = {}


def _row(i: int) -> dict:
    r = q1("""SELECT cc.*, co.code AS company_code, co.name AS company_name FROM cloud_connection cc
              JOIN dim_company co ON co.id=cc.company_id WHERE cc.id=:i AND co.org_id=:o""", i=i, o=org_id())
    if not r:
        raise HTTPException(404, "Conexão não encontrada")
    return r


@router.get("/providers")
def providers():
    return provider_specs()


@router.get("")
def listing():
    rows = q("""SELECT cc.id, cc.company_id, co.code AS company_code, co.name AS company_name, cc.cloud_code, cl.name AS cloud_name,
                       cc.display_name, cc.auth_type, cc.config, cc.mode, cc.status, cc.sync_enabled, cc.last_sync_at, cc.last_message,
                       (cc.secret_enc IS NOT NULL) AS has_secret, cl.cost_source,
                       (SELECT COUNT(*)::int FROM resource r JOIN cloud_account ca ON ca.id=r.account_id WHERE ca.company_id=cc.company_id AND ca.cloud_code=cc.cloud_code) AS resource_count,
                       (SELECT ca.external_id FROM cloud_account ca WHERE ca.company_id=cc.company_id AND ca.cloud_code=cc.cloud_code ORDER BY ca.id DESC LIMIT 1) AS external_id,
                       (SELECT e.status FROM etl_run e WHERE e.connection_id=cc.id ORDER BY e.id DESC LIMIT 1) AS last_run_status
                FROM cloud_connection cc JOIN dim_company co ON co.id=cc.company_id JOIN dim_cloud cl ON cl.code=cc.cloud_code
                WHERE co.org_id=:o ORDER BY co.id, cc.cloud_code""", o=org_id())
    return rows


@router.post("")
def create(body: ConnectionIn):
    if body.cloud not in CONNECTORS:
        raise HTTPException(422, "Cloud inválida")
    if body.mode not in ("demo", "live"):
        raise HTTPException(422, "Modo inválido")
    co = q1("SELECT id FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=body.company)
    if not co:
        raise HTTPException(404, "Empresa não encontrada")
    new_id = insert_returning(
        """INSERT INTO cloud_connection (company_id, cloud_code, display_name, auth_type, config, secret_enc, mode, status)
           VALUES (:c,:cl,:n,:a,CAST(:cfg AS jsonb),:s,:m,'pending') RETURNING id""",
        c=co["id"], cl=body.cloud, n=body.display_name, a=CONNECTORS[body.cloud].auth_type,
        cfg=json.dumps(body.config), s=encrypt(body.secrets) if body.secrets else None, m=body.mode)
    return {"id": new_id}


@router.post("/{cid}/test")
def test(cid: int):
    r = _row(cid)
    if r["mode"] == "demo":
        ok, msg = r["status"] != "error", "Modo demonstração: conexão simulada" if r["status"] != "error" else "Credencial expirada (simulado)"
    else:
        try:
            ok, msg = get_connector(r["cloud_code"], r["config"], decrypt(r["secret_enc"])).test()
        except ConnectorUnavailable as e:
            ok, msg = False, str(e)
        except Exception as e:
            ok, msg = False, f"Falha na conexão: {str(e)[:200]}"
    execute("UPDATE cloud_connection SET status=:s, last_message=:m WHERE id=:i", s="connected" if ok else "error", m=msg, i=cid)
    return {"ok": ok, "message": msg}


@router.post("/{cid}/sync", status_code=202)
def sync(cid: int, background: BackgroundTasks):
    """Dispara o ETL em background; a UI acompanha o progresso via etl_run.stats."""
    _row(cid)
    running = q1("""SELECT id FROM etl_run WHERE connection_id=:i AND status='running'
                    AND started_at > now() - interval '1 hour' ORDER BY id DESC LIMIT 1""", i=cid)
    if running:
        raise HTTPException(409, "Já existe uma sincronização em andamento para esta conexão.")
    background.add_task(sync_connection_bg, cid, org_code())
    return {"status": "running"}


class ConnectionPatch(BaseModel):
    company: str | None = None
    display_name: str | None = None
    mode: str | None = None
    config: dict | None = None      # substitui o config inteiro; string vazia limpa o campo (o form envia todos os campos)
    secrets: dict | None = None     # merge sobre os segredos decifrados; valores vazios sao ignorados (nunca sobrescrever com vazio)


@router.patch("/{cid}")
def update(cid: int, body: ConnectionPatch):
    r = _row(cid)
    if body.mode is not None and body.mode not in ("demo", "live"):
        raise HTTPException(422, "Modo inválido")
    sets, p = [], {"i": cid}
    if body.company is not None:
        co = q1("SELECT id FROM dim_company WHERE org_id=:o AND code=:c", o=org_id(), c=body.company)
        if not co:
            raise HTTPException(404, "Empresa não encontrada")
        sets.append("company_id=:co")
        p["co"] = co["id"]
    if body.display_name:
        sets.append("display_name=:dn")
        p["dn"] = body.display_name
    if body.mode is not None:
        sets.append("mode=:m")
        p["m"] = body.mode
    if body.config is not None:
        sets.append("config=CAST(:cfg AS jsonb)")
        p["cfg"] = json.dumps({k: v for k, v in body.config.items() if v not in (None, "")})
    if body.secrets:
        old = decrypt(r["secret_enc"]) or {}
        new = {**old, **{k: v for k, v in body.secrets.items() if v not in (None, "")}}
        if new:
            sets.append("secret_enc=:sec")
            p["sec"] = encrypt(new)
    if sets:
        execute(f"UPDATE cloud_connection SET {', '.join(sets)} WHERE id=:i", **p)
    return {"ok": True}


@router.patch("/{cid}/toggle")
def toggle(cid: int, sync_enabled: bool):
    _row(cid)
    execute("UPDATE cloud_connection SET sync_enabled=:s WHERE id=:i", s=sync_enabled, i=cid)
    return {"ok": True}


@router.delete("/{cid}")
def delete(cid: int):
    _row(cid)
    execute("DELETE FROM cloud_connection WHERE id=:i", i=cid)
    return {"ok": True}


@router.get("/runs")
def runs_by_connection(connection_id: int | None = None, limit: int = 30):
    w, p = ["co.org_id=:o"], {"o": org_id(), "limit": limit}
    if connection_id:
        w.append("e.connection_id=:cid")
        p["cid"] = connection_id
    where = " AND ".join(w)
    return q(f"""SELECT e.id, e.connection_id, cc.display_name, e.started_at, e.finished_at, e.status,
                        e.rows_cost, e.rows_resources, e.rows_recs, e.message, e.stats
                 FROM etl_run e
                 JOIN cloud_connection cc ON cc.id=e.connection_id
                 JOIN dim_company co ON co.id=cc.company_id
                 WHERE {where} ORDER BY e.started_at DESC LIMIT :limit""", **p)


@router.get("/runs/recent")
def runs():
    return runs_by_connection(limit=30)


class SuggestFixIn(BaseModel):
    asset: str


@router.get("/framework-assets")
def framework_assets():
    """Skills e agentes do neoflip-framework disponiveis para analise de erros de sync."""
    from ..services import run_doctor
    try:
        return run_doctor.list_assets()
    except Exception:
        raise HTTPException(503, "neoflip-framework não encontrado; configure NEOFLIP_FRAMEWORK_DIR")


@router.post("/runs/{run_id}/suggest-fix")
def suggest_fix(run_id: int, body: SuggestFixIn):
    from ..services import run_doctor
    return run_doctor.suggest_fix(run_id, body.asset)
