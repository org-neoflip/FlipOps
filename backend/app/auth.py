"""Autenticacao por sessao persistida no banco (app_user/app_session).

Usuarios sao por organizacao: o mesmo e-mail pode existir em orgs diferentes,
com perfil proprio em cada uma. A troca de organizacao resolve a conta-irma
pelo e-mail — o mesmo modelo do FlipGuard, sem tabela extra de membership.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from .db import execute, q, q1

ROLES = ("admin", "editor", "leitor")
ROLE_RANK = {"leitor": 1, "editor": 2, "admin": 3}
SESSION_COOKIE = "fo_session"
SESSION_TTL_HOURS = 12
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# POSTs que apenas consultam (nao alteram dados): liberados tambem para leitor
READ_ONLY_POST = {"/api/copilot"}


class OrgAccessError(Exception):
    """Organizacao inexistente ou sem conta ativa para o usuario da sessao."""


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, hexdk = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return hmac.compare_digest(dk.hex(), hexdk)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def role_at_least(role: str, minimum: str) -> bool:
    return ROLE_RANK.get(role, 0) >= ROLE_RANK[minimum]


def public_user(u: dict) -> dict:
    return {
        "id": u["id"],
        "org_id": u.get("org_id"),
        "org_code": u.get("org_code", ""),
        "org_name": u.get("org_name", ""),
        "email": u["email"],
        "name": u["name"],
        "role": u["role"],
    }


def _user_select() -> str:
    return """SELECT u.*, o.code AS org_code, o.name AS org_name
              FROM app_user u JOIN org o ON o.id = u.org_id"""


def find_users_by_email(email: str, org_code: str | None = None) -> list[dict]:
    sql = _user_select() + " WHERE lower(u.email)=lower(:e) AND u.is_active"
    params = {"e": email.strip()}
    if org_code:
        sql += " AND o.code=:o"
        params["o"] = org_code.strip().lower()
    return q(sql, **params)


def find_user_by_email(email: str, org_id: int) -> dict | None:
    return q1(_user_select() + " WHERE lower(u.email)=lower(:e) AND u.org_id=:o", e=email.strip(), o=org_id) or None


def find_user(user_id: int, org_id: int) -> dict | None:
    return q1(_user_select() + " WHERE u.id=:i AND u.org_id=:o", i=user_id, o=org_id) or None


def create_session(user_id: int) -> tuple[str, str]:
    """Cria sessao no banco e devolve (token de sessao, token CSRF)."""
    token, csrf = new_token(), new_token()
    execute(
        "INSERT INTO app_session(token_hash, user_id, csrf_token, expires_at) VALUES (:t, :u, :c, :e)",
        t=hash_token(token), u=user_id, c=csrf,
        e=datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS),
    )
    return token, csrf


def load_session(token: str | None, org_code: str | None = None) -> dict | None:
    """Sessao valida -> dict do usuario + csrf_token; resolve a conta da org ativa.

    `org_code` vem do header X-Org-Code. Se ele apontar para outra organizacao,
    exige conta ativa com o mesmo e-mail nela; o perfil retornado passa a ser o
    dessa conta-irma. A sessao/CSRF permanecem os mesmos.
    """
    if not token:
        return None
    row = q1(
        """SELECT u.id, u.org_id, u.email, u.name, u.role, u.is_active, u.password_hash,
                  o.code AS org_code, o.name AS org_name, s.csrf_token, s.expires_at
           FROM app_session s
           JOIN app_user u ON u.id = s.user_id
           JOIN org o ON o.id = u.org_id
           WHERE s.token_hash = :t""",
        t=hash_token(token),
    )
    if not row or not row["is_active"]:
        return None
    exp = row["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        return None

    code = (org_code or "").strip().lower()
    if not code or code == row["org_code"]:
        return row

    org = q1("SELECT id, code, name FROM org WHERE code=:c", c=code)
    if not org:
        raise OrgAccessError("Organização inválida")
    sibling = q1(
        _user_select() + " WHERE u.org_id=:o AND lower(u.email)=lower(:e) AND u.is_active",
        o=org["id"], e=row["email"],
    )
    if not sibling:
        raise OrgAccessError("Sem acesso a esta organização")
    sibling["csrf_token"] = row["csrf_token"]
    sibling["expires_at"] = row["expires_at"]
    return sibling


def destroy_session(token: str | None) -> None:
    if token:
        execute("DELETE FROM app_session WHERE token_hash=:t", t=hash_token(token))


def destroy_user_sessions(user_id: int) -> None:
    execute("DELETE FROM app_session WHERE user_id=:u", u=user_id)


def purge_expired() -> None:
    execute("DELETE FROM app_session WHERE expires_at < now()")


def ensure_admin_user(email: str = "dev@neoflip.com.br", password: str = "N&oflip2026",
                      name: str = "Administrador") -> None:
    """Bootstrap: cria o primeiro admin nas orgs iniciais se a tabela estiver vazia."""
    if q1("SELECT count(*) AS n FROM app_user")["n"]:
        return
    orgs = q("SELECT id FROM org ORDER BY id")
    if not orgs:
        return
    password_hash = hash_password(password)
    for org in orgs:
        execute(
            "INSERT INTO app_user(org_id, email, name, password_hash, role) VALUES (:o, :e, :n, :p, 'admin')",
            o=org["id"], e=email.lower().strip(), n=name, p=password_hash,
        )


def count_active_admins(org_id: int, exclude_id: int | None = None) -> int:
    return int(q1(
        "SELECT count(*) AS n FROM app_user WHERE org_id=:o AND role='admin' AND is_active AND id IS DISTINCT FROM :e",
        o=org_id, e=exclude_id,
    )["n"])
