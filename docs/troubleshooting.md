# Troubleshooting seguro

Comece com comandos que não exibem `.env` nem configuração Compose resolvida:

```bash
docker compose ps
docker compose config --quiet
curl -fsS http://localhost:8000/health
docker compose exec -T api alembic current
docker compose logs --tail=100 api postgres n8n
```

Logs são para diagnóstico: não cole logs completos em público. Mensagens sintéticas não substituem cuidado com dados exibidos pelo n8n.

| Sintoma | Diagnóstico/ação segura |
|---|---|
| Docker indisponível | Confira `docker version` e `docker compose version`; inicie o serviço Docker. Repita `docker compose ps`. Não use `docker system prune` para tentar reparar. |
| Conflito de portas 8000/5678 | Veja apenas sockets e processos locais com `ss -ltnp '( sport = :8000 or sport = :5678 )'`. Encerre o processo que você reconhece ou altere os mapeamentos locais de porta com cuidado; não exponha os serviços em `0.0.0.0` sem proteção. PostgreSQL não publica porta por padrão. |
| PostgreSQL indisponível | Confira `docker compose ps` e `docker compose logs --tail=100 postgres`. A API espera `pg_isready`; confirme `DATABASE_NAME`, usuário e senha localmente sem imprimir o `.env`. Não remova `postgres_data`. |
| Falha de migração | `docker compose exec -T api alembic current` e logs limitados da API. Compare `alembic heads` com a revisão atual. Não use downgrade, `create_all`, nem apague tabelas/volume como correção. |
| Credenciais de ambiente ausentes | O `docker compose config --quiet` retorna erro com o nome da variável obrigatória, sem exibir valores. Edite o `.env` local e reinicie só o serviço necessário. Não faça `cat .env`, `env`, `docker inspect` ou `docker compose config` sem `--quiet`. |
| Hash Argon2id malformado | Gere um novo pelo comando `docker compose run --rm --no-deps api python -m app.core.passwords`. Copie somente o hash em `SMARTDESK_OPERATOR_PASSWORD_HASH` entre aspas simples. Não compartilhe senha ou hash. |
| `$` interpolado pelo Compose | Hash deve ficar entre aspas simples no `.env`: `SMARTDESK_OPERATOR_PASSWORD_HASH='$argon2id$...'`. O exemplo é ilustrativo; não copie como credencial. |
| HTTP 400/422 | Confira JSON, campos e limites. Webhook Code valida formato; REST FastAPI retorna 422 de schema. Mensagens úteis são genéricas para não expor detalhes sensíveis. |
| HTTP 401 | Na REST, confira se credencial n8n → API usa header `X-API-Key` e valor igual a `N8N_API_KEY`. Login do operador com usuário/senha incorretos também retorna 401. Não use `GEMINI_API_KEY` para nenhum desses acessos. |
| HTTP 403 | No painel, token CSRF ausente/inválido: recarregue a página e faça login de novo. No Webhook, confirme a credencial Header Auth de entrada `X-SmartDesk-Webhook-Key`, separada da API. |
| HTTP 409 | A chave de idempotência já foi usada com outro conteúdo, ou transição de status não é permitida. Para replay, use a mesma chave e os mesmos campos; para uma nova operação, gere nova chave. |
| HTTP 429 | Limite de login local ou rate limit Gemini. Espere; não faça loop de retries nem troque de modelo automaticamente. Nenhum fallback está implementado. |
| HTTP 503 | Pode indicar API/DB, Gemini, webhook ou configuração faltante. Leia `error.code`; `/health` verifica PostgreSQL, mas apenas diz se a chave Gemini está configurada, não testa o provedor. |
| HTTP 504 | Timeout Gemini/DB/webhook. Resultado da criação pode ser desconhecido. Consulte tickets e, se precisar repetir, use o mesmo payload e `Idempotency-Key`. Timeout não prova que nada foi gravado. |
| Webhook não publicado | Test endpoint requer modo “Listen for test event”. Produção exige workflow ativo/publicado e usa `/webhook/smartdesk-ai`. |
| Credenciais n8n não associadas | No Webhook selecione Header Auth `X-SmartDesk-Webhook-Key`; no HTTP Request selecione Generic Credential Type / HTTP Header Auth `X-API-Key`. Os valores devem corresponder aos dois segredos diferentes do `.env`. Não exporte credenciais. |
| Gemini timeout | Confirme modelo/configuração sem imprimir chave; mantenha `GEMINI_TIMEOUT_SECONDS=60`. Verifique logs de status/duração. Não altere timeout ou modelo sem nova aprovação e não rode avaliação paga para diagnóstico. |
| Sessão expirada | Login novamente. Restart API limpa sessões e limitador em memória; reinício não deve apagar tickets. |

Erros da API usam `{ "error": { "code": "...", "message": "..." } }`. O n8n separa erro HTTP estruturado da FastAPI de erro de conexão/transporte.
