import os
from typing import Literal
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    ENVIRONMENT: Literal["development", "testing", "production"] = "development"
    DB_USER: str = "enchentes"
    DB_PASSWORD: str = "enchentes"
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "enchentes"

    DB_POOL_MIN_SIZE: int = 4
    DB_POOL_MAX_SIZE: int = 20

    API_KEYS: str = ""
    TENANT_API_KEYS: str = ""
    WEBHOOK_SECRET_KEY: str = ""
    CORS_ORIGINS: str = ""
    MANUTENCAO_INICIO: str = ""
    MANUTENCAO_FIM: str = ""
    MANUTENCAO_AVISO: str = ""

    @property
    def ambiente_atual(self) -> str:
        ambiente = os.getenv("ENVIRONMENT", self.ENVIRONMENT).strip().lower()
        if ambiente not in ("development", "testing", "production"):
            raise RuntimeError("ENVIRONMENT invalido.")
        return ambiente

    @property
    def chaves_validas(self) -> list[str]:
        chaves = [c.strip() for c in self.API_KEYS.split(",") if c.strip()]
        if not chaves and self.ambiente_atual == "production":
            raise RuntimeError("CRÍTICO: Variável API_KEYS não definida. Recusando inicialização do servidor em ambiente de produção.")
        return chaves

    @property
    def origens_cors(self) -> list[str]:
        if self.ambiente_atual != "production":
            return ["*"]
        origens = [origem.strip().rstrip("/") for origem in self.CORS_ORIGINS.split(",") if origem.strip()]
        if "*" in origens:
            raise RuntimeError("CORS_ORIGINS nao pode permitir todas as origens em producao.")
        return origens

    @property
    def database_url(self) -> str:
        user = quote_plus(self.DB_USER)
        password = quote_plus(self.DB_PASSWORD)
        return f"postgresql://{user}:{password}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
