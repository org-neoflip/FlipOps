"""Autenticacao por sessao: middleware exige cookie de sessao valida e aplica perfil.

Os testes usam o banco configurado (mesmo dos demais testes): criam um usuario
leitor temporario e o removem no fim.
"""
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import settings
from app.db import execute
from app.main import app

ADMIN = ("admin@neoflip.local", "flipops-dev")
LEITOR = ("leitor.teste@neoflip.local", "leitor123")


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(settings, "require_auth", True)
    monkeypatch.setattr(settings, "app_require_auth", True)
    yield
    execute("DELETE FROM app_user WHERE lower(email)=lower(:e)", e=LEITOR[0])


def _login(client: TestClient, email: str, password: str):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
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
