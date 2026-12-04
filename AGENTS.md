# SmartDesk AI — instruções do repositório

## Escopo

- Siga as etapas do prompt mestre aprovado pelo usuário; não avance etapas sem aprovação explícita.
- Use PostgreSQL como persistência exclusiva de tickets e eventos nesta versão.
- Use SQLAlchemy 2.x, Psycopg 3 assíncrono e migrações versionadas Alembic.
- Mantenha credenciais fora do código e do Git.
- Preserve a separação entre API, schemas, serviços, repositórios e automação n8n.
- Mantenha a criação do ticket/eventos e atualização/status-evento em transações atômicas.
- Não importe o histórico da planilha original sem aprovação explícita.

## Desenvolvimento

- Configure dependências em `requirements.txt` e execução em `.env.example`.
- Use `gemini-3.5-flash-lite` como modelo padrão; preserve `google-genai==2.34.0`, `generate_content`, `response_json_schema`, `TicketAnalysis`, `ThinkingLevel.LOW` e timeout Gemini de 60 segundos, salvo nova aprovação explícita.
- Execute verificações apropriadas à etapa atual e relate apenas resultados observados.
- Use PostgreSQL real isolado para testes de integração; não use SQLite para simular comportamentos PostgreSQL.
- Nunca coloque dados reais de clientes ou credenciais em exemplos, logs ou testes.
- Mantenha a autenticação da UI (sessão/CSRF) separada da autenticação `X-API-Key` n8n→API e do `X-SmartDesk-Webhook-Key` API web→webhook.
- O frontend só chama rotas web protegidas; nunca envie chaves, hash de senha, URL secreta ou conteúdo `.env` ao navegador.
- Reutilize serviços/repositórios SQLAlchemy existentes; status e eventos permanecem na mesma transação.
- Não registre credenciais, conteúdo de sessão nem mensagens completas ou termos de pesquisa de clientes.
- Sessões web e rate limit são em memória para uma instância/worker; documente essa limitação e não adicione Redis ou outro serviço sem aprovação.
- Criação web deve usar webhook n8n, autenticação de entrada separada e a mesma chave de idempotência em retries após resultado desconhecido.
- Não altere n8n 3.4.2, Gemini/modelo/timeouts existentes, persistência ou workflow sem aprovação explícita.

## Limitações de qualidade conhecidas

- A V3 ainda errou prioridade em atualização cadastral e cancelamento na amostra; um resumo holdout superestimou a urgência. Ver `docs/evaluation/prompt-v3-results.md`.
- Não declarar segurança geral contra prompt injection; não houve revisão humana independente.
- Não sugerir senha, código de autenticação ou número completo de cartão; respostas são sempre rascunhos para revisão humana.

## Etapa 5 — revisão executada

- Etapa 4 aprovada. A configuração manual do hash Argon2id foi corrigida localmente com aspas simples no `.env`; não alterar credenciais reais.
- Validar formato e variante Argon2id antes de autenticar; configuração web inválida deve resultar em 503 sem stack trace e sem afetar a REST.
- Refinar o prompt mantendo exatamente o contrato/enums. Avaliações reais do modelo são distintas de testes com mocks.
- Casos sintéticos versionados ficam em `tests/fixtures/classification_cases.json`; não alegar qualidade semântica comprovada sem respostas reais.
- Sessões/rate limit continuam locais ao processo; a constraint UNIQUE garante unicidade persistida, mas chamadas concorrentes podem alcançar Gemini antes da constraint.
- O smoke test ponta a ponta de 03/12/2026 criou o registro sintético `e0533a57-8f05-4671-98d4-87c9800604ef`; preservar esse dado e não excluir em validações posteriores.
- A comparação autorizada consumiu 32 chamadas. Não executar novas chamadas sem nova autorização explícita. Resultado versionado em `docs/evaluation/prompt-comparison.md` e `prompt-comparison-results.jsonl`.
- O prompt revisado reduziu pedidos de dados sensíveis, mas as metas quantitativas originais não foram alcançadas; não alegar superioridade sem qualificar os denominadores e a amostra.

## Etapa 5.1 — avaliação concluída e V3 aprovada

- V3 está ativa em `app/prompts/classification.txt`; ela deve corresponder byte a byte a `app/prompts/classification_v3.txt` (hash no registro `docs/evaluation/prompt-adoption.md`).
- V2 foi preservada em `tests/fixtures/classification_prompt_v2.txt`; V1 em `tests/fixtures/classification_prompt_baseline.txt`. Procedimento de restauração da V2 está documentado.
- Quatro holdouts estão fixados em `tests/fixtures/classification_cases_v3_holdout.json`; não altere os 16 casos ou seus resultados históricos.
- Plano, resultados e executor estão em `docs/evaluation/prompt-v3-plan.md`, `docs/evaluation/prompt-v3-results.md` e `scripts/evaluate_classification_prompt_v3.py`. As 20 chamadas autorizadas já foram realizadas; nunca execute novamente `--execute` sem nova autorização.
- A avaliação autorizada de 20 chamadas foi concluída; resultados em `docs/evaluation/prompt-v3-results.md` e JSONL sanitizado correspondente. Não declare segurança absoluta.
- A decisão aprovada e seus motivos estão registrados em `docs/evaluation/prompt-adoption.md`; não altere prompt/configuração ou invente V4 sem aprovação.
- A Etapa 6 foi autorizada; não crie novas etapas após sua conclusão sem instrução explícita.
