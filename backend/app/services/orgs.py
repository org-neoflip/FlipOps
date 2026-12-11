"""Organizacoes (tenants) e membership implicito por e-mail.

O mesmo e-mail em orgs diferentes representa a mesma pessoa com contas distintas
(role proprio por org). Criar uma organizacao copia a identidade do criador como
admin dela; trocar de org resolve a conta-irma no middleware de sessao.
"""
import json
import re

from fastapi import HTTPException

from .. import auth
from ..db import engine, q, q1
from .common import forget_org

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,30}$")
_DEFAULT_TAG_POLICY = [
    ("owner", None, "Equipe responsavel pelo recurso"),
    ("product", None, "Produto de negocio atendido"),
    ("application", None, "Aplicacao proprietaria do recurso"),
    ("cost-center", None, "Centro de custo contabil"),
    ("environment", ["prod", "hml", "dev"], "Ambiente: prod, hml ou dev"),
]


def list_orgs(user: dict | None = None) -> list[dict]:
    """Orgs acessiveis: aquelas em que existe conta ativa com o mesmo e-mail."""
    if user is None:
        return q("SELECT code, name, is_demo FROM org ORDER BY is_demo, id")
    return q(
        """SELECT o.code, o.name, o.is_demo
           FROM org o JOIN app_user u ON u.org_id = o.id
           WHERE lower(u.email)=lower(:e) AND u.is_active
           ORDER BY o.is_demo, o.id""",
        e=user["email"],
    )


def create_org(code: str, name: str, is_demo: bool = False, user: dict | None = None) -> dict:
    code, name = code.strip().lower(), name.strip()
    if not _CODE_RE.match(code):
        raise HTTPException(422, "Código inválido: use letras minúsculas, números, '-' ou '_' (ex.: neoflip)")
    if not name:
        raise HTTPException(422, "Informe o nome da organização")
    with engine.begin() as c:
        exists = c.exec_driver_sql("SELECT 1 FROM org WHERE code=%s", (code,)).first()
        if exists:
            raise HTTPException(409, f"Já existe uma organização com o código '{code}'")
        org_id = c.exec_driver_sql("INSERT INTO org (code, name, is_demo) VALUES (%s,%s,%s) RETURNING id",
                                   (code, name, is_demo)).scalar_one()
        c.exec_driver_sql("INSERT INTO dim_company (org_id, code, name, segment, color) VALUES (%s,%s,%s,%s,%s)",
                          (org_id, code, name, "Matriz", "#6366f1"))
        for key, allowed, desc in _DEFAULT_TAG_POLICY:
            c.exec_driver_sql(
                "INSERT INTO tag_policy (org_id, tag_key, required, allowed_values, description) VALUES (%s,%s,true,%s,%s)",
                (org_id, key, json.dumps(allowed) if allowed else None, desc))
        if user is not None:
            # o criador vira admin da nova org com a mesma identidade (e-mail/senha)
            c.exec_driver_sql(
                """INSERT INTO app_user (org_id, email, name, password_hash, role, is_active)
                   VALUES (%s,%s,%s,%s,'admin',true)""",
                (org_id, user["email"], user["name"], user["password_hash"]),
            )
    forget_org(code)
    return {"code": code, "name": name, "is_demo": is_demo}


def _sibling(email: str, org_id: int) -> dict:
    return q1(
        "SELECT * FROM app_user WHERE org_id=:o AND lower(email)=lower(:e) AND is_active",
        o=org_id, e=email,
    )


def _target_user(user: dict | None, org_id: int) -> dict | None:
    if user is None:
        return None
    sibling = _sibling(user["email"], org_id)
    if not sibling:
        raise HTTPException(403, "Sem acesso a esta organização")
    return sibling


def _require_org_editor(user: dict | None, org_id: int) -> None:
    sibling = _target_user(user, org_id)
    if sibling is not None and not auth.role_at_least(sibling["role"], "editor"):
        raise HTTPException(403, "Permissão insuficiente nesta organização")


def update_org(code: str, name: str, user: dict | None = None) -> dict:
    name = name.strip()
    if not name:
        raise HTTPException(422, "Informe o nome da organização")
    org = q1("SELECT id FROM org WHERE code=:c", c=code)
    if not org:
        raise HTTPException(404, f"Organização '{code}' não encontrada")
    _require_org_editor(user, org["id"])
    with engine.begin() as c:
        n = c.exec_driver_sql("UPDATE org SET name=%s WHERE code=%s", (name, code)).rowcount
        if not n:
            raise HTTPException(404, f"Organização '{code}' não encontrada")
    forget_org(code)
    return {"code": code, "name": name}


# Tabelas com FK para dim_company, em ordem segura de exclusao (filhas antes das referenciadas).
_COMPANY_TABLES = [
    "savings_captured", "opportunity", "commitment", "budget",
    "shared_pool", "resource", "cloud_connection", "cloud_account",
    "dim_application", "dim_cost_center", "dim_product",
]


def delete_org(code: str, user: dict | None = None) -> dict:
    """Exclui a organizacao e todos os dados vinculados as empresas dela, em transacao unica."""
    row = q1("SELECT id FROM org WHERE code=:c", c=code)
    if not row:
        raise HTTPException(404, f"Organização '{code}' não encontrada")
    oid = row["id"]
    _require_org_editor(user, oid)
    if user is not None:
        if len(list_orgs(user)) <= 1:
            raise HTTPException(422, "Não é possível excluir sua única organização")
    elif int(q1("SELECT count(*) AS n FROM org")["n"]) <= 1:
        raise HTTPException(422, "Não é possível excluir a única organização restante")

    with engine.begin() as c:
        company_ids = [r[0] for r in c.exec_driver_sql("SELECT id FROM dim_company WHERE org_id=%s", (oid,))]
        if company_ids:
            for table in _COMPANY_TABLES:
                c.exec_driver_sql(f"DELETE FROM {table} WHERE company_id = ANY(%s)", (company_ids,))
            c.exec_driver_sql("DELETE FROM company_map_rule WHERE company_id = ANY(%s)", (company_ids,))
        c.exec_driver_sql("DELETE FROM dim_company WHERE org_id=%s", (oid,))
        c.exec_driver_sql("DELETE FROM company_map_rule WHERE org_id=%s", (oid,))
        c.exec_driver_sql("DELETE FROM tag_policy WHERE org_id=%s", (oid,))
        user_ids = [r[0] for r in c.exec_driver_sql("SELECT id FROM app_user WHERE org_id=%s", (oid,))]
        if user_ids:
            c.exec_driver_sql("DELETE FROM app_session WHERE user_id = ANY(%s)", (user_ids,))
            c.exec_driver_sql("DELETE FROM app_user WHERE org_id=%s", (oid,))
        c.exec_driver_sql("DELETE FROM org WHERE id=%s", (oid,))
    forget_org(code)
    return {"code": code, "deleted": True}
