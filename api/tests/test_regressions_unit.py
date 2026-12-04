from __future__ import annotations

import pytest

from app import seguranca
from app.config import Settings
from app.services.routing_engine import RoutingEngine
from app.services.webhook_dispatcher import WebhookDispatcher


def test_database_url_escapes_special_characters() -> None:
    cfg = Settings(
        _env_file=None,
        DB_USER="usr:name",
        DB_PASSWORD="p@ss/word#1%",
        DB_HOST="db.internal",
        DB_PORT=5432,
        DB_NAME="sprain",
    )
    assert cfg.database_url == "postgresql://usr%3Aname:p%40ss%2Fword%231%25@db.internal:5432/sprain"


def test_seguranca_blocks_demo_key_in_api_keys_in_production(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DB_PASSWORD", "super_strong_prod_secret_2026")
    monkeypatch.setenv("WEBHOOK_SECRET_KEY", "x" * 44)
    monkeypatch.setenv("TENANT_API_KEYS", "prod_key_1:ADMIN:cliente_real")
    monkeypatch.setattr(seguranca.settings, "API_KEYS", "key_admin_demo,prod_key_1")
    with pytest.raises(RuntimeError, match="demonstracao"):
        seguranca.validar_configuracao_producao()


@pytest.mark.asyncio
async def test_webhook_dispatcher_dev_ephemeral_key_roundtrip_and_prod_guard(monkeypatch) -> None:
    monkeypatch.delenv("WEBHOOK_SECRET_KEY", raising=False)
    monkeypatch.setattr("app.services.webhook_dispatcher.settings.WEBHOOK_SECRET_KEY", "")
    monkeypatch.setenv("ENVIRONMENT", "testing")

    stored: dict[str, str] = {}

    class FakeConn:
        async def execute(self, query, tenant_id, url, secret_cifrado, eventos):
            stored["secret_cifrado"] = secret_cifrado
            stored["url"] = url

        async def fetchrow(self, query, tenant_id):
            return {"url": stored["url"], "secret_cifrado": stored["secret_cifrado"]}

    conn = FakeConn()
    await WebhookDispatcher.configurar_webhook(conn, "demo_corp", "https://example.com/hook", "my_secret", ["ALERTA"])
    res = await WebhookDispatcher.disparar_evento_sincrono(conn, "demo_corp", "ALERTA", {"ok": True})
    assert res["sucesso"] is True
    assert "X-SPRain-Signature" in res["headers"]

    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="WEBHOOK_SECRET_KEY"):
        await WebhookDispatcher.configurar_webhook(conn, "demo_corp", "https://example.com/hook", "my_secret", ["ALERTA"])


@pytest.mark.asyncio
async def test_routing_engine_respects_infra_context_without_redundant_fetches() -> None:
    queries: list[str] = []

    class FakeConn:
        async def fetch(self, query, *args):
            queries.append(query)
            return []

        async def fetchrow(self, query, *args):
            return None

    RoutingEngine.clear_cache()
    infra = {"pontos": [], "limites": []}
    res = await RoutingEngine.compute_route(
        FakeConn(),
        orig_lon=-46.46,
        orig_lat=-23.54,
        dest_lon=-46.45,
        dest_lat=-23.53,
        tenant_id="demo_corp",
        infra_context=infra,
    )
    assert res is None
    assert len(queries) == 1
    assert "FROM alertas_operacionais" in queries[0]


@pytest.mark.asyncio
async def test_routing_engine_rejects_invalid_tenant_id() -> None:
    class DummyConn:
        pass

    with pytest.raises(ValueError, match="tenant_id"):
        await RoutingEngine.compute_route(
            DummyConn(),
            orig_lon=-46.46,
            orig_lat=-23.54,
            dest_lon=-46.45,
            dest_lat=-23.53,
            tenant_id="bad'; DROP TABLE trechos_osm; --",
            infra_context={"pontos": [], "limites": []},
        )
