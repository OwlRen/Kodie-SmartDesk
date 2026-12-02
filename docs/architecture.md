# Arquitetura e decisões técnicas

## Visão geral

O SmartDesk AI separa recepção e roteamento (n8n), regras de aplicação (FastAPI), interpretação de texto (Gemini) e persistência (Google Sheets). FastAPI é o único componente autorizado a acessar a planilha. A resposta gerada pelo modelo é uma sugestão para revisão humana.

```mermaid
flowchart LR
    Cliente --> Hook[n8n Webhook]
    Hook --> Fields[Edit Fields]
    Fields --> API[FastAPI]
    API --> Gemini[Google Gemini]
    API --> Sheets[(Google Sheets)]
    Sheets --> API
    Gemini --> API
    API --> Result[JSON estruturado]
    Result --> Route[IF / Switch n8n]
    Route --> Destinations[Destinos configuráveis]
    Route --> Response[Respond to Webhook]
```

## Responsabilidades

- **n8n:** recebe POST, normaliza campos, chama a API com `X-API-Key`, escolhe o destino pelo departamento e responde ao webhook. Não acessa Google Sheets.
- **FastAPI:** valida dados com Pydantic, aplica idempotência e transições de status, coordena serviços e serializa erros.
- **Gemini:** classifica categoria, prioridade e departamento; produz resumo e resposta sugerida em JSON estruturado.
- **Google Sheets:** armazena dados em `Tickets` e auditoria em `Events`.

## API e serviços

`app/api/routes/tickets.py` define endpoints REST; schemas e Enums ficam em `app/schemas/ticket.py`. `TicketService` coordena análise, persistência, idempotência e status. `GeminiService` limita timeout e traduz falhas do SDK para erros da aplicação. `GoogleSheetsService` concentra chamadas à API v4, inicializa abas/cabeçalhos sem apagar dados, valida linhas e serializa acesso dentro do processo. `EventService` registra criação, análise e atualizações.

As chamadas bloqueantes do cliente Google executam em um executor com concorrência limitada para não bloquear o loop assíncrono do FastAPI. Chaves e caminhos de credenciais são centralizados em `Settings`; logs e mensagens de erro não devem expor dados pessoais ou detalhes internos de credenciais.

## Persistência e consistência

`Tickets` guarda ID UUID, contato, mensagem original, classificação, resumo, resposta sugerida, status, datas ISO 8601 e chave idempotente. `Events` guarda UUID próprio, referência ao ticket, tipo de evento, valores anteriores/novos, descrição, data e responsável.

As operações gravam texto com `RAW`. Leituras e atualizações idempotentes têm retries limitados para falhas transitórias; `append` não é repetido automaticamente após resultado ambíguo para evitar duplicação. Em uma repetição idempotente, a aplicação tenta reparar eventos obrigatórios ausentes. Se a gravação do evento de status falhar, a atualização é verificada e pode ser revertida.

Google Sheets não oferece transações, compare-and-swap ou índice. Consultas, filtros e idempotência varrem linhas. Locks evitam corridas dentro de uma instância, mas processos e containers diferentes ainda podem competir. Persistência do ticket e do evento são chamadas separadas; a aplicação não promete atomicidade. Uma falha Gemini antes da criação do ticket não grava `analysis_failed`, pois ainda não há ID de ticket que possa ser referenciado sem criar um evento órfão.

## Segurança e configuração

- Rotas de tickets exigem `X-API-Key`, comparada em tempo constante.
- `N8N_API_KEY` é um segredo próprio do SmartDesk e deve ser configurado no FastAPI e no header HTTP Request do n8n. Não é o token da API pública do n8n nem a chave Gemini.
- A chave Gemini fica em `GEMINI_API_KEY`; modelo e timeout são configuráveis.
- A Service Account fica fora do código e da imagem Docker; Compose monta a pasta `credentials/` como somente leitura.
- `.env`, credenciais e arquivos locais de runtime são ignorados pelo Git e pelo build context Docker.
- Webhook exportado não tem autenticação de entrada. Antes de publicar, adicionar autenticação e TLS/proxy apropriado.

## Workflow n8n

`n8n/smartdesk_workflow.json` contém Webhook, Edit Fields, HTTP Request, IF, Switch, seis destinos configuráveis e Respond to Webhook. HTTP Request chama `POST /api/v1/tickets/analyze`; falhas seguem um caminho de erro. Os destinos são demonstrativos e não enviam notificações. O arquivo não contém credenciais reais e é importado inativo.

## Docker Compose

`docker-compose.yml` inicia os serviços `api` e `n8n` em rede bridge compartilhada. n8n usa `http://api:8000`, depende do healthcheck da API e persiste dados e chave de criptografia no volume `n8n_data`. Portas publicadas são limitadas a `127.0.0.1`. A imagem FastAPI roda com usuário não-root; o UID configurável permite ler a credencial montada no ambiente Linux local. Healthchecks testam disponibilidade HTTP dos processos; `GET /health` informa estado de Gemini e Sheets.

## Testes e limites de integração

A suíte Pytest/HTTPX usa doubles para Gemini e Google Sheets e não depende de chamadas externas ou pagas. Na revisão final, foram aprovados 35 testes. Integrações reais e inicialização da stack Docker requerem credenciais, conectividade e Docker Engine/Compose instalados.
