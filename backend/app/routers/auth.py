"""Autenticacao e gestao de usuarios do FlipOps.

Login/logout/me usam sessao em cookie; CRUD de usuarios exige perfil admin.
A role e resolvida na sessao (ver app/auth.py e middleware em main.py).
"""
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import auth
from ..db import execute, insert_returning, q, q1

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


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
    user = auth.find_user_by_email(body.email)
    if user is None or not user["is_active"] or not auth.verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Credenciais inválidas")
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
    _admin(request)
    rows = q("SELECT id, email, name, role, is_active, created_at FROM app_user ORDER BY name")
    return rows


@router.post("/users", status_code=201)
def create_user(body: UserIn, request: Request):
    _admin(request)
    _check_role(body.role)
    if auth.find_user_by_email(body.email):
        raise HTTPException(409, "E-mail já cadastrado")
    uid = insert_returning(
        "INSERT INTO app_user(email, name, password_hash, role) VALUES (:e, :n, :p, :r) RETURNING id",
        e=body.email.lower().strip(), n=body.name.strip(), p=auth.hash_password(body.password), r=body.role,
    )
    return {"id": uid, "email": body.email.lower().strip(), "name": body.name.strip(), "role": body.role, "is_active": True}


def _check_last_admin(target: dict, new_role: str | None, new_active: bool | None) -> None:
    loses_admin = (new_role is not None and new_role != "admin") or new_active is False
    if target["role"] == "admin" and target["is_active"] and loses_admin and auth.count_active_admins(target["id"]) == 0:
        raise HTTPException(400, "Não é possível remover o último administrador ativo")


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, request: Request):
    admin = _admin(request)
    _check_role(body.role)
    target = auth.find_user(user_id)
    if target is None:
        raise HTTPException(404, "Usuário não encontrado")
    _check_last_admin(target, body.role, body.is_active)
    if target["id"] == admin["id"] and ((body.role is not None and body.role != "admin") or body.is_active is False):
        raise HTTPException(400, "Você não pode rebaixar ou desativar a si mesmo")
    data = body.model_dump(exclude_unset=True)
    if "password" in data:
        execute("UPDATE app_user SET password_hash=:p, updated_at=now() WHERE id=:i",
                p=auth.hash_password(data.pop("password")), i=user_id)
        auth.destroy_user_sessions(user_id)
    sets = ", ".join(f"{k}=:{k}" for k in data)
    if sets:
        execute(f"UPDATE app_user SET {sets}, updated_at=now() WHERE id=:i", i=user_id, **data)
    return {"id": user_id, "email": target["email"], "name": data.get("name", target["name"]),
            "role": data.get("role", target["role"]), "is_active": data.get("is_active", target["is_active"])}


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, request: Request):
    """Exclusão física: remove o usuário; sessões caem em cascata (FK ON DELETE CASCADE)."""
    admin = _admin(request)
    target = auth.find_user(user_id)
    if target is None:
        raise HTTPException(404, "Usuário não encontrado")
    if target["id"] == admin["id"]:
        raise HTTPException(400, "Você não pode excluir a si mesmo")
    _check_last_admin(target, None, False)
    execute("DELETE FROM app_session WHERE user_id=:i", i=user_id)
    execute("DELETE FROM app_user WHERE id=:i", i=user_id)
