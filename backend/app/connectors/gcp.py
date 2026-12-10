"""Conector GCP: inventario via Cloud Asset Inventory + service account JWT
(portado do FlipMine). Custos via export de billing no BigQuery (opcional:
se billing_table nao for informado, fetch_costs devolve vazio).
Recomendacoes via Recommender API quando o SDK google-cloud-recommender estiver instalado.

Credenciais: project_id (config) + service_account_json (segredo).
Roles necessarias: roles/cloudasset.viewer + roles/serviceusage.serviceUsageConsumer;
para custos, leitura da tabela de billing export no BigQuery.
"""
from __future__ import annotations

import json
import time
from datetime import date
from typing import Iterator

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from .base import CloudConnector, ConnectorUnavailable

_TOKEN_URI = "https://oauth2.googleapis.com/token"
_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def _b64url(b: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class GcpConnector(CloudConnector):
    cloud = "gcp"
    cost_source = "Google Cloud Billing export (BigQuery) + Cloud Asset Inventory"
    auth_type = "Service Account"
    fields = [
        ("project_id", "ID do projeto GCP", False, "meu-projeto-123"),
        ("billing_table", "Tabela de billing export (opcional)", False, "projeto.dataset.gcp_billing_export_v1_XXXXXX"),
        ("service_account_json", "Service Account JSON (somente leitura)", True, "{\"type\": \"service_account\", ...}"),
    ]

    def __init__(self, config: dict, secrets: dict):
        super().__init__(config, secrets)
        if not self.cfg.get("project_id"):
            raise ConnectorUnavailable("Configuração GCP incompleta: informe o project_id")
        raw = (self.sec.get("service_account_json") or "").strip()
        if not raw:
            raise ConnectorUnavailable("Credencial GCP ausente: informe o JSON da service account")
        try:
            self._sa = json.loads(raw)
            self._key = serialization.load_pem_private_key(self._sa["private_key"].encode(), password=None)
        except (ValueError, KeyError, TypeError) as e:
            raise ConnectorUnavailable(f"service_account_json inválido: {e}") from e
        for k in ("client_email", "private_key"):
            if not self._sa.get(k):
                raise ConnectorUnavailable(f"service_account_json sem campo obrigatório: {k}")
        self._token_uri = self._sa.get("token_uri") or _TOKEN_URI
        self._client = httpx.Client(timeout=60)
        self._access_token: str | None = None

    # ------------------------------------------------------------ auth (JWT -> OAuth)
    def _jwt(self) -> str:
        now = int(time.time())
        header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        claims = _b64url(json.dumps({
            "iss": self._sa["client_email"], "scope": _SCOPE, "aud": self._token_uri,
            "iat": now, "exp": now + 3600}).encode())
        signing_input = f"{header}.{claims}".encode()
        sig = self._key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return f"{header}.{claims}.{_b64url(sig)}"

    def _token(self) -> str:
        if self._access_token:
            return self._access_token
        r = self._client.post(self._token_uri, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": self._jwt()})
        if r.status_code != 200:
            raise ConnectorUnavailable(f"GCP token endpoint respondeu {r.status_code}: {r.text[:200]}")
        try:
            self._access_token = r.json()["access_token"]
        except (ValueError, KeyError) as e:
            raise ConnectorUnavailable("GCP token endpoint sem access_token na resposta") from e
        return self._access_token

    def _api(self, method: str, url: str, **kw) -> dict:
        headers = {"Authorization": f"Bearer {self._token()}", **kw.pop("headers", {})}
        r = self._client.request(method, url, headers=headers, **kw)
        if r.status_code == 401:
            self._access_token = None
            raise ConnectorUnavailable("GCP rejeitou a credencial (401): confira a service account e as roles")
        if r.status_code == 403:
            raise ConnectorUnavailable(f"GCP negou acesso (403): {r.text[:160]}")
        if r.status_code >= 400:
            raise ConnectorUnavailable(f"GCP respondeu {r.status_code}: {r.text[:160]}")
        return r.json()

    # ------------------------------------------------------------ inventario (Cloud Asset Inventory)
    @staticmethod
    def _kind(asset_type: str) -> str:
        domain, _, rtype = asset_type.partition("/")
        svc = domain.split(".")[0]
        return f"{svc}.{rtype.lower()}" if rtype else svc

    @staticmethod
    def _basename(path: str | None) -> str | None:
        return path.rsplit("/", 1)[-1] if path else None

    def _search_assets(self) -> Iterator[dict]:
        url = "https://cloudasset.googleapis.com/v1/assets:searchAllResources"
        body = {"scope": f"projects/{self.cfg['project_id']}", "pageSize": 500, "contentType": "RESOURCE"}
        while True:
            data = self._api("POST", url, json=body)
            for a in data.get("assets") or []:
                yield a
            token = data.get("nextPageToken")
            if not token:
                break
            body["pageToken"] = token

    # ------------------------------------------------------------ contrato FlipOps
    def test(self) -> tuple[bool, str]:
        proj = self._api("GET", f"https://cloudresourcemanager.googleapis.com/v1/projects/{self.cfg['project_id']}")
        return True, f"Conexão OK: projeto {proj.get('projectId') or self.cfg['project_id']} ({proj.get('name', 'sem nome')})"

    def fetch_costs(self, start: date, end: date) -> list[dict]:
        table = (self.cfg.get("billing_table") or "").strip()
        if not table:
            return []
        bq = self.need("google.cloud.bigquery", "google-cloud-bigquery")
        import google.oauth2.service_account as sa
        cred = sa.Credentials.from_service_account_info(self._sa)
        c = bq.Client(project=self.cfg["project_id"], credentials=cred)
        sql = f"""SELECT FORMAT_DATE('%Y-%m-01', DATE(usage_start_time)) AS month, project.id AS project,
                         service.description AS service,
                         SUM(cost) AS cost, ANY_VALUE(currency) AS currency
                  FROM `{table}` WHERE DATE(usage_start_time) BETWEEN @s AND @e GROUP BY 1,2,3"""
        job = c.query(sql, job_config=bq.QueryJobConfig(query_parameters=[
            bq.ScalarQueryParameter("s", "DATE", start), bq.ScalarQueryParameter("e", "DATE", end)]))
        out = []
        for r in job.result():
            project = r.project or self.cfg["project_id"]
            out.append({"month": date.fromisoformat(r.month), "account": project,
                        "account_name": project, "service": r.service or "outros",
                        "cost": float(r.cost), "currency": r.currency or "USD",
                        "tags": {"project_id": project}})
        return out

    def fetch_resources(self, on_progress=None) -> list[dict]:
        out = []
        for a in self._search_assets():
            data = ((a.get("resource") or {}).get("data")) or {}
            ancestors = a.get("ancestors") or []
            zone = self._basename(data.get("zone")) or next(
                (self._basename(x) for x in ancestors if "/zones/" in x), None)
            region = data.get("region") or next(
                (self._basename(x) for x in ancestors if "/regions/" in x), None)
            name = data.get("displayName") or data.get("name") or self._basename(a.get("name"))
            labels = {k: str(v) for k, v in (data.get("labels") or {}).items()}
            project = self.cfg["project_id"]
            out.append({"account": project, "account_name": project, "service": self._kind(a.get("assetType") or ""),
                        "type": self._kind(a.get("assetType") or ""), "name": name or a.get("name"),
                        "region": region, "zone": zone, "state": data.get("status") or data.get("state"),
                        "tags": labels, "external_id": a.get("name"),
                        "created": data.get("creationTimestamp"), "monthly_cost": None})
        return out

    def fetch_recommendations(self) -> list[dict]:
        try:
            rec = self.need("google.cloud.recommender_v1", "google-cloud-recommender")
        except ConnectorUnavailable:
            return []
        import google.oauth2.service_account as sa
        cred = sa.Credentials.from_service_account_info(self._sa)
        cl = rec.RecommenderClient(credentials=cred)
        out = []
        for project in [self.cfg["project_id"]]:
            parent = (f"projects/{project}/locations/{self.cfg.get('location', 'southamerica-east1')}/"
                      "recommenders/google.compute.instance.MachineTypeRecommender")
            for r in cl.list_recommendations(parent=parent):
                cost = r.primary_impact.cost_projection.cost
                out.append({"account": project, "service": "Compute Engine",
                            "resource": r.content.operation_groups[0].operations[0].resource if r.content.operation_groups else None,
                            "type": "rightsizing", "title": r.description,
                            "savings_monthly": abs(cost.units + cost.nanos / 1e9),
                            "currency": cost.currency_code})
        return out
