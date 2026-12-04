# Matriz do desafio técnico KODIE

Fonte: `Desafio_Tecnico_IA_e_Automacao_KODIE.pdf` incluído no repositório. A tabela mapeia requisitos verificáveis do enunciado, sem inferir requisitos além dele.

| Requisito do enunciado | Implementação / evidência | Testes ou comprovação | Situação / limitação |
|---|---|---|---|
| Resolver um problema cotidiano usando IA e automação | Triagem de mensagens de atendimento, FastAPI, Gemini e workflow n8n | `app/api/routes/tickets.py`, `app/services/gemini_service.py`, `n8n/smartdesk_workflow.json`; teste integrado real histórico registrado nos docs do projeto | Implementado; modelo é assistivo e pode errar. |
| Escolher um caso, como classificação de mensagens | SmartDesk escolheu classificação de dúvidas, reclamações, solicitações | `app/schemas/ticket.py`, `app/prompts/classification.txt` | Implementado. |
| API funcional com FastAPI ou Express | FastAPI oferece health e tickets REST | `app/main.py`, `app/api/routes/tickets.py`, `/docs` ao executar | Implementado; verificações atuais constam no relatório de entrega. |
| Integrar modelo de IA | SDK Google GenAI em `GeminiService` | `tests/test_gemini.py` usa mocks; `docs/evaluation/prompt-v3-results.md` contém avaliação real sintética | Implementado; avaliação real pequena e com falhas 429/503. |
| Criar prompt estruturado para tarefa escolhida | V3 ativa; V1/V2 preservadas | `app/prompts/classification.txt`, `tests/fixtures/classification_prompt_v2.txt`, `tests/fixtures/classification_prompt_baseline.txt` | Implementado; não garante classificação sempre correta. |
| Resposta organizada, preferencialmente JSON | `response_json_schema`, `TicketAnalysis` Pydantic | `tests/test_gemini.py` | Implementado; amostra real teve 15/15 respostas HTTP 200 válidas no Pydantic. |
| Fluxo n8n/Make funcional | Webhook autenticado, Code, HTTP Request, IF, Switch por seis departamentos, respostas | Export `n8n/smartdesk_workflow.json`; guia `docs/n8n-setup.md`; execução real anterior documentada na etapa técnica | Implementado; configuração visual e credenciais dependem da instância n8n. |
| Integrar fluxo de automação com API | HTTP Request n8n → `http://api:8000/api/v1/tickets/analyze`, autenticação X-API-Key | Workflow e registro de smoke real em `docs/evaluation/integration-smoke-2026-12-03.md`; chamadas não foram repetidas nesta etapa | Implementado; destino de departamento é lógico, sem notificação externa. |
| README explicando ideia, problema, solução, tecnologia e execução | Este README e `docs/installation.md` | Revisão do conteúdo e caminhos | Implementado. |
| Documentar visualmente o fluxo com capturas reais: canvas, execução, configurações, resultados | Diretório `docs/screenshots/` ainda contém apenas instruções e placeholder | `docs/screenshots/README.md` | **Pendente:** não havia navegador de validação; não foram criadas capturas falsas. Necessária captura manual da UI n8n. |
| Código-fonte e arquivo JSON exportado do workflow | Fonte no repositório e `n8n/smartdesk_workflow.json` | Validação JSON automatizada | Implementado localmente. |
| Repositório GitHub publicado e link entregue | Origem Git local configurada para `git@github.com:OwlRen/Kodie-SmartDesk.git` | `git remote` local; sem verificação/alteração remota nesta etapa | **Parcial:** commit/push/publicação não foram feitos sob a restrição explícita; verificar acesso/estado remoto e autorizar publicação separadamente. |
| Docker opcional: Dockerfile, Compose, configuração e instruções | `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`; guias de instalação e operação | `docker compose config --quiet`, healthchecks e teste PostgreSQL isolado (ver relatório final) | Implementado; Docker é diferencial opcional no enunciado. |

O enunciado não exige dashboard completo, PostgreSQL, idempotência ou WCAG; essas capacidades são escopo adicional do projeto e não devem ser confundidas com requisitos originais. O desafio pede evidência visual, não apenas o export JSON; a documentação textual não substitui as capturas que faltam.
