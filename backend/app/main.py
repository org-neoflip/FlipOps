import hmac
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request

from . import auth
from .config import ROOT, settings
from .routers import (auth as auth_router, company, connections, copilot, executive, governance, inventory, mapping, meta,
                      opportunities, showback)
from .services.common import org_exists, reset_org_code, set_org_code

app = FastAPI(title="FlipOps", version="1.0.0",
              description="API de FinOps multi-cloud do Grupo Simpar (modo demonstração com dados fictícios).")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_methods=["*"], allow_headers=["*"])

# Rotas de autenticacao que nao exigem sessao previa
AUTH_EXEMPT = {"/api/auth/login", "/api/auth/logout", "/api/health", "/api/orgs/options"}


async def _call_with_org(request: Request, call_next, code: str | None):
    """Executa a request com o tenant no contexto usado pelas consultas SQL."""
    token = set_org_code(code if code and org_exists(code) else None)
    try:
        return await call_next(request)
    finally:
        reset_org_code(token)


@app.middleware("http")
async def session_auth(request: Request, call_next):
    """Autenticacao por sessao + tenant ativo na mesma pipeline.

    O header X-Org-Code seleciona outra organizacao apenas quando existe conta
    ativa com o mesmo e-mail nela. Sem header, vale a organizacao escolhida no
    login — nunca um tenant diferente do usuario autenticado.
    """
    header_org = (request.headers.get("x-org-code") or "").strip().lower() or None
    if not (settings.require_auth or settings.app_require_auth):
        return await _call_with_org(request, call_next, header_org)
    path = request.url.path
    if not path.startswith("/api/") or path in AUTH_EXEMPT:
        return await _call_with_org(request, call_next, header_org)

    try:
        sess = auth.load_session(
            request.cookies.get(auth.SESSION_COOKIE),
            org_code=header_org,
        )
    except auth.OrgAccessError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=403)
    if sess is None:
        return JSONResponse({"detail": "Não autenticado"}, status_code=401)

    if request.method not in auth.SAFE_METHODS:
        csrf = request.headers.get("x-csrf-token", "")
        if not csrf or not hmac.compare_digest(csrf, sess["csrf_token"]):
            return JSONResponse({"detail": "Token CSRF inválido"}, status_code=403)

    if path.startswith("/api/auth/users"):
        if sess["role"] != "admin":
            return JSONResponse({"detail": "Apenas administradores podem gerenciar usuários"}, status_code=403)
    elif request.method not in auth.SAFE_METHODS and not any(path.startswith(p) for p in auth.READ_ONLY_POST):
        if not auth.role_at_least(sess["role"], "editor"):
            return JSONResponse({"detail": "Seu perfil é somente leitura"}, status_code=403)

    request.state.user = sess
    return await _call_with_org(request, call_next, sess["org_code"])


for r in (meta, auth_router, executive, company, showback, opportunities, governance, inventory, copilot, connections, mapping):
    app.include_router(r.router)

# Em producao local (um unico processo) o FastAPI serve o frontend compilado.
DIST = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        f = DIST / path
        return FileResponse(f if f.is_file() else DIST / "index.html")
