# Roteiro de demonstração (5–8 minutos)

Use ambiente local configurado conforme [installation.md](installation.md), workflow ativo, credenciais associadas e somente mensagens fictícias. Reserve **uma chamada real ao Gemini** para criar um atendimento; esse passo pode consumir cota/custo e gravar dados. Não repita o formulário com uma nova chave se o resultado tiver timeout desconhecido.

## Antes da gravação

- Rode `docker compose ps`, `curl -fsS http://localhost:8000/health` e `docker compose exec -T api alembic current`.
- Faça login antes do cronômetro para não exibir a senha durante a apresentação.
- Não mostre `.env`, credenciais n8n, headers de autenticação, dados reais ou output de execução com segredos.
- Use uma instância de demonstração limpa ou identifique claramente os tickets sintéticos existentes.
- Acesse n8n para mostrar o workflow sem abrir valores de credential.

## Sequência cronometrada

| Tempo | Demonstração |
|---|---|
| 0:00–0:45 | Problema de negócio: uma equipe triando manualmente dúvidas, reclamações e solicitações. Objetivo: organizar a fila, não substituir o atendente. |
| 0:45–1:30 | Mostre o diagrama: Navegador → FastAPI Web → n8n → FastAPI REST → Gemini/PostgreSQL; somente API acessa DB. Explique que o Switch é encaminhamento lógico sem notificação externa. |
| 1:30–2:00 | Abra painel autenticado e resuma cartões/lista. Login usa cookie de sessão, CSRF e um operador local. |
| 2:00–3:20 | Crie **um** ticket com a mensagem fictícia abaixo. A submissão usa webhook e faz uma chamada real Gemini. Mostre status final e rótulos recebidos, sem afirmar que a resposta sugerida está correta. |
| 3:20–4:00 | Abra execução n8n sem divulgar credenciais: Webhook → validação → HTTP Request → IF → Switch → resposta. Mostre department como destino lógico. |
| 4:00–4:45 | Volte à página do ticket: revise categoria, prioridade, departamento, resumo e sugestão. Diga que uma pessoa deve corrigir/decidir e o sistema não envia a resposta. |
| 4:45–5:30 | Use busca/filtros por department/status e abra eventos. `ticket_created` e `analysis_completed` pertencem à criação. |
| 5:30–6:15 | Altere status permitido e mostre `status_changed` e `ticket_updated`. Não é uma nova chamada Gemini. |
| 6:15–7:00 | Explique Idempotency-Key: mesmo payload/chave em replay sequencial devolve mesmo UUID; concorrência pode gerar chamadas Gemini duplicadas antes da constraint UNIQUE persistir um único ticket. |
| 7:00–8:00 | Mostre `docs/evaluation/prompt-v3-results.md`, a decisão de adoção e limitações: 20 tentativas pequenas, 429/503, possível erro semântico, revisão humana, sem WCAG/carga/notificações. |

Se o tempo for curto, omita a segunda análise e mostre os eventos já existentes, sem fingir que um resultado real ocorreu. Uma avaliação de prompt real não é necessária para demonstrar listagem, consulta ou status.

## Mensagens sintéticas prontas

**Entrega** (boa opção para uma única chamada):

> O rastreamento do meu pedido não muda há três dias e preciso entender o status da entrega. Podem verificar?

**Cobrança** (alternativa, use em vez da primeira, não além dela):

> Identifiquei duas cobranças referentes à mesma compra e gostaria de solicitar uma análise do lançamento duplicado.

**Acesso à conta** (alternativa):

> Não consigo acessar minha conta. Já tentei redefinir a senha e continuo recebendo uma mensagem de erro.

São exemplos inventados sem PII. Evite casos de fraude real, senhas, OTP, CVV ou cartão completo.

## O que consome Gemini e o que não consome

| Ação | Nova chamada Gemini? | Persiste dados? |
|---|---|---|
| Enviar novo ticket pelo painel/webhook | Sim | Sim, ticket e eventos |
| `POST /api/v1/tickets/analyze` com chave nova | Sim | Sim |
| Replay sequencial com mesma chave e mesmo payload | Não, se registro já existir | Não cria outro ticket |
| Abrir dashboard, pesquisar, filtrar, ver ticket/eventos | Não | Não |
| Alterar status | Não | Sim, status e eventos |
| Testes Pytest documentados | Não; Gemini/webhook usam mocks | Banco só no PostgreSQL descartável |

## Checklist visual manual pendente

Não havia navegador de validação nesta preparação. Faça a inspeção em desktop e viewport mobile, sem inventar capturas:

- Login, dashboard, lista, filtros, paginação, formulário, detalhe e sistema.
- Navegação por teclado, foco visível, leitura de labels/erros e contraste dos estados (inclusive disabled/hover).
- Layout sem scroll horizontal no mobile; botões e texto legíveis.
- Rascunho Gemini marcado claramente como revisão humana.
- Capturas reais do canvas, node Webhook/Auth sem valores, HTTP Request sem valor de credential, execução sintética e resultado.
- Oculte e-mails/chaves/headers/output privados antes de salvar em `docs/screenshots/`.

Este checklist não constitui certificação WCAG. A interface existente foi preservada; nenhum redesenho foi feito.
