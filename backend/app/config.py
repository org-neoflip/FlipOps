from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://finops:finops@127.0.0.1:56433/finops"
    org_code: str = "simpar"                 # tenant padrao; em SaaS vem do token/header
    secret_key: str = ""                     # chave Fernet; se vazia, gera arquivo .secret_key local
    require_auth: bool = False
    app_require_auth: bool = False  # local: .env usa APP_REQUIRE_AUTH
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"  # qualquer endpoint compatível (Groq, OpenRouter, Ollama...)
    neoflip_framework_dir: str = ""           # checkout local do neoflip-framework (skills/agentes p/ sugestão de correção)
    cors_origins: str = "http://localhost:5174,http://127.0.0.1:5174,http://localhost:8888,http://127.0.0.1:8888"


settings = Settings()
