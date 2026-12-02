# SmartDesk AI

Base inicial do sistema de classificação e organização de atendimentos descrito no desafio técnico.

## Estado atual

O projeto está na Etapa 2: a estrutura da API, schemas, autenticação e rotas estão implementados. Gemini, Google Sheets e o workflow n8n serão conectados nas etapas seguintes; os endpoints de tickets informam indisponibilidade até essas integrações existirem.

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

## API implementada nesta etapa

- `GET /`: metadados da aplicação.
- `GET /health`: disponibilidade da API e estado atual das integrações.
- `/api/v1/tickets`: rotas para análise, listagem, consulta, atualização de status e eventos. Exigem `X-API-Key`; o serviço retorna `503` até as integrações Gemini e Google Sheets serem conectadas.

Os testes básicos da API podem ser executados com `pytest` após instalar as dependências.
