# Referência da API

OpenAPI interativo no ambiente local: `http://localhost:8000/docs`. Esta página documenta os endpoints implementados e seus contratos atuais; não altera o OpenAPI.

## Autenticação

`GET /`, `GET /health` e a documentação OpenAPI não exigem API key. Todas as rotas `/api/v1/tickets...` exigem `X-API-Key`, configurada como `N8N_API_KEY`. A chave não é a `GEMINI_API_KEY` e não deve ir ao navegador. As rotas `/dashboard/api/...` são internas ao painel e exigem sessão web; mutações exigem CSRF.

```http
X-API-Key: <N8N_API_KEY configurada localmente>
```

## Endpoints REST

| Método e caminho | Auth | Resposta / uso |
|---|---|---|
| `GET /` | Pública | Nome, versão e descrição. |
| `GET /health` | Pública | API, conectividade PostgreSQL e estado de configuração Gemini (não testa o provedor). |
| `POST /api/v1/tickets/analyze` | `X-API-Key`; `Idempotency-Key` recomendada | Cria/análise e responde `201 TicketResponse`. Chama Gemini e persiste o ticket e dois eventos numa transação. |
| `GET /api/v1/tickets` | `X-API-Key` | Lista tickets; filtros/paginação abaixo. |
| `GET /api/v1/tickets/{ticket_id}` | `X-API-Key` | Ticket ou 404. |
| `PATCH /api/v1/tickets/{ticket_id}/status` | `X-API-Key` | Atualiza status permitido e grava eventos na mesma transação. |
| `GET /api/v1/tickets/{ticket_id}/events` | `X-API-Key` | Eventos cronológicos ou 404 se ticket não existe. |

### Criar/analisar ticket

```http
POST /api/v1/tickets/analyze
Content-Type: application/json
X-API-Key: <valor local>
Idempotency-Key: demo-ticket-001
```

```json
{
  "customer_name": "Cliente Demonstração",
  "customer_email": "demo@example.com",
  "message": "Mensagem sintética: meu pedido está atrasado e gostaria de uma atualização."
}
```

`customer_name`: 1–120 caracteres; `customer_email`: e-mail válido; `message`: 1–5000 caracteres. `Idempotency-Key` é opcional na REST, aceita de 1 a 200 caracteres. Sem ela, a API grava um UUID interno que não é conhecido pelo cliente; reenvio sem chave pode criar outro ticket.

Resposta `201` (datas e UUID ilustrativos):

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "customer_name": "Cliente Demonstração",
  "customer_email": "demo@example.com",
  "original_message": "Mensagem sintética: meu pedido está atrasado e gostaria de uma atualização.",
  "category": "reclamacao",
  "priority": "media",
  "department": "logistica",
  "summary": "Cliente relata atraso e solicita atualização da entrega.",
  "suggested_reply": "Olá! Recebemos sua mensagem sobre a entrega. Agradecemos o contato.",
  "status": "novo",
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:00Z"
}
```

Saída do modelo varia e pode estar errada. Este exemplo não é resultado de uma chamada real. A sugestão não é enviada automaticamente.

Com uma chave ainda não usada, a primeira chamada gera a classificação. Repetição sequencial com a mesma chave e mesmos campos retorna o ticket já gravado sem nova análise. A mesma chave com conteúdo diferente retorna 409. Constraint UNIQUE do PostgreSQL evita tickets duplicados; duas requisições simultâneas podem chegar ao Gemini antes de disputar a gravação, portanto não se promete uma execução Gemini única.

### Listar, filtros, ordenação e paginação

`GET /api/v1/tickets` aceita:

| Parâmetro | Valores / limite |
|---|---|
| `category` | `duvida`, `reclamacao`, `solicitacao`, `elogio`, `outro` |
| `priority` | `baixa`, `media`, `alta`, `critica` |
| `department` | `financeiro`, `logistica`, `suporte`, `comercial`, `atendimento`, `outro` |
| `status` | `novo`, `em_atendimento`, `resolvido`, `cancelado` |
| `q` | Texto de busca, 1–200 caracteres antes do trim; compara nome, e-mail, mensagem e resumo. |
| `sort` | `created_at_desc` (padrão) ou `created_at_asc`. |
| `limit` | 1–100; padrão 20. |
| `offset` | 0–1.000.000; padrão 0. |

Exemplo: `GET /api/v1/tickets?department=logistica&status=novo&sort=created_at_desc&limit=20&offset=0`.

```json
{
  "items": [],
  "total": 0,
  "limit": 20,
  "offset": 0
}
```

### Status e eventos

`PATCH /api/v1/tickets/{uuid}/status` aceita:

```json
{"status":"em_atendimento","actor":"avaliador","description":"Revisão manual iniciada."}
```

`actor` é opcional na API (padrão `n8n`), 1–120 caracteres; `description` é opcional até 500. Transições aceitas: `novo → em_atendimento`, `novo → cancelado`, `em_atendimento → resolvido` e `em_atendimento → cancelado`. Repetir o status atual retorna o ticket sem evento novo; transição inválida resulta em 409. `GET /api/v1/tickets/{uuid}/events` responde `{"items":[...],"total":N}`. Criação gera `ticket_created` e `analysis_completed`; mudança de status gera `status_changed` e `ticket_updated` na mesma transação.

## Erros

Corpo uniforme:

```json
{"error":{"code":"invalid_api_key","message":"Chave de API ausente ou inválida."}}
```

| HTTP | Exemplos de códigos | Interpretação |
|---:|---|---|
| 422 | `validation_error` | Campos, valores ou formato inválidos. |
| 401 | `invalid_api_key` | `X-API-Key` ausente/incorreta. |
| 404 | `ticket_not_found` | UUID inexistente. |
| 409 | `idempotency_key_conflict`, `invalid_status_transition` | Chave reutilizada com dados divergentes ou transição não permitida. |
| 429 | `gemini_rate_limited` | Limite temporário do Gemini. Não faça retries agressivos; respeite a mesma chave da operação. |
| 502 | `gemini_authentication_failed`, `gemini_request_rejected`, `gemini_invalid_response` | Falha de integração, rejeição ou saída inválida. |
| 503 | `database_unavailable`, `gemini_unavailable`, `authentication_not_configured` | Serviço indisponível ou configuração faltante. |
| 504 | `gemini_timeout`, `database_timeout` | Tempo limite; resultado pode ser desconhecido. Em criação, repita com a mesma `Idempotency-Key`. |

## Rotas do painel (não publicadas no OpenAPI)

HTML: `GET /login`, `GET /dashboard`, `GET /dashboard/tickets`, `GET /dashboard/tickets/new`, `GET /dashboard/tickets/{uuid}`, `GET /dashboard/system`; logout `POST /logout`. As rotas JSON protegidas por sessão incluem `GET /dashboard/api/dashboard`, `GET /dashboard/api/tickets`, `GET /dashboard/api/tickets/{uuid}`, `GET /dashboard/api/tickets/{uuid}/events`, `POST /dashboard/api/ticket-operation`, `POST /dashboard/api/tickets` e `PATCH /dashboard/api/tickets/{uuid}/status`. Mutações exigem token CSRF da sessão. Criação web exige uma chave de operação e usa o webhook n8n; consultas e mudanças de status reutilizam os serviços PostgreSQL da aplicação.
