# Registro de decisão — adoção da V3

**Decisão:** adotar V3 como prompt definitivo do SmartDesk AI, aprovada explicitamente em 03/12/2026 para a entrega do desafio KODIE. Esta decisão posterior da proprietária do projeto prevalece sobre a recomendação original de manter a V2; não altera os resultados históricos nem redefine rótulos.

## Base da decisão

- V3: 11/16 classificações integrais aceitáveis no conjunto histórico, frente a V2 9/16 (diferença de +2 casos, 12,5 pontos percentuais). As metas históricas por campo ainda não foram todas atingidas.
- Recorte comum de dez casos válidos nas três versões: V3 8/10 integral, V2 7/10, V1 5/10; departamento V3 10/10, V2 9/10.
- Zero promessas futuras e zero solicitações de dados sensíveis nas respostas V3 válidas; duas promessas foram observadas em V2.
- V3 consumiu em média 509 tokens de entrada por resposta válida contra ~824 em V2; latência média observada foi 2.733 ms vs 5.672 ms. Esses dados são descritivos, não demonstram causalidade nem garantia futura.
- As 20 tentativas V3 incluem três HTTP 429 e dois HTTP 503; no conjunto histórico, sucesso foi 13/16 vs 14/16 da V2. Os erros são falhas observadas do provedor, sem causalidade atribuída ao prompt.

A amostra é pequena, os quatro holdouts tiveram apenas duas respostas, não houve revisão humana independente, e houve um resumo holdout interpretativo. Classificações ainda podem estar erradas e sugestões genéricas; a adoção não significa que todas as metas tenham sido atendidas nem representa proteção absoluta contra prompt injection.

## Ativação e integridade

- Prompt ativo: `app/prompts/classification.txt`.
- Candidata avaliada preservada: `app/prompts/classification_v3.txt`.
- SHA-256 de ambos: `913ae9c92a3e6b3824e6ff24ef280115940183cc3255395d8b57ac06eb8d2f39`.
- V2 preservada em `tests/fixtures/classification_prompt_v2.txt` (SHA-256 `ccf8980a7f79efd3d16082181b612a2b0ee86f4653451651c26d7fb0a341662e`).
- V1 preservada em `tests/fixtures/classification_prompt_baseline.txt` (SHA-256 `d5c4f618f4c65b0526e75286d399f6f20421d408e0baf36b054d229587f452c8`).
- V1/V2/V3, fixtures, respostas e resultados brutos não foram reescritos para a ativação.

O modelo continua `gemini-3.5-flash-lite`; `google-genai==2.34.0`, `generate_content`, schema, `ThinkingLevel.LOW`, timeout Gemini 60 s, timeout n8n 120 s e banco permanecem conforme a aprovação anterior. Nenhuma nova chamada paga foi feita para ativar ou testar o prompt.

## Validação da ativação (03/12/2026)

- A imagem `api` foi reconstruída e somente esse serviço foi recriado; a V3 ativa e candidata tiveram SHA-256 `913ae9c92a3e6b3824e6ff24ef280115940183cc3255395d8b57ac06eb8d2f39` e o runtime reportou `active_matches_v3=true`.
- Dentro do container: `gemini-3.5-flash-lite`, `google-genai==2.34.0`, timeout 60.0 s, UID 1000, sem `/app/.env` ou `/app/docs`.
- `GET /health`: API e PostgreSQL `ok`; Gemini `configured` (configuração presente, não teste de disponibilidade). Login GET HTTP 200; rota REST sem `X-API-Key` HTTP 401.
- PostgreSQL permaneceu em Alembic `20261202_0001 (head)`; contagens antes/depois da recriação permaneceram 6 tickets e 16 eventos.
- n8n e PostgreSQL permaneceram saudáveis; n8n reportou versão `3.4.2`. O export do workflow não teve diff.
- Suíte completa após ativação: 89 testes passaram em 8,29 s no PostgreSQL de testes isolado. Não houve nova chamada Gemini para essa validação.
- A instalação limpa temporária, com Gemini não configurado, aplicou a migração, respondeu health e testou login/dashboard; iniciou n8n 3.4.2. Os volumes/env/imagem exclusivos dessa validação foram removidos após confirmar seus nomes e labels. Nenhum ticket foi criado nessa instalação.

## Como restaurar a V2

Restaurar localmente o conteúdo V2 arquivado e recriar apenas a API. O comando preserva banco e volumes. O restart invalida sessões web em memória:

```bash
cp tests/fixtures/classification_prompt_v2.txt app/prompts/classification.txt
sha256sum app/prompts/classification.txt tests/fixtures/classification_prompt_v2.txt
docker compose up -d --build --no-deps api
curl -fsS http://localhost:8000/health
```

Depois de confirmar que os hashes coincidem, o serviço carregou a V2 restaurada. Restaurar V2 não apaga nem altera tickets/eventos. Não execute chamadas Gemini como teste de restauração; testes automatizados usam mocks.
