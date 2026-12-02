# SmartDesk AI

Base inicial do sistema de classificação e organização de atendimentos descrito no desafio técnico.

## Estado atual

O projeto está na Etapa 5: a API, o serviço Gemini, a persistência Google Sheets e o workflow n8n estão preparados. A execução integrada depende das credenciais Google e da configuração do workflow importado.

## Preparar o ambiente Python

Recomenda-se Python 3.11 ou superior. Na raiz do projeto, crie um ambiente virtual e instale as dependências:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Copie `.env.example` para `.env` e preencha as configurações somente quando os serviços correspondentes forem implementados. Não adicione `.env` nem credenciais ao Git.

## Estrutura inicial

- `app/`: código da aplicação, organizado por responsabilidade.
- `tests/`: testes automatizados.
- `n8n/`: workflow exportável.
- `docs/`: arquitetura e materiais de apoio.
- `credentials/`: destino local ignorado pelo Git para credenciais externas.

## Dependências

As dependências de execução e desenvolvimento estão em `requirements.txt`. O desafio técnico da KODIE permite Python ou Node.js, FastAPI ou Express, e n8n ou Make; pede API funcional, integração com IA e automação, README, capturas de tela e publicação no GitHub. Esta arquitetura usa Python, FastAPI e n8n e adiciona Google Sheets conforme o escopo do prompt mestre. Docker é opcional no desafio e permanece planejado como diferencial.

## API disponível

- `GET /`: metadados da aplicação.
- `GET /health`: disponibilidade da API e estado atual das integrações.
- `POST /api/v1/tickets/analyze`: analisa, verifica idempotência e persiste ticket e eventos.
- `GET /api/v1/tickets`: filtros por categoria, prioridade e status, com `limit`/`offset`.
- `GET /api/v1/tickets/{id}`, `PATCH /api/v1/tickets/{id}/status` e `GET /api/v1/tickets/{id}/events`.

As rotas de tickets exigem `X-API-Key`. A primeira operação de tickets inicializa as abas e cabeçalhos ausentes. `GET /health` informa o estado da API, Gemini e Google Sheets.

Os testes básicos da API podem ser executados com `pytest` após instalar as dependências.

## Credenciais necessárias

Para validar uma chamada real ao Gemini, crie uma chave no [Google AI Studio](https://aistudio.google.com/app/apikey) e configure `GEMINI_API_KEY` no arquivo `.env` local. Não envie a chave pelo chat nem a publique no Git. `GEMINI_MODEL` está configurado como `gemini-3.8-flash` e pode ser alterado por variável de ambiente. Consulte o [guia oficial do Gemini API](https://ai.google.dev/gemini-api/docs/get-started) para criar a chave e configurar `GEMINI_API_KEY`.

Para conectar Google Sheets, configure `GOOGLE_SHEETS_SPREADSHEET_ID` com o trecho entre `/d/` e `/edit` do URL da planilha. Crie uma Service Account no Google Cloud, gere a chave JSON e coloque o arquivo local em `credentials/service-account.json`. Compartilhe a planilha com o e-mail da Service Account, dando permissão de editor. O projeto usa a Google Sheets API v4 com escopo de planilhas; veja as [instruções oficiais para gerar chave JSON](https://docs.cloud.google.com/iam/docs/keys-create-delete). Nunca publique ou envie o arquivo JSON.

Para o n8n, `N8N_API_KEY` é um segredo que você mesmo define; configure o mesmo valor no n8n e no FastAPI. Não é emitido pelo Google. Não é necessário compartilhar esses valores para continuar o desenvolvimento. Reinicie a API depois de alterar `.env`.

## Importar e configurar o workflow n8n

1. Na interface n8n, importe `n8n/smartdesk_workflow.json`.
2. No node **HTTP Request — analisar ticket**, substitua `COLOQUE_AQUI_O_MESMO_N8N_API_KEY_DO_FASTAPI` pelo valor local de `N8N_API_KEY`. O JSON exportado contém apenas o placeholder.
3. A URL `http://api:8000` assume que o n8n e o FastAPI estão na mesma rede Docker e que o serviço da API se chama `api`. Se estiverem em redes diferentes, altere a URL no node.
4. Os seis nodes **Destino configurável** são saídas demonstrativas; edite cada valor para o canal ou destino que sua equipe decidir usar. Eles não enviam notificações.
5. O Webhook está sem autenticação de entrada no arquivo exportado para facilitar a importação local. Configure autenticação no node ou na camada de proxy antes de expor a URL fora do ambiente de desenvolvimento.
6. Para testar, inicie o FastAPI, use o modo de teste do Webhook e envie um POST JSON com `customer_name`, `customer_email` e `message`. O workflow retorna ID, categoria, prioridade, departamento, resumo e a resposta sugerida, marcada para revisão humana.

O n8n encaminha os campos somente para o FastAPI; não acessa o Google Sheets. O workflow exportado fica inativo após importação e não envia mensagens a clientes.

## Limitações do Google Sheets

As buscas e os filtros leem as linhas existentes e são paginados em memória; isso atende uma demonstração pequena, mas não escala como um banco indexado. A verificação e a gravação de uma `Idempotency-Key` não formam uma transação entre processos ou containers. O serviço serializa operações relacionadas dentro da instância, mas implantações com múltiplos workers ainda podem competir. A criação do ticket e a gravação do histórico são duas operações separadas; em falha parcial, o endpoint não confirma sucesso e repetição idempotente tenta completar eventos ausentes. Mudanças de status tentam reverter a célula caso não consigam registrar o evento e verificam se a gravação do evento foi concluída apesar de uma resposta perdida.
