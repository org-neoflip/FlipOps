"""Organizacoes (tenants): criacao de orgs vazias que recebem dados reais via conexoes cloud."""
import json
import re

from fastapi import HTTPException

from ..db import engine, q
from .common import forget_org

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,30}$")
_DEFAULT_TAG_POLICY = [
    ("owner", None, "Equipe responsavel pelo recurso"),
    ("product", None, "Produto de negocio atendido"),
    ("application", None, "Aplicacao proprietaria do recurso"),
    ("cost-center", None, "Centro de custo contabil"),
    ("environment", ["prod", "hml", "dev"], "Ambiente: prod, hml ou dev"),
]


def list_orgs() -> list[dict]:
    return q("SELECT code, name, is_demo FROM org ORDER BY is_demo, id")


def create_org(code: str, name: str, is_demo: bool = False) -> dict:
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
    forget_org(code)
    return {"code": code, "name": name, "is_demo": is_demo}
