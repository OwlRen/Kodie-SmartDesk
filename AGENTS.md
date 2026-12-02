# SmartDesk AI — instruções do repositório

## Escopo

- Siga as etapas do prompt mestre aprovado pelo usuário; não avance etapas sem aprovação explícita.
- Use Google Sheets como persistência nesta versão. Não adicione banco relacional, ORM ou migrações.
- Mantenha chaves e credenciais fora do código e do Git.
- Preserve a separação entre API, schemas, serviços e automação n8n.
- Registre no README as limitações de consistência e concorrência do Google Sheets.

## Desenvolvimento

- Configure dependências em `requirements.txt` e configurações de execução em `.env.example`.
- Execute verificações apropriadas à etapa atual e relate apenas resultados observados.
- Nunca coloque dados reais de clientes ou credenciais em exemplos, logs ou testes.
