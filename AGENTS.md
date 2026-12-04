# SmartDesk AI — instruções do repositório

## Escopo

- Siga as etapas do prompt mestre aprovado pelo usuário; não avance etapas sem aprovação explícita.
- Use PostgreSQL como persistência exclusiva de tickets e eventos nesta versão.
- Use SQLAlchemy 2.x, Psycopg 3 assíncrono e migrações versionadas Alembic.
- Mantenha credenciais fora do código e do Git.
- Preserve a separação entre API, schemas, serviços, repositórios e automação n8n.
- Mantenha a criação do ticket/eventos e atualização/status-evento em transações atômicas.
- Não importe o histórico da planilha original sem aprovação explícita.

## Desenvolvimento

- Configure dependências em `requirements.txt` e execução em `.env.example`.
- Use `gemini-3.5-flash-lite` como modelo padrão; preserve `google-genai==2.34.0`, `generate_content`, `response_json_schema`, `TicketAnalysis`, `ThinkingLevel.LOW` e timeout Gemini de 60 segundos, salvo nova aprovação explícita.
- Execute verificações apropriadas à etapa atual e relate apenas resultados observados.
- Use PostgreSQL real isolado para testes de integração; não use SQLite para simular comportamentos PostgreSQL.
- Nunca coloque dados reais de clientes ou credenciais em exemplos, logs ou testes.
- Mantenha a autenticação da UI (sessão/CSRF) separada da autenticação `X-API-Key` n8n→API e do `X-SmartDesk-Webhook-Key` API web→webhook.
- O frontend só chama rotas web protegidas; nunca envie chaves, hash de senha, URL secreta ou conteúdo `.env` ao navegador.
- Reutilize serviços/repositórios SQLAlchemy existentes; status e eventos permanecem na mesma transação.
- Não registre credenciais, conteúdo de sessão nem mensagens completas ou termos de pesquisa de clientes.
- Sessões web e rate limit são em memória para uma instância/worker; documente essa limitação e não adicione Redis ou outro serviço sem aprovação.
- Criação web deve usar webhook n8n, autenticação de entrada separada e a mesma chave de idempotência em retries após resultado desconhecido.
- Não altere n8n 3.4.2, Gemini/modelo/timeouts existentes, persistência ou workflow sem aprovação explícita.

## Pendências para a Etapa 5

- Avaliar consistência dos critérios de prioridade e refinar a distinção entre dúvida, reclamação e solicitação.
- Evitar pedidos desnecessários de documentos financeiros sensíveis ou promessas de estorno, prazo e ações ainda não realizadas.
- Não sugerir que o cliente forneça senha, código de autenticação ou número completo de cartão.
- As respostas geradas são sempre para revisão humana.
