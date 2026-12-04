# Arquitetura e decisões técnicas

## Visão geral

O SmartDesk AI separa recepção e roteamento (n8n), regras de aplicação (FastAPI), interpretação (Gemini) e armazenamento (PostgreSQL). A API mantém a resposta sugerida como conteúdo para revisão humana.

~~~mermaid
flowchart LR
    Cliente --> Hook[n8n Webhook]
    Hook --> Fields[Validação e normalização]
    Fields --> API[FastAPI]
    API --> Gemini[Google Gemini]
    API --> DB[(PostgreSQL)]
    DB --> API
    Gemini --> API
    API --> Result[JSON estruturado]
    Result --> Route[Switch por departamento]
    Route --> Destinations[Destinos configuráveis]
    Route --> Response[Resposta do webhook]
~~~

## Responsabilidades

- n8n recebe e valida POST, chama a API com X-API-Key e Idempotency-Key, roteia o departamento e responde ao webhook. Não acessa o banco diretamente.
- FastAPI valida os dados com Pydantic, aplica regras de idempotência e transição de status, coordena Gemini e PostgreSQL e serializa erros.
- Gemini classifica categoria, prioridade e departamento e gera resumo e resposta sugerida em JSON estruturado.
- PostgreSQL armazena os registros tickets e events com constraints e índices.

## Camadas do backend

- app/api/routes define os endpoints REST e app/api/dependencies injeta os serviços.
- app/schemas define contratos de entrada/saída e enums.
- app/models declara o mapeamento SQLAlchemy.
- app/repositories contém as consultas e gravações SQL.
- app/services coordena regras de tickets/eventos e integra Gemini.
- app/db cria AsyncEngine, fábrica de sessões e encerramento do pool.
- alembic contém migrações versionadas; create_all não é usado no runtime.

Psycopg 3 é usado em modo assíncrono. Cada operação abre uma AsyncSession de curta duração que é fechada ao concluir. Nenhuma transação fica aberta durante a chamada externa Gemini. Parâmetros PostgreSQL limitam conexão, statement e lock waits. O shutdown da aplicação descarta o engine e suas conexões.

## Modelo relacional

### tickets

- id UUID primária, gerado com uuid4.
- customer_name (120), customer_email (254), original_message (5000).
- category, priority, department e status como enums nativos PostgreSQL.
- summary (500) e suggested_reply (2000).
- created_at e updated_at como timestamp with time zone.
- idempotency_key (200), obrigatória e única.
- Índices por category, priority, department, status e ordenação de created_at/id.

### events

- event_id UUID primária; ticket_id UUID referenciando tickets.id.
- event_type (80), previous_value/new_value (500), description (1000), actor (120).
- created_at como timestamp with time zone.
- Índice por ticket_id, created_at e event_id.
- A FK usa ON DELETE RESTRICT; não há exclusão em cascata nem rota de exclusão.

## Transações e idempotência

Análise Gemini ocorre antes da transação. Depois da análise, o ticket e os eventos ticket_created e analysis_completed são inseridos e commitados na mesma transação. Falha em qualquer insert resulta em rollback. Atualização de status usa SELECT FOR UPDATE e salva a mudança e os eventos status_changed e ticket_updated na mesma transação. A paginação, filtros e ordenação são executados pelo banco.

Antes de chamar Gemini, a API consulta a chave existente. Se o ticket existir com os mesmos customer_name, customer_email e message, retorna o mesmo registro sem nova chamada Gemini. Se o conteúdo divergir, responde 409. A constraint UNIQUE coordena processos concorrentes: caso duas execuções cheguem a inserir simultaneamente, apenas uma persiste e a perdedora consulta o ticket vencedor. Isso garante unicidade no banco, mas não execução única Gemini; ambas podem gerar uma análise antes da disputa de gravação.

Quando o cliente não envia a chave, a API gera e grava uma chave UUID interna. Como não é conhecida pelo cliente, reenvio sem chave pode criar outro ticket. O workflow exportado requer uma chave enviada pelo chamador para viabilizar replays idempotentes.

## Gemini e observabilidade

O serviço usa por padrão `gemini-3.5-flash-lite` com `google-genai==2.34.0`, `generate_content`, `response_json_schema`, `TicketAnalysis`, `ThinkingLevel.LOW` e timeout de 60 segundos. O modelo permanece configurável por `GEMINI_MODEL`. A validação Pydantic e as proteções contra prompt injection são mantidas. Logs do Gemini e PostgreSQL registram apenas operação, resultado, duração e classe/código de falha; não gravam mensagem, conteúdo de resposta ou credenciais.

As respostas sugeridas destinam-se exclusivamente à revisão humana. Para a Etapa 5 ficam pendentes a avaliação dos critérios de prioridade, o refinamento entre dúvida/reclamação/solicitação e a revisão para evitar pedidos desnecessários de dados financeiros sensíveis ou promessas de ações ainda não realizadas. Respostas sugeridas não devem pedir senhas, códigos de autenticação ou dados completos de cartões.

GET /health verifica a conexão PostgreSQL com SELECT 1. O campo gemini mostra apenas configured/not_configured; não realiza uma chamada ao provedor e não afirma disponibilidade Gemini.

## Configuração e segurança

Credenciais ficam em .env, que não deve ser versionado. PostgreSQL usa variáveis DATABASE_*; a URL é construída com sqlalchemy.URL.create para lidar com caracteres especiais da senha. O Compose não publica a porta PostgreSQL no host. O perfil de testes cria um PostgreSQL separado em tmpfs sem volume persistente ou porta publicada.

O serviço API e o n8n compartilham uma rede Compose, mas apenas a API conecta ao PostgreSQL. O n8n mantém seu próprio armazenamento interno no volume n8n_data, que não é alterado. Credenciais Google podem permanecer como backup local ignorado pelo Git; a aplicação não monta nem as utiliza.

## Workflow n8n

n8n/smartdesk_workflow.json preserva Webhook autenticado, normalização, HTTP Header Auth para FastAPI, chave de idempotência, tratamento de respostas e falhas, Switch com seis rotas e fallback. A versão continua n8nio/n8n:3.4.2. O timeout HTTP do workflow é 120 segundos; cobre o limite de 60 s Gemini, os limites de conexão, consultas e locks do PostgreSQL e a margem de serialização/resposta. O PostgreSQL não é acessado pelo n8n.

## Interface web — Etapas 3 e 4

FastAPI renderiza páginas Jinja2 e serve CSS/JS locais. A autenticação usa um operador único configurado por username e hash Argon2id. Sessões opacas aleatórias são mantidas em memória, com validade fixa, troca após login e revogação no logout. Cookies são HttpOnly/SameSite=Lax e Secure em HTTPS/configuração. CSRF é exigido em todas as mutações, incluindo login/logout. Um rate limit em memória permite até cinco falhas por endereço em quinze minutos. Essa implementação é adequada ao único processo Uvicorn do Compose de demonstração; reinicialização revoga sessões, e múltiplos workers/instâncias exigiriam armazenamento compartilhado não incluído.

As rotas HTML e JSON sob `/dashboard` exigem sessão; páginas não autenticadas redirecionam ao login e JSON retorna 401. A API REST existente continua protegida por `X-API-Key`, independente da autenticação de operador. O navegador não recebe essa chave, o segredo de entrada do n8n, dados de configuração ou senha/hash. Headers CSP, nosniff, frame options, Referrer-Policy e Permissions-Policy são aplicados ao painel. Templates escapam conteúdo e scripts usam `textContent`/Clipboard API, sem `innerHTML` para mensagens ou respostas Gemini. O valor de busca `q` é redigido nos access logs Uvicorn para não registrar nomes, e-mails ou trechos da mensagem pesquisada.

A listagem REST ganhou filtros opcionais retrocompatíveis `department`, `q` e `sort=created_at_asc|created_at_desc`, além dos filtros/paginação existentes. A pesquisa compara nome, e-mail, mensagem original e resumo com parâmetros SQLAlchemy e caracteres curingas escapados; páginas têm limite 100 e offset máximo 1.000.000. Dashboard usa agregações `COUNT/GROUP BY` no PostgreSQL e consulta somente oito itens recentes, sem carregar a tabela inteira.

A criação do frontend percorre navegador → rota web autenticada → webhook n8n de produção → API REST → Gemini/PostgreSQL. A camada web envia `X-SmartDesk-Webhook-Key` (credencial já existente) e `Idempotency-Key`; não usa `N8N_API_KEY` como autenticação de entrada. Timeout total da chamada web é 105 s, abaixo dos 120 s do node HTTP Request. Não há retries automáticos; timeout pode representar resultado desconhecido e a repetição manual preserva a chave. Uma operação alterada inicia uma chave nova. URL/segredo ausentes produzem 503 sem chamada. O export n8n não foi alterado/reimportado e a credencial existente não foi modificada.

Leitura de tickets, métricas e mudança de status chamam diretamente serviços existentes; o ator de status vem da sessão. A transação e os eventos permanecem no `TicketService`. A resposta de criação valida o retorno do webhook e mostra classificação, resposta sugerida e destino lógico. Destino não significa notificação; resposta requer revisão humana.

O estado do PostgreSQL na página Sistema é uma consulta real. Modelo/chave Gemini e URL/segredo webhook aparecem apenas como configurados/não configurados; não são feitos testes pagos ao Gemini ou criação de webhook para healthcheck. O endpoint `/health` permanece público e sua informação Gemini também não confirma disponibilidade.

## Migração e dados históricos

A migração inicial cria exclusivamente tabelas e tipos PostgreSQL; não copia dados de Google Sheets. A planilha e credenciais locais não são excluídas ou revogadas e podem ser mantidas como backup externo. Importar dados históricos requer proposta e aprovação separadas.

## Testes

Unit tests usam Gemini fake para não chamar o provedor. Testes de banco rodam contra PostgreSQL real isolado em serviço profile test e verificam constraints, FK, rollback, filtros, paginação, transações, idempotência sequencial/concorrente, health e statement timeout. A fixture só limpa tabelas se APP_ENV=test e o banco termina em _test.
