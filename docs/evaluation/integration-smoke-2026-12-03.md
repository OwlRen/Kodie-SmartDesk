# Registro de integração ponta a ponta (03/12/2026)

Registro de uma validação real já executada em etapa anterior do projeto; não foi repetida nesta revisão final. Mensagem e cliente eram sintéticos. O teste percorreu webhook de produção n8n → FastAPI → Gemini Flash-Lite → PostgreSQL.

- Chamada inicial: HTTP 201, 2.948 ms; ticket QA `e0533a57-8f05-4671-98d4-87c9800604ef`.
- Replay sequencial com a mesma chave e payload: HTTP 201, 444 ms, mesmo UUID; um ticket para a chave.
- Gemini classificou como `reclamacao` / `alta` / `suporte`.
- Eventos iniciais: `ticket_created`, `analysis_completed`, sem duplicação no replay.
- Atualização de status para `em_atendimento`: HTTP 200, com `status_changed` e `ticket_updated`.
- O registro QA permanece no PostgreSQL atual; nenhum ticket/evento foi excluído durante a etapa final.

Essa execução comprova um caminho observado, não disponibilidade futura, precisão geral ou garantia de execução única Gemini sob concorrência. Testes mais recentes de V3 foram isolados no SDK e não persistiram tickets.
