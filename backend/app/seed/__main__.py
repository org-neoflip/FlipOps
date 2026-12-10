import argparse
from datetime import date
from .generate import seed_database, default_ref

ap = argparse.ArgumentParser(description="Carrega dados de DEMONSTRACAO (ficticios)")
ap.add_argument("--ref", help="mes de referencia YYYY-MM (padrao: ultimo mes fechado)")
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--demo", action="store_true",
                help="semeia a organizacao de demonstracao (simpar-demo) sem resetar o banco")
a = ap.parse_args()
ref = default_ref()
if a.ref:
    y, m = a.ref.split("-")
    ref = date(int(y), int(m), 1)
if a.demo:
    seed_database(ref, a.seed, org_code="simpar-demo", org_name="Grupo Simpar (Demonstração)",
                  is_demo=True, id_offset=100000, reset=False)
else:
    seed_database(ref, a.seed)
