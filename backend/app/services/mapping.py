"""Mapeamento de empresas: regras que atribuem recursos e custos a dim_company.

match_kind:
  account     - external_id da conta ou nome (AWS account id, projeto GCP, subscription Azure...)
  compartment - OCID de compartment OCI ( tambem casa tags['compartment_ocid'] )
  tag         - "Chave=Valor" contra as tags/labels do recurso ou do compartment

Precedencia: account/compartment > tag > empresa padrao da conexao.
"""
from __future__ import annotations

from ..db import q


def load_rules(org: int, cloud_code: str) -> list[dict]:
    return q("""SELECT r.id, r.match_kind, r.match_value, r.company_id, co.code AS company_code, co.name AS company_name
                FROM company_map_rule r JOIN dim_company co ON co.id = r.company_id
                WHERE r.org_id = :o AND r.cloud_code = :cl ORDER BY r.id""", o=org, cl=cloud_code)


def _tag_match(tags: dict, match_value: str) -> bool:
    """'Chave=Valor' exato; tambem aceita 'Chave:Valor'."""
    for sep in ("=", ":"):
        if sep in match_value:
            k, v = match_value.split(sep, 1)
            return str(tags.get(k.strip(), "")) == v.strip()
    # sem separador: casa qualquer tag com esse valor
    return any(str(v) == match_value for v in tags.values())


def resolve_company_id(rules: list[dict], account_key: str, account_name: str | None,
                       tags: dict | None, default_company_id: int) -> int:
    tags = tags or {}
    comp_ocid = tags.get("compartment_ocid") or ""
    for kind_priority in (("account", "compartment"), ("tag",)):
        for r in rules:
            if r["match_kind"] not in kind_priority:
                continue
            mv = r["match_value"]
            if r["match_kind"] == "account" and mv in (account_key, account_name or ""):
                return r["company_id"]
            if r["match_kind"] == "compartment" and mv in (comp_ocid, account_key):
                return r["company_id"]
            if r["match_kind"] == "tag" and _tag_match(tags, mv):
                return r["company_id"]
    return default_company_id


def tag_value(tags: dict | None, *keys: str) -> str | None:
    """Extrai valor de tag por lista de chaves candidatas (case-insensitive)."""
    if not tags:
        return None
    low = {str(k).lower(): v for k, v in tags.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, ""):
            return str(v)
    return None
