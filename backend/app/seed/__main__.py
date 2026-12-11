import argparse
from datetime import date
from .. import auth
from .generate import seed_database, default_ref

ap = argparse.ArgumentParser(description="Carrega dados de DEMONSTRACAO (ficticios)")
ap.add_argument("--ref", help="mes de referencia YYYY-MM (padrao: ultimo mes fechado)")
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--demo", action="store_true",
                help="semeia a organizacao de demonstracao (simpar-demo) sem resetar o banco")
ap.add_argument("--reset", action="store_true",
                help="DESTRUTIVO: apaga o schema inteiro (todas as orgs) e recria so a org de demonstracao")
a = ap.parse_args()
ref = default_ref()
if a.ref:
    y, m = a.ref.split("-")
    ref = date(int(y), int(m), 1)
if a.demo:
    seed_database(ref, a.seed, org_code="simpar-demo", org_name="Grupo Simpar (Demonstração)",
                  is_demo=True, id_offset=100000, reset=False)
else:
    from ..db import scalar
    if scalar("SELECT to_regclass('public.org') IS NOT NULL") and scalar("SELECT count(*) FROM org") and not a.reset:
        raise SystemExit("O banco ja possui organizacoes. O seed completo APAGA tudo; use --demo (aditivo) ou --reset para confirmar.")
    seed_database(ref, a.seed)
auth.ensure_admin_user()  # bootstrap: primeiro admin (trocar a senha no primeiro acesso)
print("admin inicial: admin@neoflip.local / flipops-dev")
