"""Autenticacao por sessao persistida no banco (app_user/app_session).

Perfis: admin (gestao de usuarios + todas as operacoes), editor (leitura e escrita),
leitor (somente leitura). A role viaja na sessao e e verificada a cada request —
nenhuma credencial ou permissao fica em codigo ou .env.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from .db import execute, q1

ROLES = ("admin", "editor", "leitor")
ROLE_RANK = {"leitor": 1, "editor": 2, "admin": 3}
SESSION_COOKIE = "fo_session"
SESSION_TTL_HOURS = 12
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# POSTs que apenas consultam (nao alteram dados): liberados tambem para leitor
READ_ONLY_POST = {"/api/copilot"}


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
    return {"id": u["id"], "email": u["email"], "name": u["name"], "role": u["role"]}


def find_user_by_email(email: str) -> dict | None:
    return q1("SELECT * FROM app_user WHERE lower(email)=lower(:e)", e=email.strip()) or None


def find_user(user_id: int) -> dict | None:
    return q1("SELECT * FROM app_user WHERE id=:i", i=user_id) or None


def create_session(user_id: int) -> tuple[str, str]:
    """Cria sessao no banco e devolve (token de sessao, token CSRF)."""
    token, csrf = new_token(), new_token()
    execute(
        "INSERT INTO app_session(token_hash, user_id, csrf_token, expires_at) VALUES (:t, :u, :c, :e)",
        t=hash_token(token), u=user_id, c=csrf,
        e=datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS),
    )
    return token, csrf


def load_session(token: str | None) -> dict | None:
    """Sessao valida -> dict do usuario + csrf_token. None se invalida/expirada/inativo."""
    if not token:
        return None
    row = q1(
        """SELECT u.id, u.email, u.name, u.role, u.is_active, s.csrf_token, s.expires_at
           FROM app_session s JOIN app_user u ON u.id = s.user_id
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
    return row


def destroy_session(token: str | None) -> None:
    if token:
        execute("DELETE FROM app_session WHERE token_hash=:t", t=hash_token(token))


def destroy_user_sessions(user_id: int) -> None:
    execute("DELETE FROM app_session WHERE user_id=:u", u=user_id)


def purge_expired() -> None:
    execute("DELETE FROM app_session WHERE expires_at < now()")


def ensure_admin_user(email: str = "admin@neoflip.local", password: str = "flipops-dev",
                      name: str = "Administrador") -> None:
    """Bootstrap: cria o primeiro admin se a tabela estiver vazia. Trocar a senha no primeiro acesso."""
    if q1("SELECT count(*) AS n FROM app_user")["n"]:
        return
    execute(
        "INSERT INTO app_user(email, name, password_hash, role) VALUES (:e, :n, :p, 'admin')",
        e=email.lower().strip(), n=name, p=hash_password(password),
    )


def count_active_admins(exclude_id: int | None = None) -> int:
    return int(q1(
        "SELECT count(*) AS n FROM app_user WHERE role='admin' AND is_active AND id IS DISTINCT FROM :e",
        e=exclude_id,
    )["n"])
