# Arquitetura inicial

## Componentes previstos

- **n8n** recebe o webhook externo, organiza os campos e chama a API.
- **FastAPI** valida as solicitações, coordena os serviços e é o único componente que acessa o Google Sheets.
- **Google Gemini** classifica a mensagem e produz resumo e resposta sugerida para revisão humana.
- **Google Sheets** armazena tickets e eventos nas abas `Tickets` e `Events`.

Fluxo previsto: cliente → webhook n8n → API FastAPI → Gemini e Google Sheets → resultado JSON → roteamento no n8n.

## Limites conhecidos

O Google Sheets não oferece transações para esse fluxo. Verificação de idempotência seguida de gravação pode sofrer corrida entre requisições simultâneas. A implementação deverá tratar falhas parciais sem afirmar atomicidade.

## Serviço Gemini (Etapa 3)

`app/services/gemini_service.py` usa `google-genai` com a API Interactions e saída estruturada JSON. A resposta é validada por `TicketAnalysis`. O prompt trata a mensagem do cliente como dado não confiável e define a resposta como sugestão para revisão humana. Chave, modelo e timeout são configurações de ambiente. A chamada real depende de `GEMINI_API_KEY`.

## Persistência e coordenação (Etapa 4)

`GoogleSheetsService` é o único acesso à planilha. Inicializa as abas `Tickets` e `Events` e cabeçalhos ausentes sem apagar conteúdo. Grava texto com `RAW`, inclui retries limitados para leituras/atualizações seguras e não repete automaticamente operações `append` de resultado ambíguo. `EventService` registra criação, classificação e alterações. `TicketService` une Gemini, Sheets, idempotência, transições de estado e recuperação de falhas parciais. O endpoint de health verifica acesso à planilha quando a configuração externa existe.

O serviço faz varreduras por linhas para buscar UUID, chave idempotente, filtros e histórico. Isso é adequado ao volume de demonstração; planilhas grandes ficam lentas. Lock e idempotência protegem somente uma instância do processo. A Sheets API não fornece compare-and-swap entre workers nem transação entre a aba de tickets e a de eventos.

Uma falha Gemini antes da criação do ticket não gera `analysis_failed` na aba `Events`, pois não há `ticket_id` correspondente na aba `Tickets`; gravar um evento nesse momento criaria uma referência órfã. A API retorna o erro sem confirmar criação.

## Workflow n8n (Etapa 5)

`n8n/smartdesk_workflow.json` recebe POST, normaliza os campos, chama `POST /api/v1/tickets/analyze`, valida a presença do ID, encaminha por departamento em seis saídas e responde ao webhook. Erros do HTTP Request seguem para resposta de erro. Destinos são placeholders de configuração; não há notificações efetivas nem acesso do n8n à planilha. O arquivo exportado não contém a chave da API.

## Escopo desta versão do documento

Este documento registra a arquitetura e os serviços implementados até a Etapa 4. A autenticação Google real depende de configuração externa; n8n, Docker e as verificações finais serão detalhados nas respectivas etapas.
