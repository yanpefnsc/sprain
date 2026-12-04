# SPRain • Inteligência Climática e Resiliência Logística

**Plataforma B2B colaborativa para avaliação de risco pluviométrico, restrições físicas de veículos pesados e roteamento alternativo em malha viária PostGIS/pgRouting.**

---

## O que é e qual problema resolve

Eventos de chuva severa e alagamentos causam interdições, atrasos e desvios não planejados em corredores rodoviários e urbanos. O **SPRain** integra telemetria meteorológica, dados de vulnerabilidade viária (IVI), restrições físicas de caminhões (altura, largura, comprimento, peso e eixos) e tarifas de pedágio para apoiar gestores logísticos na decisão entre manter a rota planejada ou acionar um desvio seguro, registrando trilha auditável por empresa (`tenant_id`).

### Quem se beneficia

- **Transportadoras e operadores logísticos:** simulação de impacto por cenário de chuva, importação em lote via manifesto CSV, cálculo comparativo de custo de desvio e registro formal de decisão.
- **Gestores de frota e despacho:** painel web operacional (`/static/b2b.html`) com alertas ativos, inspeção de restrições de pontes/viadutos e exportação de contingência (CSV/PDF).
- **Times de engenharia e integração (TMS/ERP):** API REST em FastAPI documentada via OpenAPI/Swagger (`/docs`), com webhooks assinados via HMAC-SHA256 e proteção anti-SSRF.

---

## Arquitetura e Stack Tecnológica

```mermaid
flowchart LR
    UI["Painel Web B2B<br/>(HTML/CSS/JS + MapLibre)"] -->|HTTP + X-API-Key| API["API FastAPI<br/>(Routers, RBAC, Rate Limit)"]
    API --> RE["RoutingEngine<br/>(pgRouting pgr_dijkstra)"]
    API --> EE["EconomicEngine &<br/>ViagemCaminhao"]
    API --> WD["WebhookDispatcher<br/>(HMAC-SHA256 + Anti-SSRF)"]
    WK["Workers de Coleta<br/>(Open-Meteo, CGE, ANP, ARTESP)"] --> DB[("PostgreSQL 16 +<br/>PostGIS + pgRouting")]
    RE --> DB
    EE --> DB
```

| Camada | Tecnologias comprovadas no código |
| --- | --- |
| **Backend & API** | Python 3.11+, FastAPI, Pydantic v2, `pydantic-settings`, Uvicorn, `asyncpg` |
| **Banco & Geoprocessamento** | PostgreSQL, PostGIS (`ST_DWithin`, `ST_Transform`, `ST_AsGeoJSON`), pgRouting (`pgr_dijkstra`, `pgr_dijkstraCost`) |
| **Segurança & Governança** | RBAC (`ADMIN`, `OPERATOR`, `VIEWER`), isolamento multi-tenant, cabeçalhos OWASP, Fernet (`cryptography`), validação de URL anti-SSRF |
| **Frontend Operacional** | HTML/CSS/JavaScript modular (`api/static/`) e painel interativo em `/static/b2b.html` |
| **Infraestrutura & Qualidade** | Docker, Docker Compose (`compose.demo.yml`, `compose.homolog.yml`, `compose.e2e.yml`), pytest, Playwright, GitHub Actions |

---

## Funcionalidades Implementadas

- **Motor de roteamento resiliente (`RoutingEngine`):** cálculo de rota padrão e alternativa segura considerando vulnerabilidade viária (IVI), restrições de pontes/viadutos, limites geométricos da malha e alertas operacionais confirmados ou incertos.
- **Corredor regional e malha urbana:** referência intermunicipal no eixo Araraquara ↔ São Paulo (SP-310 / SP-330 / SP-348, com tarifas conferidas por categoria de eixos e dossiê de backtest ARTESP) e malha urbana indexada na Zona Leste de São Paulo.
- **Gestão operacional B2B:** CRUD de veículos com dimensões e custos operacionais, importação de manifesto CSV com validação de esquema e proteção contra formula injection, planejamento D-1, painel de central de frota e registro auditável de decisões do gestor.
- **Coleta meteorológica e dados públicos:** ingestão e workers para Open-Meteo, boletins CGE/SAISP, preços semanais de combustível (ANP) e restrições rodoviárias (DER/ARTESP).
- **Multi-tenancy, planos e observabilidade:** segregação por `tenant_id`, cotas transacionais por plano, métricas de latência/erro por endpoint e empresa, e rate limiting por tenant.

---

## Autoria Colaborativa e Contribuições

O SPRain é um projeto **colaborativo** desenvolvido por três colaboradores (evidenciado no histórico Git do repositório):

- **[Leonardo Damaceno (`yanpefnsc` / `yanpe`)](https://github.com/yanpefnsc)** — Arquitetura central do backend FastAPI (`api/app/`), modelagem e migrações SQL/PostGIS/pgRouting (`db/ci/`), motor de roteamento e integração de telemetria de chuva (`scripts/worker_chuva.py`, `scripts/coletar_chuva_cge.py`), redundância meteorológica multicamadas, integração de tarifas ARTESP e dossiê de backtest, importação de manifesto CSV, webhooks ativos com HMAC/Fernet, Docker Compose e pipeline de CI.
- **[Hyak00](https://github.com/Hyak00)** — Observabilidade operacional e métricas por empresa/endpoint, cotas transacionais e gestão de planos, ambiente isolado de homologação (`compose.homolog.yml`), sincronização de dados públicos (`scripts/sincronizar_dados_publicos.py`), backup/restauração PostGIS (`scripts/postgres_backup.py`), auditoria de cobertura do piloto e testes de carga.
- **[SrPoggers (`YoshiroD`)](https://github.com/YoshiroD)** — Interface web operacional (`api/static/`), fluxo guiado do painel, onboarding, comparação de custos e resultados de viagem, integração de restrições oficiais do DER e tarifas conferidas (`scripts/aplicar_restricoes_der.py`), além dos testes de interface/DOM e Playwright E2E.

---

## Como Executar Localmente (Demonstração Isolada)

Pré-requisitos: **Git**, **Docker** com **Compose v2**, **Python 3.11+** (para scripts locais) e **Node.js 22+** (opcional, para testes de interface).

1. Suba o ambiente de demonstração isolado (banco, volume e rede dedicados, sem afetar bases operacionais):

```bash
docker compose -f compose.demo.yml up -d --build --wait
python scripts/preparar_demonstracao.py
python scripts/verificar_portal.py
```

2. Acesse a demonstração e a documentação interativa:
   - **Painel Web B2B:** `http://127.0.0.1:18000/static/b2b.html` (utilize os botões de acesso rápido de demonstração da aba **Demonstração**)
   - **Documentação OpenAPI (Swagger):** `http://127.0.0.1:18000/docs`

> Para o ambiente operacional padrão (`docker compose up --build -d`), provisione previamente as variáveis em `.env` com base em [`.env.example`](.env.example). Nunca utilize chaves de demonstração em `ENVIRONMENT=production`.

---

## Como Executar os Testes

### Testes unitários e de contrato (sem banco em execução)

```bash
pip install -r requirements-dev.txt
python -m pytest api/tests/test_prod_config.py api/tests/test_webhook_envio.py api/tests/test_regressions_unit.py -v
```

### Suíte completa isolada (API + PostGIS + DOM + E2E)

A suíte completa (conforme [`.github/workflows/sprain_ci.yml`](.github/workflows/sprain_ci.yml)) requer um PostgreSQL/PostGIS descartável inicializado com os scripts de `db/ci/*.sql`:

```bash
docker compose -f compose.e2e.yml up -d --build --wait
docker compose -f compose.e2e.yml exec -T api python /app/scripts/seed_testes_painel.py
npm test
npm run test:e2e
```

> **Aviso:** não execute a suíte completa contra um banco operacional em uso, pois testes de integração criam e alteram registros de teste.

---

## Limitações Atuais

- **Não homologado para produção:** conforme registrado em [`docs/runbook-operacao.md`](docs/runbook-operacao.md) e [`docs/diagnostico-pessoa2.md`](docs/diagnostico-pessoa2.md), pendências de aceite operacional (RPO/RTO, validação externa em máquina independente e rotação gerenciada de segredos) ainda precisam ser concluídas antes de uso produtivo.
- **Testes de manifesto dependentes de relógio no CI:** 6 cenários em [`api/tests/test_importacao_manifesto_api.py`](api/tests/test_importacao_manifesto_api.py) utilizam datas fixas (`21/10/2026`) que expiram em relação ao relógio atual e fazem o workflow falhar até a revisão/aprovação do [PR #108](https://github.com/yanpefnsc/sprain/pull/108) (autoria de `Hyak00`).
- **Dados de demonstração e cobertura geográfica parcial:** dados do CI e do modo demo são sintéticos ou referências históricas específicas; a malha urbana cobre principalmente a Zona Leste de São Paulo e o corredor regional cobre o eixo Araraquara ↔ São Paulo.
- **Estimativas financeiras e meteorológicas:** custos de desvio dependem das premissas informadas e tarifas conferidas disponíveis; leituras climáticas em pontos de referência não substituem validação em campo das condições da pista.

---

## Documentação Complementar

- [Instalação e demonstração isolada](docs/instalacao-demonstracao.md) · [Demonstração comercial (3.4)](docs/demonstracao-isolada.md)
- [Instalação e suítes API, DOM e Chromium](docs/testes-e-instalacao.md)
- [Contratos do painel e Swagger](docs/api-painel.md) · [Diagnóstico técnico](docs/diagnostico-pessoa2.md)
- [Arquitetura, fontes e frequência efetiva](docs/arquitetura-e-fontes.md)
- [Backup e restauração PostGIS](docs/backup-restauracao-postgis.md) · [Runbook de operação](docs/runbook-operacao.md)
- [Administração na interface](docs/administracao-interface.md) · [Painel operacional interno](docs/painel-operacional-interno.md)
- [Guia de caminhões e infraestrutura](docs/integracao-caminhoes.md) · [Dados e custos automáticos](docs/integracao-dados-viagem.md)
