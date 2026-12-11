"""Autenticacao e gestao de usuarios do FlipOps.

Login/logout/me usam sessao em cookie; CRUD de usuarios exige perfil admin.
Usuarios sao por organizacao, com membership implicito por e-mail (FlipGuard).
"""
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import auth
from ..db import execute, insert_returning, q

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)
    org: str | None = Field(default=None, max_length=40)  # codigo da organizacao, exigido se houver mais de uma conta


class UserIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    role: str = "leitor"


class UserPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    role: str | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


def _session(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(401, "Não autenticado")
    return user


def _admin(request: Request) -> dict:
    user = _session(request)
    if user["role"] != "admin":
        raise HTTPException(403, "Apenas administradores podem gerenciar usuários")
    return user


def _check_role(role: str | None) -> None:
    if role is not None and role not in auth.ROLES:
        raise HTTPException(400, f"Perfil inválido — use um de: {', '.join(auth.ROLES)}")


@router.post("/login")
def login(body: LoginIn, response: Response):
    # busca global por e-mail (login precede o tenant); se houver mais de uma
    # conta valida, o cliente repete o login informando a organizacao desejada
    candidates = auth.find_users_by_email(body.email, body.org)
    matches = [u for u in candidates if auth.verify_password(body.password, u["password_hash"])]
    if not matches:
        raise HTTPException(401, "Credenciais inválidas")
    if len(matches) > 1:
        orgs = sorted(({"slug": u["org_code"], "name": u["org_name"]} for u in matches), key=lambda x: x["name"])
        raise HTTPException(409, detail={
            "message": "Este e-mail existe em mais de uma organização. Selecione a organização.",
            "orgs": orgs,
        })
    user = matches[0]
    token, csrf = auth.create_session(user["id"])
    auth.purge_expired()
    response.set_cookie(
        auth.SESSION_COOKIE, token, max_age=auth.SESSION_TTL_HOURS * 3600,
        httponly=True, samesite="lax", secure=False, path="/",
    )
    return {"user": auth.public_user(user), "csrf_token": csrf}


@router.post("/logout")
def logout(request: Request, response: Response):
    auth.destroy_session(request.cookies.get(auth.SESSION_COOKIE))
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    user = _session(request)
    return {"user": auth.public_user(user), "csrf_token": user["csrf_token"]}


@router.get("/users")
def list_users(request: Request):
    admin = _admin(request)
    return q("SELECT id, email, name, role, is_active, created_at FROM app_user WHERE org_id=:o ORDER BY name", o=admin["org_id"])


@router.post("/users", status_code=201)
def create_user(body: UserIn, request: Request):
    admin = _admin(request)
    _check_role(body.role)
    email = body.email.lower().strip()
    if auth.find_user_by_email(email, admin["org_id"]):
        raise HTTPException(409, "E-mail já cadastrado nesta organização")
    uid = insert_returning(
        "INSERT INTO app_user(org_id, email, name, password_hash, role) VALUES (:o, :e, :n, :p, :r) RETURNING id",
        o=admin["org_id"], e=email, n=body.name.strip(), p=auth.hash_password(body.password), r=body.role,
    )
    return {"id": uid, "email": email, "name": body.name.strip(), "role": body.role, "is_active": True}


def _check_last_admin(target: dict, new_role: str | None, new_active: bool | None) -> None:
    loses_admin = (new_role is not None and new_role != "admin") or new_active is False
    if target["role"] == "admin" and target["is_active"] and loses_admin and auth.count_active_admins(target["org_id"], target["id"]) == 0:
        raise HTTPException(400, "Não é possível remover o último administrador ativo")


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, request: Request):
    admin = _admin(request)
    _check_role(body.role)
    target = auth.find_user(user_id, admin["org_id"])
    if target is None:
        raise HTTPException(404, "Usuário não encontrado")
    _check_last_admin(target, body.role, body.is_active)
    if target["id"] == admin["id"] and ((body.role is not None and body.role != "admin") or body.is_active is False):
        raise HTTPException(400, "Você não pode rebaixar ou desativar a si mesmo")
    data = body.model_dump(exclude_unset=True)
    if "password" in data:
        execute("UPDATE app_user SET password_hash=:p, updated_at=now() WHERE id=:i AND org_id=:o",
                p=auth.hash_password(data.pop("password")), i=user_id, o=admin["org_id"])
        auth.destroy_user_sessions(user_id)
    sets = ", ".join(f"{k}=:{k}" for k in data)
    if sets:
        execute(f"UPDATE app_user SET {sets}, updated_at=now() WHERE id=:i AND org_id=:o", i=user_id, o=admin["org_id"], **data)
    return {"id": user_id, "email": target["email"], "name": data.get("name", target["name"]),
            "role": data.get("role", target["role"]), "is_active": data.get("is_active", target["is_active"])}


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, request: Request):
    """Exclusão física: remove o usuário da organizacao ativa; sessões caem em cascata."""
    admin = _admin(request)
    target = auth.find_user(user_id, admin["org_id"])
    if target is None:
        raise HTTPException(404, "Usuário não encontrado")
    if target["id"] == admin["id"]:
        raise HTTPException(400, "Você não pode excluir a si mesmo")
    _check_last_admin(target, None, False)
    execute("DELETE FROM app_session WHERE user_id=:i", i=user_id)
    execute("DELETE FROM app_user WHERE id=:i AND org_id=:o", i=user_id, o=admin["org_id"])
