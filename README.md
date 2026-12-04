# SmartDesk AI

Sistema de triagem assistida por IA para mensagens de atendimento. A API classifica dúvidas, solicitações e reclamações, sugere prioridade e departamento, resume a mensagem e guarda o ticket e seu histórico no PostgreSQL. O n8n orquestra o fluxo; as respostas sugeridas são sempre revisadas por uma pessoa e nunca são enviadas automaticamente.

## Problema e solução

Pequenas equipes recebem mensagens por canais diferentes e precisam identificar manualmente o assunto e encaminhar cada atendimento. O SmartDesk AI padroniza essa triagem com classificação estruturada e um fluxo reproduzível. A pessoa responsável mantém a decisão final sobre cada atendimento.

## Funcionalidades

- Análise de mensagens com Gemini e saída JSON validada por Pydantic.
- Categorias: `duvida`, `reclamacao`, `solicitacao`, `elogio`, `outro`.
- Prioridades: `baixa`, `media`, `alta`, `critica`.
- Departamentos: `financeiro`, `logistica`, `suporte`, `comercial`, `atendimento`, `outro`.
- Resumo e rascunho de resposta para revisão humana.
- Persistência PostgreSQL de tickets e eventos; consulta, filtros, paginação e mudança de status.
- Interface administrativa protegida por sessão, CSRF e operador único.
- Chaves de idempotência em novas solicitações e fluxo n8n exportável.

O Switch do n8n faz encaminhamento lógico por departamento; não envia notificações a outras equipes. O SmartDesk não possui resposta automática a clientes nem serviço externo de notificação.

## Arquitetura e tecnologias

```mermaid
flowchart LR
  Browser[Navegador] --> Web[FastAPI Web protegida]
  Web -->|criação autenticada, chave webhook e idempotência| N8N[n8n 3.4.2]
  N8N -->|X-API-Key| API[FastAPI REST]
  API -->|generate_content / JSON estruturado| Gemini[Gemini Flash-Lite]
  API -->|SQLAlchemy + Psycopg| PG[(PostgreSQL 18.7)]
  Web -->|consultas e status| API
```

Python 3.12, FastAPI, Pydantic 2, `google-genai==2.34.0`, SQLAlchemy 2, Psycopg 3 assíncrono, Alembic, PostgreSQL 18.7, n8n 3.4.2, Jinja2, Docker Compose e Pytest. Veja [arquitetura detalhada](docs/architecture.md), [referência da API](docs/api-reference.md) e [guia n8n](docs/n8n-setup.md).

## Instalação rápida

Pré-requisitos: Docker Engine com Compose v2, acesso à API Gemini e credenciais configuradas manualmente no n8n.

```bash
git clone git@github.com:OwlRen/Kodie-SmartDesk.git
cd Kodie-SmartDesk
if [ ! -e .env ]; then cp .env.example .env; fi
chmod 600 .env
```

Preencha `.env` localmente; siga o [guia de instalação do zero](docs/installation.md) para gerar segredos, hash do operador e configurar as credenciais n8n. Nunca compartilhe ou versione `.env`.

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

O Compose executa migrações Alembic antes de iniciar a API. URLs locais: painel em <http://localhost:8000/login>, OpenAPI em <http://localhost:8000/docs>, n8n em <http://localhost:5678>. O endpoint de saúde é <http://localhost:8000/health>. Configure e publique o workflow antes de criar tickets pela interface.

Para parar sem excluir volumes ou dados: `docker compose stop`. **Não use `docker compose down -v` em uma instalação com dados que deseja manter.**

## Configuração de ambiente e chaves

| Variável | Finalidade |
|---|---|
| `GEMINI_API_KEY` | Credencial da Google Gemini Developer API; usada somente pela API. |
| `N8N_API_KEY` | Segredo enviado pelo n8n no cabeçalho `X-API-Key` para autenticar n8n → FastAPI REST. |
| `N8N_WEBHOOK_SECRET` | Segredo enviado pela camada web no cabeçalho `X-SmartDesk-Webhook-Key` para autenticar FastAPI Web → webhook n8n. |
| `DATABASE_PASSWORD` | Senha local do usuário PostgreSQL. |
| `SMARTDESK_OPERATOR_USERNAME` | Usuário único do painel. |
| `SMARTDESK_OPERATOR_PASSWORD_HASH` | Hash Argon2id da senha original do operador; use aspas simples no `.env`. |

As chaves n8n são distintas uma da outra e da chave Gemini. O navegador nunca recebe chaves, hashes ou conteúdo de `.env`. O modelo ativo é `gemini-3.5-flash-lite`; SDK, structured output, `ThinkingLevel.LOW` e timeouts são registrados em [configuração e arquitetura](docs/architecture.md).

## Operação

1. Configure o operador conforme [instalação](docs/installation.md).
2. Importe `n8n/smartdesk_workflow.json`, crie as duas credenciais HTTP Header Auth e associe-as aos nodes indicados em [n8n-setup](docs/n8n-setup.md).
3. Ative o workflow e confira a URL de produção `/webhook/smartdesk-ai`.
4. Entre em `http://localhost:8000/login`, crie um ticket sintético em **Novo atendimento** e revise os campos sugeridos antes de qualquer ação externa.

O endereço `/webhook-test/smartdesk-ai` funciona somente enquanto o modo de teste está escutando no editor n8n. O endereço `/webhook/smartdesk-ai` é o endpoint de produção do workflow ativo.

## API

As rotas REST de ticket exigem `X-API-Key`; criação também aceita `Idempotency-Key`. O contrato e exemplos estão em [docs/api-reference.md](docs/api-reference.md), e o OpenAPI local em `/docs`.

Exemplo **real** (cria ticket e pode consumir cota/custo Gemini; use apenas dados fictícios e uma chave nova):

```bash
curl -X POST http://localhost:8000/api/v1/tickets/analyze \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $N8N_API_KEY" \
  -H 'Idempotency-Key: demo-2026-001' \
  -d '{"customer_name":"Cliente Demonstração","customer_email":"demo@example.com","message":"Mensagem sintética: meu pedido está atrasado e gostaria de uma atualização."}'
```

O exemplo pressupõe que `N8N_API_KEY` foi carregada com segurança no shell. Não a substitua por um valor real no histórico do terminal. Chamada REST de análise, formulário de novo atendimento no painel e teste de webhook publicado chegam ao Gemini e persistem dados; mocks de teste não fazem essas chamadas.

## Testes

Configure `.env` antes de executar os serviços/testes. O perfil de integração usa outro serviço PostgreSQL efêmero em tmpfs, sem porta publicada nem volume persistente:

```bash
docker compose --profile test run --rm integration-tests
```

Os testes Gemini e webhook usam mocks; as verificações de repositório/transações usam PostgreSQL real isolado. A suíte validada na Etapa 6 executou **89 testes**. Consulte os resultados e suas limitações em [avaliação Gemini](docs/evaluation/prompt-v3-results.md).

## Idempotência, segurança e limites

Uma repetição sequencial com a mesma `Idempotency-Key` e conteúdo retorna o ticket existente; mesma chave com conteúdo diferente resulta em HTTP 409. A constraint UNIQUE do PostgreSQL impede tickets duplicados. Como Gemini é chamado antes da transação, requisições simultâneas podem efetuar mais de uma análise antes da disputa pela gravação. Sem chave enviada, a API gera uma chave interna que o chamador desconhece; o replay não é garantido.

O painel é de operador único. Sessões, operações de login e rate limit são mantidos em memória por processo e se perdem quando a API reinicia; múltiplos workers não compartilham esses dados. A disponibilidade do Gemini varia: foram observados 429 e 503. A IA pode errar classificações ou produzir resumos interpretativos. Respostas sugeridas sempre precisam de revisão humana. O projeto não tem notificações externas, benchmark representativo sob carga ou certificação WCAG integral; veja [limitações e resolução de problemas](docs/troubleshooting.md).

## Avaliação dos prompts

V1, V2 e V3, fixtures, resultados reais sanitizados, custos estimados e decisão de engenharia estão preservados em [`docs/evaluation`](docs/evaluation/prompt-adoption.md). A V3 avaliada foi ativada na API e seu hash é confirmado no registro de adoção. Resultados da amostra não representam garantia de qualidade futura nem proteção absoluta contra prompt injection.

## Estrutura principal

```text
app/api/                 API REST e autenticação X-API-Key
app/web/                 UI, sessão, CSRF e rotas web
app/services/            negócio, Gemini e persistência
app/prompts/             V3 ativa e candidatas históricas
app/models/              modelos SQLAlchemy
alembic/                 migrações versionadas
n8n/                     export do workflow
tests/                   suíte e fixtures sintéticas
docs/                    arquitetura, instalação, API, avaliação e demonstração
```

## Demonstração e entrega KODIE

Siga o [roteiro de demonstração de 5–8 minutos](docs/demo-guide.md). O enunciado KODIE está no PDF `Desafio_Tecnico_IA_e_Automacao_KODIE.pdf`; a [matriz de requisitos](docs/requirements-matrix.md) registra atendimento e evidências. O desafio pede capturas reais do canvas, execução, configuração dos nodes e resultados. Elas ainda precisam ser coletadas manualmente no n8n e salvas em `docs/screenshots/`; este trabalho não inventou capturas. A revisão visual desktop/mobile também está pendente, pois não houve navegador de validação.

O endereço Git remoto configurado localmente é `git@github.com:OwlRen/Kodie-SmartDesk.git`. Nenhum commit, push ou publicação foi feita nesta etapa.
