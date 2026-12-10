"""Criptografia de credenciais de conectores (Fernet). Segredos nunca sao devolvidos pela API."""
import json
from cryptography.fernet import Fernet
from .config import settings, ROOT

_KEY_FILE = ROOT / ".secret_key"


def _key() -> bytes:
    if settings.secret_key:
        return settings.secret_key.encode()
    if not _KEY_FILE.exists():
        _KEY_FILE.write_bytes(Fernet.generate_key())
        _KEY_FILE.chmod(0o600)
    return _KEY_FILE.read_bytes()


_fernet: Fernet | None = None


def _cipher() -> Fernet:
    """Instancia unica: ler o arquivo de chave e criar o Fernet a cada chamada era desperdicio."""
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_key())
    return _fernet


def encrypt(payload: dict) -> str:
    return _cipher().encrypt(json.dumps(payload).encode()).decode()


def decrypt(token: str | None) -> dict:
    if not token:
        return {}
    return json.loads(_cipher().decrypt(token.encode()).decode())
