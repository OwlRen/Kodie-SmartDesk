# Arquitetura inicial

## Componentes previstos

- **n8n** recebe o webhook externo, organiza os campos e chama a API.
- **FastAPI** valida as solicitações, coordena os serviços e é o único componente que acessa o Google Sheets.
- **Google Gemini** classifica a mensagem e produz resumo e resposta sugerida para revisão humana.
- **Google Sheets** armazena tickets e eventos nas abas `Tickets` e `Events`.

Fluxo previsto: cliente → webhook n8n → API FastAPI → Gemini e Google Sheets → resultado JSON → roteamento no n8n.

## Limites conhecidos

O Google Sheets não oferece transações para esse fluxo. Verificação de idempotência seguida de gravação pode sofrer corrida entre requisições simultâneas. A implementação deverá tratar falhas parciais sem afirmar atomicidade.

## Escopo desta versão do documento

Este documento registra a arquitetura proposta durante a preparação. Endpoints, autenticação, formatos finais e decisões de implementação serão detalhados nas respectivas etapas.
