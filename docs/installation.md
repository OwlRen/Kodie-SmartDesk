# Instalação do zero

Procedimento para uma instalação local reproduzível sem depender das chaves ou credenciais desta máquina. O sistema usa `gemini-3.5-flash-lite`, SDK Google `2.34.0`, n8n `3.4.2` e PostgreSQL `18.7`, fixados/configurados pelo repositório. Uma criação real de ticket chama o Gemini e pode gerar custo/cota.

## 1. Pré-requisitos e clone

Instale Docker Engine e Docker Compose v2. O repositório tem um remoto local configurado como `git@github.com:OwlRen/Kodie-SmartDesk.git`; o acesso GitHub deve ser autorizado à sua conta. Se o clone SSH não estiver configurado, use a URL HTTPS do mesmo repositório, se estiver acessível.

```bash
git clone git@github.com:OwlRen/Kodie-SmartDesk.git
cd Kodie-SmartDesk
```

Crie o `.env` apenas se ainda não existir e restrinja as permissões do arquivo:

```bash
if [ ! -e .env ]; then cp .env.example .env; fi
chmod 600 .env
```

Edite `.env` em um editor local. Não imprima seu conteúdo em terminal compartilhado, não o anexe e não o versione. Para gerar cada segredo aleatório, execute o comando separadamente e copie o resultado sem publicá-lo:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

## 2. O que cada credencial significa

| Nome | Quem usa / onde configurar |
|---|---|
| `GEMINI_API_KEY` | Chave Google AI Studio / Gemini Developer API. Fica somente na API. |
| `N8N_API_KEY` | Segredo escolhido pelo responsável; `n8n → FastAPI`, cabeçalho `X-API-Key`. O mesmo valor fica no `.env` e na credencial HTTP Header Auth associada ao node HTTP Request. |
| `N8N_WEBHOOK_SECRET` | Outro segredo escolhido pelo responsável; `FastAPI Web → webhook n8n`, cabeçalho `X-SmartDesk-Webhook-Key`. O mesmo valor fica no `.env` e na credencial HTTP Header Auth associada ao node Webhook. |
| `DATABASE_PASSWORD` | Senha local do usuário `DATABASE_USER` do PostgreSQL do Compose. Não é enviada ao navegador nem ao n8n. |
| `SMARTDESK_OPERATOR_USERNAME` | Nome de login do operador único. Não é uma chave. |
| Senha original do operador | Memorize/guarde em cofre de senhas; use somente no login. Não a coloque no `.env`. |
| `SMARTDESK_OPERATOR_PASSWORD_HASH` | Hash Argon2id gerado a partir da senha original. Copie o hash no `.env`, entre aspas simples para proteger os `$` do Compose. |

`N8N_API_KEY`, `N8N_WEBHOOK_SECRET` e `GEMINI_API_KEY` são credenciais distintas. `N8N_WEBHOOK_URL` é um endereço, não um segredo. O endpoint padrão interno é `http://n8n:5678/webhook/smartdesk-ai`.

Preencha ao menos `GEMINI_API_KEY`, `N8N_API_KEY`, `N8N_WEBHOOK_SECRET`, `DATABASE_PASSWORD` e `SMARTDESK_OPERATOR_USERNAME`. O modelo/timeouts permanecem nos valores do `.env.example`. Em Compose, `DATABASE_HOST` é sobrescrito para `postgres`; dentro da rede, serviços se comunicam pelos nomes `postgres`, `api` e `n8n`, não por `localhost`.

## 3. Gerar o hash Argon2id

Depois de preencher `DATABASE_PASSWORD`, construa a imagem da API e gere o hash sem ecoar a senha digitada:

```bash
docker compose build api
docker compose run --rm --no-deps api python -m app.core.passwords
```

Informe e confirme uma senha com pelo menos 12 caracteres. Copie somente o hash impresso para `SMARTDESK_OPERATOR_PASSWORD_HASH`, entre aspas simples:

```dotenv
SMARTDESK_OPERATOR_PASSWORD_HASH='$argon2id$v=19$...'
```

O exemplo é ilustrativo. Não use o valor literal. Aspas simples impedem que `$` no hash seja interpretado pelo Docker Compose. Não coloque a senha original nesta variável.

## 4. Subir API, banco e n8n

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8000/health
docker compose exec -T api alembic current
```

`docker compose config --quiet` valida sem imprimir o Compose resolvido (que poderia conter valores de ambiente). Na primeira inicialização, a API aguarda o healthcheck PostgreSQL e executa `alembic upgrade head` antes de iniciar Uvicorn. A porta PostgreSQL não é publicada. API e editor n8n escutam apenas no loopback local. Os volumes nomeados `postgres_data` e `n8n_data` persistem entre reinicializações do projeto.

`GET /health` consulta API e PostgreSQL e mostra `gemini: configured/not_configured`; isso não testa a disponibilidade do provedor nem faz uma chamada Gemini.

## 5. Configuração inicial do n8n

Abra `http://localhost:5678` e conclua a criação do usuário proprietário do n8n. Isso é separado do operador SmartDesk. O export do workflow contém nodes e referências a tipos de credenciais, mas não contém os valores das chaves.

Siga [docs/n8n-setup.md](n8n-setup.md) para importar `n8n/smartdesk_workflow.json` e criar/associar:

1. `SmartDesk Webhook Auth`, credencial do tipo HTTP Header Auth, header `X-SmartDesk-Webhook-Key`, valor exatamente igual a `N8N_WEBHOOK_SECRET`.
2. `SmartDesk API Auth`, outra credencial HTTP Header Auth, header `X-API-Key`, valor igual a `N8N_API_KEY`.

Depois de salvar as credenciais e associá-las aos respectivos nodes, ative o workflow. A URL local de produção será `http://localhost:5678/webhook/smartdesk-ai`. A URL de teste é `/webhook-test/smartdesk-ai` e exige o modo “Listen for test event” aberto no editor. Não use a URL test em produção.

## 6. Login e primeiro ticket

Acesse `http://localhost:8000/login`, informe `SMARTDESK_OPERATOR_USERNAME` e a senha original cuja hash está configurada. Se voltar HTTP 503, confira localmente username e hash Argon2id — nunca compartilhe o hash.

Para o primeiro atendimento, abra **Novo atendimento** e use apenas conteúdo sintético. A submissão chama webhook → FastAPI → Gemini e persiste ticket/eventos. O resumo, classificação e rascunho devem ser revisados por pessoa; o sistema não os envia ao cliente. As páginas de busca, detalhe e status não fazem nova análise Gemini.

## 7. Verificações, reinicialização e recuperação

```bash
docker compose ps
curl -fsS http://localhost:8000/health
docker compose exec -T api alembic current
```

Para parar sem eliminar dados/volumes use `docker compose stop`; para iniciar de novo, `docker compose start`. Uma atualização da imagem API pode ser feita com `docker compose up -d --build --no-deps api`. Esta operação reinicia a API e invalida as sessões web em memória, mas não remove volumes.

Não execute `docker compose down -v`, `docker system prune` ou qualquer remoção de volumes em uma instância com dados a preservar.

## 8. Instalação limpa para avaliação

Uma validação isolada pode usar um `COMPOSE_PROJECT_NAME` distinto, `.env` descartável com credenciais fictícias, volumes próprios e portas alternativas. O fluxo descrito em `docs/demo-guide.md` não exige credenciais deste desenvolvedor. A conta n8n, a importação do workflow e o vínculo das credenciais são passos manuais na UI; precisam ser refeitos por cada avaliador.

O repositório ainda não foi publicado por este trabalho. Não faça push ou publicação sem a autorização do proprietário.
