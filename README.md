# SmartDesk AI

API para classificar mensagens de atendimento, priorizar tickets e sugerir respostas para revisão humana. O n8n recebe o webhook e encaminha os dados à API; Gemini faz a análise; PostgreSQL armazena tickets e eventos. A primeira versão não responde automaticamente ao cliente.

## Ideia e problema escolhido

Uma pequena empresa recebe dúvidas, solicitações e reclamações e precisa identificar manualmente o assunto e o setor responsável. O SmartDesk AI automatiza a triagem e cria um histórico consultável, usando IA para classificar a mensagem.

## Solução e funcionamento

1. O webhook autenticado do n8n recebe e valida o atendimento.
2. O workflow encaminha a mensagem à FastAPI usando autenticação por X-API-Key e uma Idempotency-Key.
3. A API solicita uma classificação JSON estruturada ao Gemini e valida o resultado com Pydantic.
4. A API cria o ticket e os eventos ticket_created e analysis_completed em uma única transação PostgreSQL.
5. O n8n roteia a resposta por departamento e retorna o resultado ao chamador.

A resposta sugerida é sempre para revisão humana. Os seis destinos lógicos do workflow são configuráveis e não enviam notificações.

## Funcionalidades

- Categorias duvida, reclamacao, solicitacao, elogio e outro.
- Prioridades baixa, media, alta e critica.
- Departamentos financeiro, logistica, suporte, comercial, atendimento e outro.
- Resumo e resposta sugerida, sempre para revisão humana.
- Tickets e eventos persistidos no PostgreSQL.
- Idempotência com restrição única no banco; reuso incompatível da chave retorna HTTP 409.
- Consultas com filtros e paginação, atualização de status e histórico de eventos.
- Workflow n8n exportável e importável.

## Tecnologias

Python 3.12, FastAPI, Pydantic 2, google-genai 2.34.0, SQLAlchemy 2.0, Psycopg 3, Alembic, PostgreSQL 18, n8n 3.4.2, Docker Compose, Pytest e HTTPX.

## Persistência e consistência

PostgreSQL é o armazenamento principal e exclusivo da aplicação. O PDF do desafio KODIE requer API, IA, automação e documentação; não determina uma tecnologia de persistência. A planilha anterior não foi excluída nem importada e pode ser mantida como backup externo.

A criação do ticket e seus dois eventos iniciais, assim como cada mudança de status e seus eventos, são gravadas em transações. A chave Idempotency-Key tem restrição UNIQUE; quando omitida, a API gera uma chave interna única e a solicitação não é repetível de forma idempotente sem uma chave fornecida pelo cliente.

Em requisições simultâneas com a mesma chave, a restrição no PostgreSQL impede tickets duplicados. Como a análise Gemini acontece antes da transação, duas requisições concorrentes ainda podem executar a classificação antes de uma delas encontrar o registro vencedor. Não há coordenação de execução única do provedor de IA.

Eventos referenciam tickets com ON DELETE RESTRICT, sem exclusão em cascata. A aplicação não expõe exclusão de tickets.

## Configuração

Copie o exemplo somente se ainda não existir .env:

~~~
cp .env.example .env
~~~

Preencha no .env uma senha aleatória exclusiva para o banco. As variáveis DATABASE_* configuram conexão, pool e timeouts. A conexão é construída com sqlalchemy.URL.create, que escapa caracteres especiais da senha sem interpolação manual.

| Variável | Uso |
| --- | --- |
| GEMINI_API_KEY | Chave da API Gemini. |
| GEMINI_MODEL | Identificador configurável do modelo. |
| GEMINI_TIMEOUT_SECONDS | Timeout Gemini em segundos (padrão: 60). |
| N8N_API_KEY | Segredo compartilhado entre o n8n e as rotas protegidas da API. |
| SMARTDESK_OPERATOR_USERNAME | Usuário único autorizado a entrar no painel. Não há valor padrão. |
| SMARTDESK_OPERATOR_PASSWORD_HASH | Hash Argon2id da senha do operador; nunca coloque a senha original aqui. |
| SMARTDESK_SESSION_MAX_AGE_SECONDS | Duração fixa da sessão opaca (padrão: 3600; intervalo: 300–86400). |
| SMARTDESK_COOKIE_SECURE | Define o atributo Secure; habilite como `true` em HTTPS. HTTPS na própria requisição também o habilita. |
| N8N_WEBHOOK_URL | Webhook de produção dentro da rede Docker; padrão `http://n8n:5678/webhook/smartdesk-ai`. |
| N8N_WEBHOOK_SECRET | Valor da credencial Header Auth de entrada `X-SmartDesk-Webhook-Key`; separado de `N8N_API_KEY`. Configure manualmente o valor já existente no n8n. |
| N8N_WEBHOOK_TIMEOUT_SECONDS | Limite total da chamada da camada web (padrão: 105 s), 15 s abaixo do timeout de 120 s do n8n. |
| DATABASE_NAME, DATABASE_USER, DATABASE_PASSWORD | Banco e credenciais PostgreSQL locais. |
| DATABASE_HOST, DATABASE_PORT | Endereço/porta para execução fora do Compose; o Compose usa o serviço postgres. |
| DATABASE_POOL_SIZE, DATABASE_MAX_OVERFLOW | Limites do pool SQLAlchemy. |
| DATABASE_CONNECT_TIMEOUT_SECONDS | Limite para conexão ao PostgreSQL. |
| DATABASE_STATEMENT_TIMEOUT_SECONDS | Limite para execução de consultas. |
| DATABASE_LOCK_TIMEOUT_SECONDS | Limite para aguardar locks. |

Gere N8N_API_KEY localmente, sem compartilhar o valor:

~~~
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
~~~

Configure o mesmo segredo no credential HTTP Header Auth do n8n, no cabeçalho X-API-Key. Ele não é um token de API pública do n8n nem a chave Gemini. Nunca versione .env ou credenciais.

### Gemini

Crie uma chave no [Google AI Studio](https://aistudio.google.com/app/apikey) e informe em GEMINI_API_KEY. O modelo padrão é `gemini-3.5-flash-lite`, configurável por GEMINI_MODEL. A integração usa `google-genai==2.34.0`, `generate_content`, `response_json_schema`, validação pelo schema Pydantic `TicketAnalysis` e `ThinkingLevel.LOW`, com timeout padrão de 60 segundos. A resposta sugerida é exclusivamente para revisão humana. O estado `gemini: configured` em `/health` apenas informa que há uma chave configurada; não confirma disponibilidade do provedor.

Pendências de revisão do prompt para a Etapa 5:

- Avaliar a consistência dos critérios de prioridade.
- Refinar a distinção entre dúvida, reclamação e solicitação.
- Evitar solicitar documentos financeiros sensíveis sem necessidade.
- Evitar prometer estornos, prazos ou ações ainda não realizadas.
- Impedir respostas sugeridas de solicitar senhas, códigos de autenticação ou dados completos de cartões.

Esses itens são pendências; o prompt de classificação não foi alterado na etapa de qualificação do modelo.

## Executar com Docker Compose

Requer Docker Engine e Docker Compose v2.

~~~
docker compose config --quiet
docker compose up --build -d
docker compose ps
~~~

O Compose inicia FastAPI, PostgreSQL 18.7 e n8n 3.4.2. PostgreSQL possui volume persistente próprio, healthcheck pg_isready e não publica a porta no host. A API aguarda o healthcheck e executa alembic upgrade head antes de iniciar. O n8n preserva seu volume existente n8n_data; o banco de tickets é separado e não é usado pelo n8n.

URLs locais: API em http://localhost:8000/docs, n8n em http://localhost:5678. Para acompanhar os serviços: docker compose logs -f api postgres n8n. Parada não destrutiva: docker compose stop.

O usuário local da API também pode executar com um PostgreSQL acessível em DATABASE_HOST:

~~~
alembic upgrade head
python -m uvicorn app.main:app --reload
~~~

## Migrações

Migrações versionadas ficam em alembic/. A inicial cria enums PostgreSQL, tabelas, índices, chave única e chave estrangeira.

~~~
alembic upgrade head
alembic current
~~~

Não use create_all como substituto das migrações. Downgrade só deve ser testado no banco descartável do perfil de testes.

## API

As rotas de tickets exigem X-API-Key. A análise aceita Idempotency-Key.

| Método | Endpoint | Descrição |
| --- | --- | --- |
| GET | / | Metadados da aplicação. |
| GET | /health | Verifica a API e conectividade PostgreSQL; Gemini aparece apenas como configurado/não configurado. |
| POST | /api/v1/tickets/analyze | Classifica e persiste ticket e eventos. |
| GET | /api/v1/tickets | Lista com filtros category, priority, department, status, q, sort, limit e offset. Os novos filtros são opcionais. |
| GET | /api/v1/tickets/{id} | Consulta um ticket. |
| PATCH | /api/v1/tickets/{id}/status | Atualiza status e grava eventos atomicamente. |
| GET | /api/v1/tickets/{id}/events | Consulta o histórico em ordem cronológica. |

`department`, `q` e `sort` são filtros opcionais novos; categoria/prioridade/status/limit/offset e o formato de `TicketListResponse` permanecem compatíveis. A ordenação aceita apenas `created_at_asc` e `created_at_desc`.

Exemplo sintético (substitua o placeholder localmente):

~~~
curl -X POST http://localhost:8000/api/v1/tickets/analyze \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: SUA_CHAVE_LOCAL' \
  -H 'Idempotency-Key: qa-atendimento-001' \
  -d '{
    "customer_name": "Cliente Exemplo",
    "customer_email": "cliente@example.com",
    "message": "Mensagem sintética para validar a classificação."
  }'
~~~

Transições permitidas: novo → em_atendimento ou cancelado; em_atendimento → resolvido ou cancelado. Estados finais não podem ser reabertos pela API. Erros usam {"error":{"code":"...","message":"..."}}.

## Interface administrativa — Etapa 4

O painel Jinja2 está disponível em `/dashboard`; o login fica em `/login`. Todas as páginas e rotas JSON sob `/dashboard/api/` exigem sessão autenticada. Sem configuração de usuário e hash, o login retorna HTTP 503 e o painel permanece bloqueado; a API REST e sua autenticação `X-API-Key` continuam independentes.

Para configurar o operador:

1. Gere o hash sem exibir a senha original (após construir a imagem da API):

   ~~~
   docker compose run --rm --no-deps api python -m app.core.passwords
   ~~~

2. Defina `SMARTDESK_OPERATOR_USERNAME` e copie somente o hash impresso para `SMARTDESK_OPERATOR_PASSWORD_HASH` no `.env` existente. Não substitua nem compartilhe outras credenciais.
3. Configure `N8N_WEBHOOK_SECRET` usando o valor da credencial de entrada já vinculada no n8n. A aplicação não gera nem altera esse segredo.
4. Em HTTPS, defina `SMARTDESK_COOKIE_SECURE=true`; mantenha a URL do webhook com o endereço interno indicado abaixo.
5. Reconstrua/recrie somente a API:

   ~~~
   docker compose build api
   docker compose up -d --no-deps api
   ~~~

6. Acesse `http://localhost:8000/login` localmente e entre com o usuário/senha definidos. Se o login retornar 503, confira se username e hash estão preenchidos no ambiente da API.

Configure `N8N_WEBHOOK_SECRET` manualmente com o valor da credencial Header Auth de entrada já vinculada ao webhook do n8n, cujo cabeçalho é `X-SmartDesk-Webhook-Key`. A aplicação não cria nem altera esse segredo. Ele não é `N8N_API_KEY`: este último autentica o n8n nas chamadas à API. A URL de produção usa `http://n8n:5678/webhook/smartdesk-ai` na rede Docker. Se o segredo não estiver definido, o painel continua acessível após login, mas criação retorna HTTP 503 sem chamar o n8n.

Em HTTPS, configure `SMARTDESK_COOKIE_SECURE=true` (a requisição HTTPS também ativa Secure). Cookies são HttpOnly, SameSite=Lax, limitados ao caminho `/` e contêm somente um identificador aleatório opaco. As sessões e o limitador de login ficam em memória, expirando após uma hora por padrão; login troca o identificador, logout revoga a sessão no servidor. Reiniciar a API invalida sessões. Essa estratégia é intencional para o Compose de demonstração com um processo/worker; múltiplos workers exigiriam armazenamento compartilhado de sessões e rate limit, que não foi adicionado. Atrás de proxy, a limitação por endereço usa o cliente que a API observa; configure a confiança do proxy no servidor/rede antes de publicar, sem confiar em `X-Forwarded-For` arbitrário.

Login, logout, criação, troca de chave de operação e atualização de status validam CSRF. O login limita cinco falhas por endereço em quinze minutos. A camada web aplica CSP sem scripts/styles inline, `X-Content-Type-Options`, `X-Frame-Options`, Referrer-Policy e Permissions-Policy. Conteúdo do cliente e resposta Gemini são renderizados com escape Jinja e `textContent`. O filtro `q` é removido das linhas de access log Uvicorn. A resposta sugerida exige revisão humana e nenhum envio ao cliente é feito.

O dashboard calcula totais e agrupamentos diretamente no PostgreSQL, com consultas agregadas e apenas oito itens recentes. A listagem permite busca por nome/e-mail/mensagem/resumo, categoria, prioridade, departamento, status, data ascendente/descendente e páginas de até 100 itens. A REST `GET /api/v1/tickets` ganhou `department`, `q` e `sort` opcionais, preservando parâmetros e formato anteriores; `offset` é limitado a 1.000.000. Os parâmetros são validados e vinculados por SQLAlchemy.

A criação usa exclusivamente o webhook n8n e preserva a chave da operação após timeout/erro de comunicação para retry idempotente. O timeout total da camada web é 105 segundos; não há retry automático. Timeout significa resultado potencialmente desconhecido; a interface orienta repetir os mesmos dados com a mesma chave. Alterar dados prepara outra chave/operação. O n8n permanece com timeout de 120 s. Consultas e alterações de status reutilizam serviços/repositórios da FastAPI diretamente; status/eventos continuam atômicos e o ator vem do nome da sessão.

Rotas JSON protegidas (não publicadas no OpenAPI): `GET /dashboard/api/dashboard`, `GET /dashboard/api/tickets`, `GET /dashboard/api/tickets/{id}`, `GET /dashboard/api/tickets/{id}/events`, `PATCH /dashboard/api/tickets/{id}/status`, `POST /dashboard/api/tickets`, `POST /dashboard/api/ticket-operation`. O navegador não recebe API keys, segredo do webhook, credenciais do banco ou hash da senha.

Com o Compose ativo e as variáveis do operador configuradas, abra `http://localhost:8000/login`. Para construir e iniciar apenas a API quando PostgreSQL já estiver ativo:

~~~
docker compose build api
docker compose up -d --no-deps api
~~~

Antes de expor o painel fora do ambiente local, publique-o atrás de HTTPS e mantenha `SMARTDESK_COOKIE_SECURE=true`. As sessões e o rate limit em memória não suportam escalonamento horizontal.

## Workflow n8n

O workflow de produção já está publicado em `/webhook/smartdesk-ai`. `n8n/smartdesk_workflow.json` é o export para revisão; não é necessário reimportá-lo para a Etapa 4. A credencial de entrada `X-SmartDesk-Webhook-Key` permanece separada da credencial HTTP Header Auth que envia `X-API-Key` à FastAPI. A API da camada web chama `http://n8n:5678/webhook/smartdesk-ai` pela rede Compose; nenhum segredo fica no export ou navegador. O timeout do HTTP Request continua 120 segundos, cobrindo o limite Gemini de 60 segundos, os limites PostgreSQL e a margem operacional. A etapa não alterou nem reimportou workflow/credenciais.

## Testes

Os testes automatizados do Gemini usam mocks e não chamam o provedor. Os testes da camada de persistência usam um serviço PostgreSQL real separado, efêmero e em tmpfs, sem volume ou porta publicada. Para executar a suíte e aplicar a migração no banco descartável:

~~~
docker compose --profile test run --rm integration-tests
~~~

O comando exige .env configurado. O runner verifica APP_ENV=test e o nome do banco terminado em _test antes de limpar as tabelas. Testes do endpoint usam mocks dos serviços; casos de persistência, constraints, concorrência e timeout usam PostgreSQL real. Os testes não chamam Gemini real.

## Documentação visual

O desafio KODIE pede capturas do fluxo completo, de uma execução bem-sucedida, configurações dos nodes e resultados das etapas. Organize capturas reais com breves descrições em docs/screenshots/ depois de importar e executar o workflow. Não inclua segredos, dados reais de clientes ou cabeçalhos de autenticação.

## Estrutura

~~~
app/api/             Rotas e dependências FastAPI
app/core/            Configuração, segurança e erros
app/db/              Base declarativa, engine e sessões
app/models/          Modelos PostgreSQL
app/repositories/    Consultas SQL e gravações
app/schemas/         Contratos e validação Pydantic
app/services/        Regras de negócio e integração Gemini
app/prompts/         Prompt de classificação
alembic/             Migrações versionadas
n8n/                 Workflow exportável
tests/               Testes unitários e integração PostgreSQL
docs/                Arquitetura e capturas
~~~
