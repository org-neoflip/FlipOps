"""Autenticacao por sessao: middleware exige cookie de sessao valida e aplica perfil.

Os testes usam o banco configurado (mesmo dos demais testes): criam um usuario
leitor temporario e o removem no fim.
"""
import time

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import settings
from app.db import execute, insert_returning
from app.main import app

ADMIN = ("dev@neoflip.com.br", "N&oflip2026")
LEITOR = ("leitor.teste@neoflip.local", "leitor123")


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(settings, "require_auth", True)
    monkeypatch.setattr(settings, "app_require_auth", True)
    yield
    execute("DELETE FROM app_user WHERE lower(email)=lower(:e)", e=LEITOR[0])


def _login(client: TestClient, email: str, password: str, org: str = "simpar"):
    r = client.post("/api/auth/login", json={"email": email, "password": password, "org": org})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def test_session_auth_protects_the_app(auth_on):
    client = TestClient(app)
    assert client.get("/api/copilot/status").status_code == 401
    _login(client, *ADMIN)
    assert client.get("/api/copilot/status").status_code == 200
    assert client.get("/api/auth/me").json()["user"]["role"] == "admin"


def test_csrf_required_on_writes(auth_on):
    client = TestClient(app)
    csrf = _login(client, *ADMIN)
    assert client.post("/api/orgs", json={"code": "t", "name": "t"}).status_code == 403
    r = client.post("/api/orgs", json={"code": "t", "name": "t"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code in (201, 422)  # passou pelo CSRF (422 = payload invalido para org)


def test_leitor_is_read_only_and_cannot_manage_users(auth_on):
    admin = TestClient(app)
    csrf = _login(admin, *ADMIN)
    admin.post("/api/auth/users", json={
        "name": "Leitor Teste", "email": LEITOR[0], "password": LEITOR[1], "role": "leitor",
    }, headers={"X-CSRF-Token": csrf})

    leitor = TestClient(app)
    leitor_csrf = _login(leitor, *LEITOR)
    assert leitor.get("/api/meta").status_code == 200
    assert leitor.post("/api/orgs", json={"code": "t", "name": "t"},
                       headers={"X-CSRF-Token": leitor_csrf}).status_code == 403
    assert leitor.get("/api/auth/users").status_code == 403
    users_neoflip = admin.get("/api/auth/users", headers={"X-Org-Code": "neoflip"}).json()
    assert LEITOR[0] not in {u["email"] for u in users_neoflip}


def test_login_org_selection_and_org_switching(auth_on):
    """Mesmo e-mail/senha em duas orgs: login sem `org` retorna 409; com org entra.
    Depois da sessão criada, X-Org-Code resolve a conta-irmã e o perfil dela."""
    suffix = str(int(time.time() * 1000))[-10:]
    org_a, org_b = f"ta{suffix}", f"tb{suffix}"
    email = f"multi{suffix}@neoflip.local"
    password = "multi12345"
    password_hash = auth.hash_password(password)
    ids = []
    try:
        for code, role in ((org_a, "leitor"), (org_b, "admin")):
            oid = insert_returning("INSERT INTO org(code, name) VALUES (:c, :n) RETURNING id", c=code, n=f"Org {code}")
            ids.append(oid)
            execute("INSERT INTO app_user(org_id, email, name, password_hash, role) VALUES (:o, :e, :n, :p, :r)",
                    o=oid, e=email, n="Multi Org", p=password_hash, r=role)

        client = TestClient(app)
        r = client.post("/api/auth/login", json={"email": email, "password": password})
        assert r.status_code == 409
        detail = r.json()["detail"]
        assert {o["slug"] for o in detail["orgs"]} == {org_a, org_b}

        r = client.post("/api/auth/login", json={"email": email, "password": password, "org": org_b})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["org_code"] == org_b
        assert r.json()["user"]["role"] == "admin"

        # Sem header, o tenant dos dados é a org escolhida no login; com header, a conta-irmã.
        assert client.get("/api/meta").json()["org"]["code"] == org_b
        assert client.get("/api/meta", headers={"X-Org-Code": org_a}).json()["org"]["code"] == org_a
        assert client.get("/api/auth/me", headers={"X-Org-Code": org_a}).json()["user"]["role"] == "leitor"
        assert client.get("/api/auth/me", headers={"X-Org-Code": "simpar"}).status_code == 403
    finally:
        execute("DELETE FROM app_user WHERE lower(email)=lower(:e)", e=email)
        for oid in ids:
            execute("DELETE FROM org WHERE id=:i", i=oid)


def test_create_org_clones_creator_as_admin(auth_on):
    """Criar organizacao pela UI copia e-mail/senha do criador como admin dela."""
    suffix = str(int(time.time() * 1000))[-10:]
    code = f"nc{suffix}"
    client = TestClient(app)
    csrf = _login(client, *ADMIN)
    created = False
    try:
        r = client.post("/api/orgs", json={"code": code, "name": "Org clonada"},
                        headers={"X-CSRF-Token": csrf, "X-Org-Code": "simpar"})
        assert r.status_code == 201, r.text
        created = True

        fresh = TestClient(app)
        r = fresh.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1], "org": code})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["org_code"] == code
        assert r.json()["user"]["role"] == "admin"
    finally:
        if created:
            client.delete(f"/api/orgs/{code}", headers={"X-CSRF-Token": csrf, "X-Org-Code": "simpar"})
