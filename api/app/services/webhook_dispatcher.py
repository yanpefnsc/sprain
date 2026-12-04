import asyncio
import hashlib
import hmac
import http.client
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict

from cryptography.fernet import Fernet, InvalidToken

from app import database
from app.config import settings
from app.url_segura import URLBloqueada, post_seguro

logger = logging.getLogger("sprain.webhook")
ARQUIVO_SCHEMA = Path(__file__).resolve().parents[3] / "db" / "ci" / "02_webhooks_tenant.sql"
_EPHEMERAL_DEV_KEY: bytes | None = None


def _fernet() -> Fernet:
    global _EPHEMERAL_DEV_KEY
    chave = os.getenv("WEBHOOK_SECRET_KEY", settings.WEBHOOK_SECRET_KEY).strip()
    if chave:
        try:
            return Fernet(chave.encode("utf-8"))
        except (ValueError, TypeError) as exc:
            raise RuntimeError("WEBHOOK_SECRET_KEY invalida: informe uma chave Fernet base64 de 32 bytes.") from exc
    if settings.ambiente_atual == "production":
        raise RuntimeError("WEBHOOK_SECRET_KEY obrigatoria em producao.")
    if _EPHEMERAL_DEV_KEY is None:
        logger.warning("WEBHOOK_SECRET_KEY nao definida; usando chave efemera apenas para este processo.")
        _EPHEMERAL_DEV_KEY = Fernet.generate_key()
    return Fernet(_EPHEMERAL_DEV_KEY)


class WebhookDispatcher:
    @classmethod
    async def garantir_schema(cls) -> None:
        sql = ARQUIVO_SCHEMA.read_text(encoding="utf-8")
        async with database.db_pool.acquire() as conn:
            await conn.execute(sql)

    @classmethod
    async def configurar_webhook(cls, conn, tenant_id: str, url: str, secret: str, eventos: list) -> Dict[str, Any]:
        secret_cifrado = _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")
        await conn.execute(
            """
            INSERT INTO webhooks_tenant (tenant_id, url, secret_cifrado, eventos)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (tenant_id) DO UPDATE
            SET url = EXCLUDED.url,
                secret_cifrado = EXCLUDED.secret_cifrado,
                eventos = EXCLUDED.eventos,
                atualizado_em = now();
            """,
            tenant_id, url, secret_cifrado, eventos,
        )
        return {"tenant_id": tenant_id, "status": "CONFIGURADO", "url": url, "eventos": eventos}

    @classmethod
    def gerar_assinatura(cls, secret: str, payload_bytes: bytes) -> str:
        return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()

    @classmethod
    async def disparar_evento_sincrono(cls, conn, tenant_id: str, evento: str, dados: dict) -> Dict[str, Any]:
        row = await conn.fetchrow(
            "SELECT url, secret_cifrado FROM webhooks_tenant WHERE tenant_id = $1;",
            tenant_id,
        )
        if row is None:
            return {"sucesso": False, "motivo": "WEBHOOK_NAO_CONFIGURADO"}

        try:
            secret = _fernet().decrypt(row["secret_cifrado"].encode("utf-8")).decode("utf-8")
        except InvalidToken:
            return {"sucesso": False, "motivo": "SEGREDO_ILEGIVEL"}

        payload = {
            "evento": evento,
            "timestamp": time.time(),
            "tenant_id": tenant_id,
            "payload": dados
        }
        payload_json = json.dumps(payload, sort_keys=True)
        assinatura = cls.gerar_assinatura(secret, payload_json.encode("utf-8"))

        headers_envio = {
            "Content-Type": "application/json",
            "X-SPRain-Signature": assinatura,
            "X-SPRain-Event": evento
        }

        return {
            "sucesso": True,
            "url_destino": row["url"],
            "headers": headers_envio,
            "payload_enviado": payload,
            "assinatura_valida": True
        }

    @classmethod
    def _enviar_http(cls, url: str, headers: Dict[str, str], corpo: bytes, timeout: float = 5.0) -> Dict[str, Any]:
        envio_headers = dict(headers)
        envio_headers["User-Agent"] = "SPRain-Webhook/1.0"
        try:
            codigo = post_seguro(url, envio_headers, corpo, timeout=timeout)
        except URLBloqueada:
            return {"enviado": False, "motivo": "URL_BLOQUEADA"}
        except (OSError, http.client.HTTPException, ValueError) as erro:
            return {"enviado": False, "motivo": "FALHA_ENVIO", "tipo_erro": type(erro).__name__}
        return {"enviado": True, "codigo_http": codigo, "entregue": 200 <= codigo < 300}

    @classmethod
    async def enviar_resultado(cls, resultado: Dict[str, Any]) -> Dict[str, Any]:
        corpo = json.dumps(resultado["payload_enviado"], sort_keys=True).encode("utf-8")
        return await asyncio.to_thread(cls._enviar_http, resultado["url_destino"], resultado["headers"], corpo)


    @classmethod
    async def notificar_alerta_corredor(cls, conn, evento: str, dados: dict) -> list:
        linhas = await conn.fetch("""
            SELECT tenant_id FROM webhooks_tenant
            WHERE $1 = ANY(eventos) OR 'TODOS' = ANY(eventos) OR array_length(eventos, 1) = 0
        """, evento)
        resultados = []
        for linha in linhas:
            res = await cls.disparar_evento_sincrono(conn, linha["tenant_id"], evento, dados)
            if res.get("sucesso"):
                res["envio"] = await cls.enviar_resultado(res)
            resultados.append(res)
        return resultados
