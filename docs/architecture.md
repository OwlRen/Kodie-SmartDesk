# Arquitetura e decisões técnicas

## Visão geral

O SmartDesk AI separa interface administrativa, automação, REST de integração, classificação Gemini e persistência relacional. Navegador não recebe chaves técnicas. O n8n não acessa o PostgreSQL. A sugestão Gemini é um rascunho interno para revisão humana, nunca uma mensagem enviada ao cliente.

```mermaid
flowchart LR
  Browser[Navegador] -->|HTTPS em instalação publicada / HTTP local na demo| Web[FastAPI Web: sessão e CSRF]
  Web -->|Novo atendimento: X-SmartDesk-Webhook-Key + Idempotency-Key| Hook[n8n Webhook]
  Hook -->|HTTP Header Auth: X-API-Key| REST[FastAPI REST]
  REST -->|google-genai 2.34.0: generate_content JSON schema| Gemini[gemini-3.5-flash-lite]
  REST -->|SQLAlchemy + Psycopg 3| PG[(PostgreSQL 18.7)]
  Web -->|Consultas e status via serviços/repos existentes| PG
  PG --> Web
  Gemini --> REST
  REST --> Hook
  Hook -->|Switch / destino lógico e resposta HTTP| Web
```

O último retorno de `n8n` à camada web acontece na criação; depois a interface lê os dados persistidos por serviços da FastAPI. O destino do Switch indica departamento e não dispara notificação externa.

## Fluxo de criação

```mermaid
sequenceDiagram
  actor Operador
  participant Browser as Navegador
  participant Web as FastAPI Web
  participant N8N as n8n 3.4.2
  participant API as FastAPI REST
  participant Gemini as Gemini Flash-Lite
  participant PG as PostgreSQL
  Operador->>Browser: Envia formulário sintético
  Browser->>Web: POST /dashboard/api/tickets + sessão/CSRF/operação
  Web->>N8N: POST /webhook/smartdesk-ai + segredo de webhook + Idempotency-Key
  N8N->>N8N: Valida entrada e normaliza a chave
  N8N->>API: POST /api/v1/tickets/analyze + X-API-Key + mesma chave
  API->>PG: Busca chave idempotente
  alt chave existente e conteúdo igual
    PG-->>API: Ticket já gravado
  else chave ausente no banco
    API->>Gemini: Mensagem não confiável + prompt V3 + schema JSON
    Gemini-->>API: Saída estruturada
    API->>API: Valida TicketAnalysis com Pydantic
    API->>PG: Transação: ticket + ticket_created + analysis_completed
    PG-->>API: Commit
  end
  API-->>N8N: Ticket/error estruturado
  N8N->>N8N: Trata status, Switch por departamento (sem notificação)
  N8N-->>Web: HTTP final
  Web-->>Browser: Classificação para revisão do operador
```

## Fluxo de autenticação web

```mermaid
sequenceDiagram
  actor Operador
  participant Browser as Navegador
  participant Web as FastAPI Web
  Operador->>Browser: Abre /login
  Browser->>Web: GET /login
  Web-->>Browser: Form + cookie de sessão opaca + CSRF
  Operador->>Browser: Envia usuário e senha
  Browser->>Web: POST /login + CSRF
  Web->>Web: Compara usuário e verifica hash Argon2id
  Web->>Web: Troca sessão e emite cookie HttpOnly
  Web-->>Browser: Redirect 303 para /dashboard
  Browser->>Web: Rotas HTML/JSON com cookie
  Web->>Web: Valida sessão; mutações também validam CSRF
```

O estado de sessão e tentativas de login fica em memória de um processo; reiniciar a API invalida sessões. O painel configura um operador. O limite de login (cinco falhas em 15 minutos por endereço) também é local ao processo. Cookies são HttpOnly/SameSite=Lax e Secure em HTTPS ou configuração. O navegador não recebe `X-API-Key`, `X-SmartDesk-Webhook-Key`, `GEMINI_API_KEY`, senha/hash ou `DATABASE_PASSWORD`.

## Consulta e mudança de status

```mermaid
flowchart LR
  Browser[Navegador autenticado] -->|GET dashboard/lista/detalhe/events| Web[Rotas web e JSON protegidas]
  Web --> Ops[TicketOperations / TicketService]
  Ops --> Repo[SQLAlchemy Repositories]
  Repo --> PG[(PostgreSQL)]
  Browser -->|PATCH status + cookie + CSRF| Web
  Web --> Ops
  Ops -->|Transação curta + SELECT FOR UPDATE| PG
  PG -->|ticket atualizado + status_changed + ticket_updated| Ops
  Ops --> Web
```

Consultas e atualização de status do navegador usam os serviços/repositórios existentes e PostgreSQL diretamente pelo backend. Não passam por n8n nem fazem nova chamada Gemini. As rotas REST `/api/v1/tickets...` são para integração externa protegida por `X-API-Key`.

## Idempotência

```mermaid
sequenceDiagram
  participant Caller as Cliente/n8n
  participant API as FastAPI
  participant PG as PostgreSQL
  participant Gemini
  Caller->>API: POST análise + Idempotency-Key K + conteúdo A
  API->>PG: SELECT por K
  alt K já existe e payload coincide
    PG-->>API: ticket existente
    API-->>Caller: mesmo UUID (sem nova análise)
  else K não existe
    API->>Gemini: analisar A
    Gemini-->>API: análise estruturada
    API->>PG: INSERT ticket + eventos, UNIQUE(K)
    PG-->>API: commit
    API-->>Caller: ticket criado
  end
  Caller->>API: replay sequencial K + A
  API-->>Caller: mesmo ticket
  Caller->>API: replay K + conteúdo diferente B
  API-->>Caller: HTTP 409
```

O workflow lê a chave em precedência: cabeçalho `Idempotency-Key`, `body.idempotency_key`, `body.event_id`. Ela é obrigatória nesse webhook e é encaminhada sem troca para a FastAPI. Na API REST é opcional; quando omitida, a API gera uma chave interna que o chamador não conhece. A constraint UNIQUE do PostgreSQL evita duplicação persistida. Duas chamadas simultâneas podem chamar Gemini antes que ambas tentem inserir; não se promete exclusão mútua no provedor nem execução exatamente uma vez.

## Modelo relacional

```mermaid
erDiagram
  TICKETS ||--o{ EVENTS : possui
  TICKETS {
    uuid id PK
    varchar customer_name
    varchar customer_email
    varchar original_message
    enum category
    enum priority
    enum department
    varchar summary
    varchar suggested_reply
    enum status
    timestamptz created_at
    timestamptz updated_at
    varchar idempotency_key UK
  }
  EVENTS {
    uuid event_id PK
    uuid ticket_id FK
    varchar event_type
    varchar previous_value
    varchar new_value
    varchar description
    timestamptz created_at
    varchar actor
  }
```

O schema é versionado por Alembic; migrações são aplicadas no start da API (`alembic upgrade head`). Criação persiste ticket e eventos `ticket_created`/`analysis_completed` numa transação. Alteração de estado e eventos `status_changed`/`ticket_updated` também são atômicos. FK usa `ON DELETE RESTRICT`; não há rota de exclusão. PostgreSQL é a persistência exclusiva nesta versão; dados da planilha antiga não foram importados.

## Tratamento de falhas externas

```mermaid
flowchart TD
  Start[API recebe solicitação] --> DB{Consulta PostgreSQL idempotente}
  DB -->|indisponível/timeout| DBErr[Erro 503/504 estruturado]
  DB -->|chave existente, payload igual| Existing[Retorna ticket existente]
  DB -->|sem chave existente| AI[Gemini: uma tentativa, timeout configurado 60s]
  AI -->|HTTP 429| Rate[Erro gemini_rate_limited / HTTP 503]
  AI -->|HTTP 408/504 ou timeout local| Timeout[Erro gemini_timeout / HTTP 504]
  AI -->|HTTP 5xx / rede| Unavailable[Erro gemini_unavailable / HTTP 503]
  AI -->|auth, rejeição, JSON/schema inválido| Rejected[Erro tipado HTTP 502]
  AI -->|resposta validada| Save[Transação PostgreSQL: ticket + eventos]
  Save -->|erro de gravação| DBErr
  Save -->|commit| Done[HTTP 201]
```

O SDK está fixado em `google-genai==2.34.0`, usa `generate_content`, `response_json_schema`, `TicketAnalysis`, `ThinkingLevel.LOW` e `GEMINI_TIMEOUT_SECONDS=60`. Não existe fallback automático. Timeout externo pode deixar o chamador sem saber se houve commit; use a mesma chave ao repetir. O node HTTP Request no n8n tem 120 s; a camada web tem timeout configurável de 105 s. O endpoint `/health` consulta PostgreSQL e informa somente se a chave Gemini está configurada, não se o Gemini está disponível.

## Componentes e volumes Docker

- `api`: Python 3.12, usuário não root `app`, sem mount do `.env`; recebe variáveis do Compose e código selecionado pelo Dockerfile.
- `postgres`: PostgreSQL `18.7`, healthcheck `pg_isready`, named volume `postgres_data`, sem porta publicada.
- `n8n`: `n8nio/n8n:3.4.2`, named volume `n8n_data`, healthcheck `/healthz`.
- Rede privada Compose `smartdesk`; serviço usa DNS interno `api`, `postgres`, `n8n`. Portas API 8000 e editor n8n 5678 são bind em `127.0.0.1`.
- Serviços reiniciam com `unless-stopped`; o perfil `test` usa PostgreSQL separado em tmpfs sem porta nem volume persistente.

Veja procedimentos reprodutíveis em [installation.md](installation.md), [n8n-setup.md](n8n-setup.md), [api-reference.md](api-reference.md) e [troubleshooting.md](troubleshooting.md).

## Gemini, prompt ativo e revisão humana

O prompt ativo é a V3 em `app/prompts/classification.txt`, cujo hash coincide com `app/prompts/classification_v3.txt`. A V2 exata foi preservada em `tests/fixtures/classification_prompt_v2.txt`, e a V1 em `tests/fixtures/classification_prompt_baseline.txt`. Resultados V1/V2/V3 e a decisão de adoção estão em `docs/evaluation/`; não se deve tratar 15 respostas válidas como garantia de estabilidade futura. A instrução anti-injection é uma defesa de prompt, não uma proteção absoluta.

O resumo deve manter fatos enviados; sugestões são para revisão humana e podem ser genéricas ou conter erro. A interface não envia a resposta ao cliente. A análise de qualidade V3 foi feita em amostra pequena e não teve revisão humana independente.
