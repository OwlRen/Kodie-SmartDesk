# SmartDesk AI

API para classificar mensagens de atendimento, priorizar tickets e sugerir respostas para revisão humana. O n8n recebe o webhook e encaminha os dados à API; Gemini faz a análise; Google Sheets armazena tickets e eventos. A primeira versão não responde automaticamente ao cliente.

## Problema e solução

Mensagens de clientes exigem leitura manual para identificar assunto, urgência e setor responsável. O SmartDesk AI automatiza essa triagem, registra um histórico e oferece uma resposta sugerida ao atendente. As classificações são validadas antes de serem salvas.

## Funcionalidades

- Classificação em `duvida`, `reclamacao`, `solicitacao`, `elogio` ou `outro`.
- Prioridade `baixa`, `media`, `alta` ou `critica` e departamento correspondente.
- Resumo e resposta sugerida, sempre para revisão humana.
- Persistência Google Sheets nas abas `Tickets` e `Events`.
- Idempotência por `Idempotency-Key`, consultas com filtros e paginação, atualização de status e histórico de eventos.
- Workflow n8n importável, com tratamento de erros e encaminhamentos configuráveis.
- Execução local ou com Docker Compose.

## Tecnologias

Python, FastAPI, Pydantic 2, Google GenAI SDK (`google-genai`), Google Sheets API v4, `google-auth`, n8n, Uvicorn, Docker Compose, Pytest e HTTPX.

## Arquitetura

```mermaid
flowchart LR
    Cliente --> Webhook[n8n Webhook]
    Webhook --> Normalizar[Edit Fields]
    Normalizar --> API[FastAPI]
    API --> Gemini[Google Gemini]
    API --> Sheets[Google Sheets: Tickets e Events]
    API --> Resultado[Resposta JSON]
    Resultado --> Roteamento[n8n IF / Switch]
    Roteamento --> Destinos[Destinos configuráveis]
    Roteamento --> Respond[Respond to Webhook]
```

FastAPI é o único componente que acessa a planilha. Os destinos n8n são placeholders; não enviam notificações até serem configurados. Veja [docs/architecture.md](docs/architecture.md) para detalhes de persistência, idempotência e limitações.

## Requisitos

- Python 3.11 ou superior para execução local.
- Para a stack completa: Docker Engine e Docker Compose v2.
- Uma chave Gemini e uma Service Account Google com acesso à planilha para análise/persistência reais.

## Configuração

Crie `.env` a partir do modelo apenas se o arquivo ainda não existir:

```bash
cp .env.example .env
```

Configure no `.env`:

| Variável | Uso |
| --- | --- |
| `GEMINI_API_KEY` | Chave da Gemini API. |
| `GEMINI_MODEL` | Modelo configurável; padrão `gemini-3.8-flash`. |
| `GOOGLE_SHEETS_SPREADSHEET_ID` | ID entre `/d/` e `/edit` na URL da planilha. |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Caminho local do JSON da Service Account. |
| `N8N_API_KEY` | Segredo gerado por você para proteger as rotas de tickets da API. |

Gere uma chave para `N8N_API_KEY` localmente e não a compartilhe:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Não use um token da API pública do n8n como `N8N_API_KEY`. O mesmo segredo SmartDesk deve ser colocado no header `X-API-Key` do node HTTP Request do workflow. Nunca inclua `.env` ou credenciais Google no Git.

### Gemini

Crie uma chave no [Google AI Studio](https://aistudio.google.com/app/apikey) e informe em `GEMINI_API_KEY`. O modelo é configurável por `GEMINI_MODEL`; a aplicação solicita saída JSON estruturada e valida o resultado com Pydantic. Consulte o [guia oficial da Gemini API](https://ai.google.dev/gemini-api/docs/get-started).

### Google Sheets

1. Crie ou selecione um projeto no Google Cloud e habilite a Google Sheets API.
2. Crie uma Service Account e gere uma chave JSON.
3. Salve o arquivo em `credentials/service-account.json` (caminho ignorado pelo Git).
4. Compartilhe a planilha com o e-mail da Service Account, com permissão de editor.
5. Defina `GOOGLE_SHEETS_SPREADSHEET_ID` no `.env`.

A planilha deve se chamar **SmartDesk AI — Atendimentos**. Na primeira operação, a API cria as abas `Tickets` e `Events` e os cabeçalhos ausentes, sem apagar dados existentes. Consulte as [instruções oficiais para criar chaves de Service Account](https://cloud.google.com/iam/docs/keys-create-delete).

## Executar localmente

Na raiz do projeto:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Inicie a API:

```bash
python -m uvicorn app.main:app --reload
```

Acesse `http://localhost:8000/docs` para a documentação interativa e `http://localhost:8000/health` para o estado da API e integrações. Sem as credenciais, a API inicia em modo degradado; a análise requer Gemini e Sheets configurados.

## API

As rotas de tickets exigem o header `X-API-Key`. A análise também aceita `Idempotency-Key` para evitar processamento duplicado.

| Método | Endpoint | Descrição |
| --- | --- | --- |
| `GET` | `/` | Metadados da aplicação. |
| `GET` | `/health` | API e estado das integrações. |
| `POST` | `/api/v1/tickets/analyze` | Analisa e persiste um ticket e seus eventos. |
| `GET` | `/api/v1/tickets` | Lista com filtros `category`, `priority`, `status`, `limit` e `offset`. |
| `GET` | `/api/v1/tickets/{id}` | Consulta um ticket. |
| `PATCH` | `/api/v1/tickets/{id}/status` | Atualiza status e grava eventos. |
| `GET` | `/api/v1/tickets/{id}/events` | Consulta o histórico do ticket. |

Exemplo de análise (substitua o placeholder localmente):

```bash
curl -X POST http://localhost:8000/api/v1/tickets/analyze \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: SUA_CHAVE_LOCAL' \
  -H 'Idempotency-Key: demo-atendimento-001' \
  -d '{
    "customer_name": "Cliente Exemplo",
    "customer_email": "cliente@example.com",
    "message": "Meu pedido está atrasado. Podem verificar?"
  }'
```

Exemplo de resposta (as classificações e o texto são gerados pela IA e podem variar):

```json
{
  "id": "83e36d18-ae77-48d8-b7a4-0d7a34e248e1",
  "customer_name": "Cliente Exemplo",
  "customer_email": "cliente@example.com",
  "original_message": "Meu pedido está atrasado. Podem verificar?",
  "category": "reclamacao",
  "priority": "media",
  "department": "logistica",
  "summary": "Cliente relata atraso no pedido e solicita verificação.",
  "suggested_reply": "Vamos verificar o andamento do seu pedido e retornaremos com uma atualização.",
  "status": "novo",
  "created_at": "2026-12-02T12:00:00Z",
  "updated_at": "2026-12-02T12:00:00Z"
}
```

Transições permitidas: `novo` → `em_atendimento` ou `cancelado`; `em_atendimento` → `resolvido` ou `cancelado`. Estados finais não podem ser reabertos pela API nesta versão. Erros usam o formato `{"error":{"code":"...","message":"..."}}`.

## Workflow n8n

Importe `n8n/smartdesk_workflow.json` pela interface n8n. No node **HTTP Request — analisar ticket**, substitua o placeholder do header `X-API-Key` pelo segredo `N8N_API_KEY` local. Se a API e o n8n estiverem na mesma rede Docker deste Compose, a URL interna `http://api:8000` está correta.

O Webhook de entrada exportado não tem autenticação; configure autenticação no node ou em um proxy antes de expô-lo fora do ambiente local. O workflow fica inativo após importação. Os nodes **Destino configurável** não enviam mensagens e a resposta sugerida não deve ser enviada ao cliente automaticamente.

## Docker Compose

O Compose inicia a API e n8n na mesma rede, publica as portas apenas no loopback do host e preserva o estado do n8n no volume `n8n_data`. As credenciais Google são montadas em leitura no container FastAPI e excluídas do contexto da imagem por `.dockerignore`.

```bash
# Preencha .env primeiro; no Linux, alinhe o UID para leitura da credencial montada.
export LOCAL_UID="$(id -u)"
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Interfaces locais: API em `http://localhost:8000/docs`, n8n em `http://localhost:5678`. Logs: `docker compose logs -f api n8n`. Parada sem apagar os dados: `docker compose down`. A instalação está descrita na [documentação oficial do n8n para Docker Compose](https://docs.n8n.io/deploy/host-n8n/install-options/install-using-docker-compose/).

## Testes

Os testes usam mocks para Gemini e Google Sheets e não fazem chamadas externas ou pagas:

```bash
python -m pytest -q
```

Na revisão da Etapa 8, a suíte executou com **35 testes aprovados**. Integração real e inicialização Docker não foram verificadas neste ambiente porque Docker não está instalado; chamadas Gemini/Sheets reais também dependem das credenciais e conectividade configuradas.

## Estrutura do projeto

```text
app/                 API, schemas, configurações e serviços
app/prompts/         Prompt de classificação
n8n/                 Workflow exportável
tests/               Testes unitários e HTTP com mocks
docs/                Arquitetura e capturas de tela
credentials/         Credencial Google local (ignorada pelo Git)
Dockerfile           Imagem da API
docker-compose.yml   API e n8n
```

## Capturas de tela

As capturas reais devem ser adicionadas em `docs/screenshots/` depois de importar e executar o workflow:

- Canvas n8n com Webhook, FastAPI, Switch, destinos configuráveis e resposta.
- Uma execução de teste bem-sucedida com dados fictícios.
- Opcionalmente, a resposta da API no Swagger UI.

Não há capturas incluídas nesta entrega porque a interface Docker/n8n não foi iniciada neste ambiente.

## Publicar no GitHub

Este repositório usa o branch `master` e já possui um remoto `origin`. Antes de publicar, confira que os arquivos locais secretos continuam ignorados e que o diff contém apenas arquivos esperados:

```bash
git status --short
git check-ignore -v .env credentials/service-account.json
git diff --check
```

Depois de revisar as alterações, adicione os arquivos do projeto, faça um commit e envie o branch:

```bash
git add README.md docs .dockerignore Dockerfile docker-compose.yml
git add app n8n tests requirements.txt .env.example .gitignore AGENTS.md
git commit -m "Finalize SmartDesk AI documentation and delivery"
git push -u origin master
```

Nunca use `git add .` sem revisar `git status`; `.env`, chaves e arquivos em `credentials/` não devem ser publicados.

## Limitações conhecidas

- Google Sheets não oferece transação ou compare-and-swap; buscas e filtros varrem as linhas em memória e podem ficar lentos em planilhas grandes.
- A idempotência é serializada dentro de um processo; requisições simultâneas atendidas por workers/containers diferentes ainda podem competir.
- Persistência do ticket e eventos ocorre em chamadas separadas. A aplicação tenta recuperar eventos ausentes em retries idempotentes e reverter mudanças de status em falha de auditoria, mas não afirma atomicidade.
- Uma falha Gemini antes de criar o ticket não gera `analysis_failed` na aba `Events`, pois isso criaria referência sem ticket correspondente.
- n8n e FastAPI usam configurações de desenvolvimento local. Para exposição pública, configure TLS, autenticação no Webhook e controles de acesso adequados.
