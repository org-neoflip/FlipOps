import base64
import binascii
import hmac
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from .config import ROOT, settings
from .routers import (company, connections, copilot, executive, governance, inventory, mapping, meta,
                      opportunities, showback)
from .services.common import org_exists, reset_org_code, set_org_code

app = FastAPI(title="FlipOps", version="1.0.0",
              description="API de FinOps multi-cloud do Grupo Simpar (modo demonstração com dados fictícios).")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def org_context(request: Request, call_next):
    """Tenant ativo via header X-Org-Code (ex.: alternar entre dados reais e demo)."""
    code = (request.headers.get("x-org-code") or "").strip().lower()
    token = set_org_code(code if code and org_exists(code) else None)
    try:
        return await call_next(request)
    finally:
        reset_org_code(token)


@app.middleware("http")
async def require_basic_auth(request: Request, call_next):
    if not settings.require_auth:
        return await call_next(request)
    if not settings.app_username or not settings.app_password:
        return PlainTextResponse("Application authentication is not configured.", status_code=503)

    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    try:
        userpass = base64.b64decode(token, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        userpass = ""
    username, separator, password = userpass.partition(":")
    valid = (
        scheme.lower() == "basic"
        and bool(separator)
        and hmac.compare_digest(username.encode("utf-8"), settings.app_username.encode("utf-8"))
        and hmac.compare_digest(password.encode("utf-8"), settings.app_password.encode("utf-8"))
    )
    if not valid:
        headers = {"Cache-Control": "no-store"}
        if not request.url.path.startswith("/api/"):
            headers["WWW-Authenticate"] = 'Basic realm="Simpar Control Tower"'
        return PlainTextResponse("Authentication required.", status_code=401, headers=headers)
    return await call_next(request)


for r in (meta, executive, company, showback, opportunities, governance, inventory, copilot, connections, mapping):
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
