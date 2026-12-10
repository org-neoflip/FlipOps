"""Conector OCI: inventario + custos via APIs REST com assinatura RSA-SHA256 (request signature v1).
Portado do FlipMine (Neoflip-Hub). Somente leitura. Nao depende do SDK `oci`:
usa httpx + cryptography (dependencias core do backend).

Credenciais: tenancy_ocid, user_ocid, fingerprint, region (config) +
private_key_pem, key_passphrase (secretos). Aceita os nomes legados
(tenancy/user/private_key) em conexoes antigas.
Custos: Usage API POST /20200107/usage (granularidade DAILY) agrupada por
servico + compartment; requer policy IAM 'read usage-report'.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from datetime import date
from email.utils import formatdate
from typing import Iterator
from urllib.parse import quote, urlencode

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from .base import CloudConnector, ConnectorUnavailable

_GET_SIGNED_HEADERS = ["date", "(request-target)", "host"]
_POST_SIGNED_HEADERS = ["date", "(request-target)", "host", "x-content-sha256", "content-type", "content-length"]


def _load_key(pem: str, passphrase: str | None = None):
    pem = pem.strip()
    if "\n" not in pem and "\\n" in pem:
        pem = pem.replace("\\r\\n", "\n").replace("\\n", "\n")
    try:
        return serialization.load_pem_private_key(pem.encode(), password=passphrase.encode() if passphrase else None)
    except (ValueError, TypeError) as e:
        raise ConnectorUnavailable(f"Chave privada inválida ou senha incorreta: {e}") from e


class OciSigner:
    """Assinatura OCI v1 para GET e POST (com body SHA-256)."""

    def __init__(self, tenancy_ocid: str, user_ocid: str, fingerprint: str, private_key_pem: str, passphrase: str | None = None):
        self.key_id = f"{tenancy_ocid}/{user_ocid}/{fingerprint}"
        self._key = _load_key(private_key_pem, passphrase)

    def headers(self, method: str, path: str, host: str, query: str = "", body_bytes: bytes | None = None) -> dict:
        target = f"{path}?{query}" if query else path
        date = formatdate(timeval=None, localtime=False, usegmt=True)
        method_upper = method.upper()

        if method_upper == "POST" and body_bytes is not None:
            sha256_digest = base64.b64encode(hashlib.sha256(body_bytes).digest()).decode()
            content_length = str(len(body_bytes))
            content_type = "application/json"
            signing_lines = [
                f"date: {date}",
                f"(request-target): {method.lower()} {target}",
                f"host: {host}",
                f"x-content-sha256: {sha256_digest}",
                f"content-type: {content_type}",
                f"content-length: {content_length}",
            ]
            sig = base64.b64encode(self._key.sign("\n".join(signing_lines).encode("ascii"), padding.PKCS1v15(), hashes.SHA256())).decode()
            return {
                "date": date,
                "host": host,
                "content-type": content_type,
                "content-length": content_length,
                "x-content-sha256": sha256_digest,
                "Authorization": f'Signature version="1",headers="{" ".join(_POST_SIGNED_HEADERS)}",keyId="{self.key_id}",'
                                 f'algorithm="rsa-sha256",signature="{sig}"',
            }

        signing = "\n".join([
            f"date: {date}",
            f"(request-target): {method.lower()} {target}",
            f"host: {host}",
        ])
        sig = base64.b64encode(self._key.sign(signing.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())).decode()
        return {
            "date": date,
            "host": host,
            "Authorization": f'Signature version="1",headers="{" ".join(_GET_SIGNED_HEADERS)}",keyId="{self.key_id}",'
                             f'algorithm="rsa-sha256",signature="{sig}"',
        }


# (kind, servico, path, seletor de (nome, zona, detalhe)) — todos GET com compartmentId.
_SERVICE_JOBS = [
    ("compute.instance", "iaas", "/20160918/instances", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("shape"))),
    ("compute.volume", "iaas", "/20160918/volumes", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("sizeInGBs"))),
    ("compute.boot_volume", "iaas", "/20160918/bootVolumes", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("sizeInGBs"))),
    ("compute.image", "iaas", "/20160918/images", lambda i: (i.get("displayName"), None, i.get("operatingSystemVersion") or i.get("operatingSystem"))),
    ("compute.cluster", "iaas", "/20160918/computeClusters", lambda i: (i.get("displayName"), None, i.get("shape"))),
    ("network.vcn", "iaas", "/20160918/vcns", lambda i: (i.get("displayName"), None, i.get("cidrBlock"))),
    ("network.subnet", "iaas", "/20160918/subnets", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("cidrBlock"))),
    ("network.security_list", "iaas", "/20160918/securityLists", lambda i: (i.get("displayName"), None, "stateless" if i.get("isStateless") else None)),
    ("network.nsg", "iaas", "/20160918/networkSecurityGroups", lambda i: (i.get("displayName"), None, i.get("vcnId"))),
    ("db.autonomous", "database", "/20160918/autonomousDatabases", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("dbWorkload"))),
    ("db.system", "database", "/20160918/dbSystems", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("shape"))),
    ("oke.cluster", "containerengine", "/20180222/clusters", lambda i: (i.get("name"), None, i.get("kubernetesVersion"))),
    ("lb.load_balancer", "iaas", "/20170115/loadBalancers", lambda i: (i.get("displayName"), None, i.get("shapeName"))),
    ("file.filesystem", "filestorage", "/20171215/fileSystems", lambda i: (i.get("displayName"), i.get("availabilityDomain"), i.get("sizeInGBs"))),
    ("file.mount_target", "filestorage", "/20171215/mountTargets", lambda i: (i.get("displayName") or i.get("name"), i.get("availabilityDomain"), None)),
    ("iam.user", "identity", "/20160918/users", lambda i: (i.get("name") or i.get("displayName"), None, i.get("description") or i.get("email"))),
]

_TENANCY_ONLY = {"iam.user"}
_IDLE_STATES = {"STOPPED", "TERMINATED", "SUSPENDED"}


def _tags(item: dict) -> dict:
    """Normaliza freeformTags/definedTags OCI para {chave: valor}."""
    out: dict = {}
    for k, v in (item.get("freeformTags") or {}).items():
        out[k] = v
    for ns_map in (item.get("definedTags") or {}).values():
        for k, v in (ns_map or {}).items():
            out[k] = v.get("value") if isinstance(v, dict) else v
    return out


class OciConnector(CloudConnector):
    cloud = "oci"
    cost_source = "OCI Usage API (custos diarios por servico/compartment) + APIs de inventario"
    auth_type = "API Key"
    fields = [
        ("tenancy_ocid", "OCID do tenancy", False, "ocid1.tenancy.oc1..aaaa…"),
        ("user_ocid", "OCID do usuário de leitura", False, "ocid1.user.oc1..aaaa…"),
        ("fingerprint", "Fingerprint da API key", False, "aa:bb:cc:…"),
        ("region", "Região home (ex.: sa-saopaulo-1)", False, "sa-saopaulo-1"),
        ("private_key_pem", "Chave privada PEM da API key", True, "-----BEGIN PRIVATE KEY-----"),
        ("key_passphrase", "Senha da chave (se houver)", True, ""),
    ]

    def __init__(self, config: dict, secrets: dict):
        super().__init__(config, secrets)
        cfg = dict(self.cfg)
        # aliases de conexoes antigas
        cfg.setdefault("tenancy_ocid", cfg.get("tenancy", ""))
        cfg.setdefault("user_ocid", cfg.get("user", ""))
        self.cfg = cfg
        sec = dict(self.sec)
        sec.setdefault("private_key_pem", sec.get("private_key", ""))
        self.sec = sec
        missing = [k for k in ("tenancy_ocid", "user_ocid", "fingerprint", "region") if not self.cfg.get(k)]
        if missing:
            raise ConnectorUnavailable(f"Configuração OCI incompleta: {', '.join(missing)}")
        if not self.sec.get("private_key_pem"):
            raise ConnectorUnavailable("Credencial OCI ausente: informe a chave privada PEM")
        self.signer = OciSigner(self.cfg["tenancy_ocid"], self.cfg["user_ocid"], self.cfg["fingerprint"],
                                self.sec["private_key_pem"], self.sec.get("key_passphrase"))
        self.region = str(self.cfg["region"]).strip().removesuffix(".oraclecloud.com")
        self._client = httpx.Client(timeout=30)
        self._compartments_cache: list[dict] | None = None
        self._resources_cache: list[dict] | None = None
        self._ns: str | None = None
        self._dead_endpoints: set[tuple[str, str]] = set()
        self.errors: list[str] = []

    # ------------------------------------------------------------ HTTP assinado
    def _request(self, service: str, path: str, params: dict | None = None) -> tuple[list, dict]:
        host = f"{service}.{self.region}.oraclecloud.com"
        base = f"https://{host}"
        params = dict(params or {})
        items: list[dict] = []
        last_body: dict = {}
        while True:
            query = urlencode(params, doseq=True, quote_via=quote)
            url = f"{base}{path}" + (f"?{query}" if query else "")
            r = None
            for attempt in range(5):
                # headers reassinados a cada tentativa: a assinatura inclui o header date
                headers = self.signer.headers("GET", path, host, query)
                try:
                    r = self._client.get(url, headers=headers)
                except httpx.HTTPError as e:
                    if attempt < 4:
                        time.sleep(min(2 ** attempt, 15))
                        continue
                    raise ConnectorUnavailable(f"Falha de rede em {service}.{self.region}: {type(e).__name__}: {e}") from e
                if (r.status_code == 429 or r.status_code >= 500) and attempt < 4:
                    try:
                        delay = float(r.headers.get("retry-after") or "")
                    except ValueError:
                        delay = 0
                    time.sleep(min(delay or (2 ** attempt), 30.0))
                    continue
                break
            if r.status_code == 401:
                raise ConnectorUnavailable("Credencial OCI rejeitada (401): confira usuário, fingerprint e chave")
            if r.status_code == 404:
                raise ConnectorUnavailable(f"Endpoint não encontrado em {service}.{self.region}: {path}")
            if r.status_code >= 400:
                raise ConnectorUnavailable(f"OCI {service} respondeu {r.status_code}: {r.text[:200]}")
            try:
                body = r.json()
            except ValueError as e:
                raise ConnectorUnavailable(f"OCI {service} respondeu não-JSON: {r.text[:120]}") from e
            last_body = body if isinstance(body, dict) else {}
            if isinstance(body, list):
                items.extend(body)
            elif isinstance(body, dict):
                for v in body.values():
                    if isinstance(v, list):
                        items.extend(v)
            next_page = r.headers.get("opc-next-page")
            if not next_page:
                break
            params["page"] = next_page
        return items, last_body

    def _get(self, service: str, path: str, params: dict | None = None) -> dict:
        items, last = self._request(service, path, params)
        return {"items": items, "raw_last": last}

    # ------------------------------------------------------------ estrutura
    def _compartments(self) -> list[dict]:
        """Tenancy + compartments descendentes. O compartment raiz e buscado na API
        para herdar freeformTags/definedTags/nome reais (nao e sintetizado)."""
        if self._compartments_cache is not None:
            return self._compartments_cache
        comps = [{"id": self.cfg["tenancy_ocid"], "displayName": "(tenancy raiz)", "isRoot": True,
                  "compartmentId": self.cfg["tenancy_ocid"], "lifecycleState": "ACTIVE"}]
        try:
            detail = self._get("identity", f"/20160918/compartments/{self.cfg['tenancy_ocid']}", {}).get("raw_last") or {}
            for k in ("freeformTags", "definedTags", "description"):
                if detail.get(k) is not None:
                    comps[0][k] = detail[k]
            if not detail.get("displayName") and detail.get("name"):
                comps[0]["displayName"] = detail["name"]
        except ConnectorUnavailable as e:
            self._note_error(f"compartment raiz: {e}")
        try:
            for c in self._get("identity", "/20160918/compartments", {
                    "compartmentId": self.cfg["tenancy_ocid"], "compartmentIdInSubtree": "true",
                    "accessLevel": "ACCESSIBLE", "limit": 100})["items"]:
                if c.get("id") != self.cfg["tenancy_ocid"] and c.get("lifecycleState") == "ACTIVE":
                    comps.append(c)
        except ConnectorUnavailable as e:
            self._note_error(f"compartments: {e}")
        self._compartments_cache = comps
        return comps

    def _compartment_map(self) -> dict[str, dict]:
        return {c["id"]: c for c in self._compartments()}

    def _collect_compartment(self, comp_id: str) -> Iterator[dict]:
        is_tenancy = comp_id == self.cfg["tenancy_ocid"]
        for kind, service, path, pick in _SERVICE_JOBS:
            if kind in _TENANCY_ONLY and not is_tenancy:
                continue
            if (service, path) in self._dead_endpoints:
                continue
            try:
                for i in self._get(service, path, {"compartmentId": comp_id, "limit": 100})["items"]:
                    if not isinstance(i, dict):
                        continue
                    name, zone, detail = pick(i)
                    yield {"external_id": i.get("id") or i.get("ocid") or f"{kind}:{comp_id}:{name or i.get('shape')}",
                           "kind": kind, "service": service, "name": name or i.get("id"),
                           "region": self.region, "zone": zone,
                           "state": i.get("lifecycleState") or i.get("lifecycle-state"),
                           "tags": _tags(i),
                           "created": i.get("timeCreated"), "detail": detail}
            except ConnectorUnavailable as e:
                if "Endpoint não encontrado" in str(e):
                    self._dead_endpoints.add((service, path))
                self._note_error(f"{kind}: {e}")

    def _namespace(self) -> str | None:
        if self._ns is None:
            try:
                self._ns = ((self._get("objectstorage", "/n", {"compartmentId": self.cfg["tenancy_ocid"]})["raw_last"]) or {}).get("data")
            except ConnectorUnavailable as e:
                self._note_error(f"storage.bucket: {e}")
                self._ns = ""
        return self._ns or None

    def _buckets(self, comp_id: str) -> Iterator[dict]:
        namespace = self._namespace()
        if not namespace:
            return
        path = f"/n/{namespace}/b/"
        if ("objectstorage", path) in self._dead_endpoints:
            return
        try:
            for b in self._get("objectstorage", path,
                               {"compartmentId": comp_id, "limit": 100, "fields": "tags"})["items"]:
                yield {"external_id": b.get("id") or f"bucket:{comp_id}:{b.get('name')}", "kind": "storage.bucket",
                       "service": "objectstorage", "name": b.get("name"), "region": self.region, "zone": None,
                       "state": b.get("lifecycleState") or "AVAILABLE",
                       "tags": _tags(b), "created": b.get("timeCreated"), "detail": None}
        except ConnectorUnavailable as e:
            if "Endpoint não encontrado" in str(e):
                self._dead_endpoints.add(("objectstorage", path))
            self._note_error(f"storage.bucket: {e}")

    def _post_usage(self, path: str, payload: dict) -> list[dict]:
        host = f"usageapi.{self.region}.oci.oraclecloud.com"
        url = f"https://{host}{path}"
        body_bytes = json.dumps(payload).encode("utf-8")
        # retry com backoff: a Usage API estrangula (429) quando varias janelas batem
        # em sequencia; respeita Retry-After e reassina a cada tentativa (header date)
        r = None
        for attempt in range(6):
            headers = self.signer.headers("POST", path, host, "", body_bytes=body_bytes)
            try:
                r = self._client.post(url, content=body_bytes, headers=headers)
            except httpx.HTTPError as e:
                if attempt < 5:
                    time.sleep(min(2 ** attempt, 15))
                    continue
                raise ConnectorUnavailable(f"Falha de rede em {host}: {type(e).__name__}: {e}") from e
            if (r.status_code == 429 or r.status_code >= 500) and attempt < 5:
                try:
                    delay = float(r.headers.get("retry-after") or "")
                except ValueError:
                    delay = 0
                time.sleep(min(delay or (2 ** attempt), 30.0))
                continue
            break
        if r.status_code == 401:
            raise ConnectorUnavailable("Credencial OCI rejeitada (401) no endpoint de custos")
        if r.status_code == 404:
            raise ConnectorUnavailable(f"Endpoint de custos não encontrado em {host}: {path}")
        if r.status_code == 403:
            raise ConnectorUnavailable("Sem permissão de custos: adicione 'read usage-report' na policy IAM")
        if r.status_code >= 400:
            raise ConnectorUnavailable(f"OCI usageapi respondeu {r.status_code}: {r.text[:200]}")
        try:
            data = r.json()
        except ValueError as e:
            raise ConnectorUnavailable(f"OCI usageapi respondeu não-JSON: {r.text[:120]}") from e
        return data.get("items") or (data if isinstance(data, list) else [])

    def _note_error(self, msg: str) -> None:
        if msg not in self.errors:
            self.errors.append(msg)

    # ------------------------------------------------------------ contrato FlipOps
    def test(self) -> tuple[bool, str]:
        data = self._get("identity", f"/20160918/tenancies/{self.cfg['tenancy_ocid']}")
        name = ((data.get("raw_last") or {}).get("data") or {}).get("name") or self.cfg["tenancy_ocid"]
        n = len(self._compartments())
        return True, f"Conexão OK: tenancy {name}, {n} compartment(s) visível(is), região {self.region}"

    def _usage_items(self, start: date, end: date) -> list[dict]:
        payload = {
            "tenantId": self.cfg["tenancy_ocid"],
            "timeUsageStarted": f"{start.isoformat()}T00:00:00Z",
            "timeUsageEnded": f"{end.isoformat()}T00:00:00Z",
            "granularity": "DAILY",
            "queryType": "COST",
            "groupBy": ["service", "compartmentId"],
            "compartmentDepth": 6,
            "isAggregateByTime": False,
        }
        return self._post_usage("/20200107/usage", payload)

    def fetch_costs(self, start: date, end: date) -> list[dict]:
        """Custos diarios da Usage API agregados por mes/servico/compartment.
        Devolve linhas mensais normalizadas; tags carregam as tags do compartment
        (base para o mapeamento de empresa por tag)."""
        comps = self._compartment_map()
        # Usage API DAILY aceita no maximo 93 dias por chamada: fatia a janela
        agg: dict[tuple, dict] = {}
        cur = start
        while cur < end:
            chunk_end = min(date.fromordinal(cur.toordinal() + 90), end)
            items = self._usage_items(cur, chunk_end)
            cur = chunk_end
            time.sleep(1.5)  # respiro entre janelas p/ nao disparar o rate limit da Usage API
            for it in items:
                if not isinstance(it, dict):
                    continue
                day = (it.get("timeUsageStarted") or it.get("timeUsageEnded") or "")[:10]
                if not day:
                    continue
                month = date.fromisoformat(day).replace(day=1)
                comp_ocid = it.get("compartmentId") or ""
                service = it.get("service") or it.get("serviceName") or it.get("productFamily") or "outros"
                key = (month, service, comp_ocid)
                row = agg.setdefault(key, {"month": month, "account": comp_ocid, "service": service,
                                           "cost": 0.0, "currency": it.get("currency") or it.get("currencyCode") or "USD"})
                row["cost"] += float(it.get("computedAmount") or it.get("computed_amount") or 0)
        out = []
        for (month, service, comp_ocid), row in agg.items():
            comp = comps.get(comp_ocid) or {}
            tags = dict(_tags(comp))
            tags["compartment_ocid"] = comp_ocid
            tags["compartment_name"] = comp.get("displayName") or comp.get("name") or comp_ocid
            out.append({**row, "account_name": tags["compartment_name"], "tags": tags})
        return out

    def fetch_resources(self, on_progress=None) -> list[dict]:
        """Inventario normalizado: 1 linha por recurso + compartments.
        on_progress(done_compartments, total_compartments, collected) — cacheado
        para que fetch_recommendations nao repita a varredura."""
        if self._resources_cache is not None and on_progress is None:
            return self._resources_cache
        comps = self._compartments()
        out: list[dict] = []
        for i, c in enumerate(comps):
            comp = {"account": c["id"], "account_name": c.get("displayName"), "service": "identity",
                    "type": "compartment", "name": c.get("displayName") or c["id"], "region": self.region,
                    "zone": None, "state": c.get("lifecycleState"), "tags": _tags(c),
                    "external_id": c["id"], "created": c.get("timeCreated"), "monthly_cost": None}
            out.append(comp)
            for r in self._collect_compartment(c["id"]):
                out.append({"account": c["id"], "account_name": c.get("displayName"), "service": r["service"],
                            "type": r["kind"], "name": r["name"], "region": r["region"], "zone": r.get("zone"),
                            "state": r.get("state"), "tags": r["tags"], "external_id": r["external_id"],
                            "created": r.get("created"), "monthly_cost": None})
                if on_progress and len(out) % 50 == 0:
                    on_progress(i, len(comps), len(out))
            for b in self._buckets(c["id"]):
                out.append({"account": c["id"], "account_name": c.get("displayName"), "service": b["service"],
                            "type": b["kind"], "name": b["name"], "region": b["region"], "zone": None,
                            "state": b.get("state"), "tags": b["tags"], "external_id": b["external_id"],
                            "created": b.get("created"), "monthly_cost": None})
            if on_progress:
                on_progress(i + 1, len(comps), len(out))
        self._resources_cache = out
        return out

    def fetch_recommendations(self) -> list[dict]:
        """Achados simples de inventario: instancias paradas/terminadas."""
        out = []
        for r in self.fetch_resources():
            if r["type"] == "compute.instance" and (r.get("state") or "").upper() in _IDLE_STATES:
                out.append({"account": r["account"], "service": r["service"], "resource": r["name"],
                            "type": "idle_resources", "title": f"Instância OCI {r['state'].lower()}: {r['name']}",
                            "savings_monthly": 0.0, "currency": "USD"})
        return out
