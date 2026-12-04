CHECKLIST DE LANCAMENTO - SPRAIN B2B (CONTROLES TECNICOS IMPLEMENTADOS)
========================================================================
Nota: Este checklist registra controles de engenharia implementados e cobertos
por testes automatizados no CI. Nao equivale a homologacao de producao; veja
docs/runbook-operacao.md e docs/diagnostico-pessoa2.md para pendencias operacionais.

SEGURANCA E PRODUCAO
--------------------
[X] Validacao de configuracao de producao recusa senhas padrao e chaves de demonstracao.
[X] Isolamento multi-tenant validado por tenant_id extraido da credencial autenticada.
[X] Protecao contra SSRF ativa em webhooks e despacho de alertas corporativos.
[X] Cabecalhos de seguranca OWASP presentes em todas as respostas HTTP.
[ ] Aceite formal de infraestrutura produtiva, RPO/RTO e rotacao externa de segredos.

DADOS E GEOPROCESSAMENTO
-------------------------
[X] Importacao idempotente validada com armazenamento de hash SHA-256 e resumos em JSONB.
[X] Interpolacao e referenciamento linear ancorados sobre a malha viaria PostGIS e pgRouting.
[X] Servico de meteorologia com protecao contra dados desatualizados (tolerancia por frequencia).
[X] Sistema de confianca de alertas com categorias, id unico e expiracao automatica.

MOTOR DE ROTAS E LOGISTICA
---------------------------
[X] Roteamento sensivel a restricoes fisicas de caminhoes (altura, largura, peso e eixos).
[X] Aplicacao de penalidades e bloqueios com base no status e confianca dos alertas.
[X] Cliente de transito isolado com cache por TTL e metricas de volume de consultas.
[X] Endpoints de indicadores de qualidade e cenarios historicos de demonstracao prontos.
