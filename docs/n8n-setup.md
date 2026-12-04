# Configurar o workflow n8n

O guia aplica-se a uma instalação n8n limpa. A instância existente já possui workflow publicado e credenciais vinculadas; não reimporte nem altere o workflow existente como parte deste guia de referência. O export revisável é `n8n/smartdesk_workflow.json`, versão Compose `n8nio/n8n:3.4.2`. Não contém os valores dos segredos; pode ser importado em outra instância.

## Requisitos de rede e endpoints

Dentro da rede Docker, o HTTP Request do node usa `http://api:8000/api/v1/tickets/analyze`. Não troque `api` por `localhost`: no container n8n, `localhost` é o próprio container. A URL interna de produção do webhook é `http://n8n:5678/webhook/smartdesk-ai`. No navegador do host, o editor usa `http://localhost:5678` e o webhook de produção local `http://localhost:5678/webhook/smartdesk-ai`.

## Importar o JSON em n8n limpo

1. Entre no n8n local e abra a área de workflows.
2. Escolha **Import from File** e selecione `n8n/smartdesk_workflow.json`.
3. Confira que os nodes e conexões aparecem. O export marca o workflow como inativo; isso evita publicar sem revisão.
4. Configure as credenciais abaixo e associe-as aos nodes Webhook e HTTP Request.
5. Teste com o endpoint `webhook-test` enquanto a UI estiver em **Listen for test event**.
6. Ative o workflow e confirme a URL de produção exibida pelo node Webhook.

Não edite o workflow publicado desta instância como parte desta etapa. A instância existente é independente do arquivo exportado e sua ativação já foi verificada anteriormente.

## Credencial de entrada do Webhook

1. Crie uma credencial nativa do tipo **HTTP Header Auth**, com nome indicativo `SmartDesk Webhook Auth`.
2. Header name: `X-SmartDesk-Webhook-Key`.
3. Header value: valor local de `N8N_WEBHOOK_SECRET`.
4. Abra o node **Webhook**, em Authentication selecione **Header Auth** e associe essa credencial.

Esta credencial autentica **FastAPI Web → n8n Webhook**. Ela não é `N8N_API_KEY`, não é `GEMINI_API_KEY` e não é enviada ao navegador. O valor deve corresponder ao que a API lê do `.env`.

## Credencial de saída do HTTP Request

1. Crie outra credencial do tipo **HTTP Header Auth**, nome indicativo `SmartDesk API Auth`.
2. Header name: `X-API-Key`.
3. Header value: valor local de `N8N_API_KEY`.
4. No node **HTTP Request — analisar ticket**, selecione Authentication **Generic Credential Type**, tipo **HTTP Header Auth**, e associe a credencial.
5. Preserve a URL interna `http://api:8000/api/v1/tickets/analyze`, método POST e timeout de 120.000 ms.

Esta credencial autentica **n8n → FastAPI REST**, separada da autenticação do Webhook.

## Entrada, idempotência e switch

O Webhook recebe JSON com `customer_name`, `customer_email` e `message`. O node **Edit Fields — preparar entrada** trim/valida os campos, e exige chave de idempotência (1–200 caracteres). Prioridade da chave: cabeçalho `Idempotency-Key`, `body.idempotency_key`, depois `body.event_id`. Se não houver chave, retorna erro de entrada sem chamar a API. Se os valores conflitam, vence o primeiro valor não vazio nessa ordem; use somente um campo para evitar ambiguidade.

O node HTTP Request passa a mesma chave à API. A API responde com ticket estruturado, incluindo `department`. O node **IF — análise concluída** separa sucessos e erros, **Normalizar resposta da API** diferencia erro HTTP estruturado da API, e **Tratar falha de conexão** converte erros de transporte/timeout. Assim, erro estruturado Gemini (por exemplo `gemini_unavailable`/503 ou `gemini_timeout`/504) é retornado com seu código em vez de ser apresentado como falha de conexão.

O **Switch — departamento** tem seis saídas: `financeiro`, `logistica`, `suporte`, `comercial`, `atendimento`, `outro`. Os nodes de encaminhamento preservam/anotam o destino e convergem para a resposta HTTP. Eles não enviam e-mail, mensagem, notificação ou chamada externa. A resposta sugerida requer revisão humana.

## Testar o endpoint de teste

No editor, abra o node Webhook e clique para escutar uma chamada de teste. Em um terminal Bash, leia o segredo sem ecoá-lo, envie uma mensagem fictícia e remova a variável ao fim:

```bash
read -rsp 'Segredo local do webhook: ' N8N_WEBHOOK_SECRET
printf '\n'
curl -i -X POST http://localhost:5678/webhook-test/smartdesk-ai \
  -H "X-SmartDesk-Webhook-Key: ${N8N_WEBHOOK_SECRET}" \
  -H 'Idempotency-Key: demo-teste-001' \
  -H 'Content-Type: application/json' \
  -d '{"customer_name":"Cliente Demonstração","customer_email":"demo@example.com","message":"Mensagem fictícia: não consigo acessar minha conta."}'
unset N8N_WEBHOOK_SECRET
```

Esta chamada percorre FastAPI/Gemini e persiste ticket/eventos; ela pode consumir cota/custo Gemini. Use chave de demonstração inédita e mensagem sintética. Para testar replay, repita exatamente payload e chave: a API deverá devolver o mesmo ticket em condições sequenciais normais. Não use a mesma chave com payload modificado.

## Produção e ativação

Após salvar/associar ambas as credenciais, clique **Publish/Activate**. O endpoint é `http://localhost:5678/webhook/smartdesk-ai`; o teste pode ser escutado somente em modo de teste pelo editor e tem URL `/webhook-test/smartdesk-ai`. A rota interna chamada pela camada web permanece `http://n8n:5678/webhook/smartdesk-ai`.

Teste de produção usa o mesmo `curl` acima, trocando `webhook-test` por `webhook`. Confirme HTTP final e ticket na UI. Para uma avaliação de integração real isso chama Gemini e grava dados; os testes automatizados usam mocks e não fazem esta chamada.

## Erros, timeouts e dados de execução

- Input inválido/sem chave é rejeitado no Code/Respond node antes da FastAPI.
- Erros estruturados REST mantêm status/código e resposta genérica sanitizada.
- Erro de transporte API produz 503; timeout de transporte produz 504. A camada web também usa timeout de 105 s, abaixo dos 120 s do node.
- Falhas 429/503 Gemini devem ser tratadas como respostas da API, não como falha de conexão n8n.
- Após timeout com resultado desconhecido, repita exatamente o payload com a mesma chave; não crie nova chave automaticamente.
- Execuções manuais/de teste do n8n podem reter payload e respostas. Use apenas mensagens fictícias durante testes, não mostre dados de execução em capturas e siga a política local de retenção/acesso da instância. Não copie a chave para notas ou export JSON.

## Evidência visual KODIE

O enunciado pede capturas reais do canvas conectado, execução bem-sucedida, configurações dos nodes e dados intermediários. Ainda não há capturas no repositório. Ao coletar manualmente, use mensagens fictícias; recorte/oculte campos de credenciais, headers, dados do operador e valores de API. Acompanhe os arquivos com descrições curtas em `docs/screenshots/README.md`. Este trabalho não modificou nem publicou o workflow.
