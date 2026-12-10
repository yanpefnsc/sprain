# SPRain

Backend em Python para apoio à decisão logística: compara a rota planejada com um desvio seguro durante chuvas fortes, usando dados geográficos e meteorológicos.

![CI](https://github.com/yanpefnsc/sprain/actions/workflows/sprain_ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/status-MVP%20n%C3%A3o%20homologado-lightgrey)

## Problema

Chuvas severas e alagamentos causam interdições e desvios não planejados. O SPRain combina previsão de chuva, risco de alagamento da via, restrições físicas do caminhão e pedágios para recomendar manter a rota ou desviar.

## Funcionalidades

- **Roteamento:** rota padrão e alternativa sobre malha viária em PostGIS/pgRouting (`pgr_dijkstra`), considerando vulnerabilidade da via e restrições de pontes e viadutos.
- **Dados climáticos e públicos:** coleta de Open-Meteo e boletins CGE/SAISP, além de combustível (ANP) e restrições/tarifas (DER, ARTESP).
- **Gestão operacional:** cadastro de veículos, importação de manifesto CSV com validação, comparação de custos e registro de decisões.
- **API REST:** FastAPI com documentação OpenAPI (`/docs`), autenticação por `X-API-Key`, perfis de acesso (RBAC), isolamento por empresa e rate limiting.
- **Webhooks:** envio assinado com HMAC-SHA256, segredos cifrados com Fernet e validação anti-SSRF.
- **Painel web:** interface HTML/JavaScript para alertas, rotas e relatórios.

```mermaid
flowchart LR
    UI[Painel web] --> API[API FastAPI]
    API --> RE[Motor de roteamento]
    API --> WH[Webhooks]
    WK[Coletores de dados] --> DB[(PostgreSQL + PostGIS + pgRouting)]
    RE --> DB
    API --> DB
```

## Tecnologias

Python · FastAPI · Pydantic · asyncpg · PostgreSQL · PostGIS · pgRouting · Docker Compose · pytest · Playwright · GitHub Actions · JavaScript

## Como executar

Requer Git, Docker com Compose v2 e Python 3.11+. O ambiente de demonstração usa banco e rede isolados, com dados sintéticos e históricos.

```bash
git clone https://github.com/yanpefnsc/sprain.git
cd sprain
docker compose -f compose.demo.yml up -d --build --wait
python scripts/preparar_demonstracao.py
```

- Painel: http://127.0.0.1:18000/static/b2b.html
- API (Swagger): http://127.0.0.1:18000/docs

Para o ambiente padrão, configure o `.env` a partir de [`.env.example`](.env.example).

## Testes

Testes unitários, sem banco em execução:

```bash
pip install -r requirements-dev.txt python-multipart tzdata
python -m pytest api/tests/test_prod_config.py api/tests/test_webhook_envio.py api/tests/test_regressions_unit.py -v
```

A suíte completa (API com PostGIS, interface e E2E) roda no [GitHub Actions](.github/workflows/sprain_ci.yml). Instruções locais em [docs/testes-e-instalacao.md](docs/testes-e-instalacao.md).

## Limitações

- **Não homologado para produção:** pendências de aceite operacional em [docs/runbook-operacao.md](docs/runbook-operacao.md).
- **Cobertura geográfica parcial:** malha urbana na Zona Leste de São Paulo e corredor Araraquara ↔ São Paulo.
- **Estimativas:** custos e leituras climáticas dependem de premissas e não substituem a validação em campo.

## Documentação

[Visão geral detalhada](docs/VISAO_GERAL_DETALHADA.md) · [Arquitetura e fontes](docs/arquitetura-e-fontes.md) · [API do painel](docs/api-painel.md) · [Instalação da demonstração](docs/instalacao-demonstracao.md)

## Autoria

Projeto colaborativo, conforme o histórico Git:

- [Leonardo Damaceno](https://github.com/yanpefnsc): arquitetura do backend FastAPI, modelagem SQL/PostGIS, motor de roteamento, coleta meteorológica, importação de manifesto, webhooks, Docker e CI.
- [Hyak00](https://github.com/Hyak00): observabilidade, cotas e planos, homologação, backup PostGIS e sincronização de dados públicos.
- [SrPoggers](https://github.com/YoshiroD): painel web, fluxo guiado, restrições oficiais do DER e testes de interface e E2E.
