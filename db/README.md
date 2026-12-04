# Esquema do banco em SQL

O banco é o PostgreSQL 16, com um schema por serviço (`auth` e `api`) e RLS no schema `api` (ADR 016).

| Arquivo | Conteúdo |
|---|---|
| `postgres/10_roles_e_schemas.sql` | Roles (`nivelo_migracao`, `nivelo_api`, `nivelo_api_sistema`, `nivelo_auth`), schemas e GRANTs de schema. Idempotente. Escrito à mão. |
| `postgres/20_senhas.sh` | Define as senhas das roles a partir das variáveis `NIVELO_*_SENHA`. |
| `001_dominio.sql` | **Gerado** a partir das baselines do Alembic (`0001_baseline_postgres` do auth-service e da API) por `scripts/exportar_sql.sh`: tabelas, índices, constraints, políticas `tenant_isolamento` e GRANTs de cada tabela. Não edite à mão: uma mudança no esquema começa por uma revisão do Alembic (ADR 008). |
| `002_consentimento_marketing.sql` | **Gerado**: `usuarios.aceita_marketing`, `consentimento_em` e `consentimento_versao` (LGPD, Fase 16). |
| `003_refresh_tokens.sql` | **Gerado**: `auth.refresh_tokens` (refresh rotativo, só o hash; ADR 018, Fase 17). |
| `004_logos_de_empresa.sql` | **Gerado**: `api.logos_de_empresa` (logo do relatório no plano Construtora, com RLS; Fase 18). |
| `005_aceite_dos_termos.sql` | **Gerado**: `usuarios.termos_aceitos_em` e `termos_versao` (aceite dos termos e da privacidade; ADR 019, Fase 19). |
| `006_privacidade.sql` | **Gerado**: `api.exportacoes` e `api.exclusoes_de_empresa` (exportação dos dados e exclusão agendada, com RLS; ADR 019, Fase 19). |
| `900_seed_dev.sql` | Dados de desenvolvimento: 2 empresas, cada uma com dono, encarregado, cliente e uma obra, e 3 diários. Escrito à mão. **Nunca em produção.** |

## Banco novo

O container `postgres:16` roda os arquivos de `db/postgres/` sozinho no primeiro boot, se a pasta for montada em `/docker-entrypoint-initdb.d` (ver `docker-compose.dev.yml`). À mão:

```bash
psql -U postgres -d nivelo -f db/postgres/10_roles_e_schemas.sql
NIVELO_MIGRACAO_SENHA=... NIVELO_API_SENHA=... NIVELO_API_SISTEMA_SENHA=... NIVELO_AUTH_SENHA=... \
  POSTGRES_USER=postgres POSTGRES_DB=nivelo bash db/postgres/20_senhas.sh
```

Depois, quem cria as tabelas é o `alembic upgrade head` no boot de cada serviço, com a role `nivelo_migracao` (`MIGRACAO_DATABASE_URL`). Sem o Alembic, aplique o `001_dominio.sql` com a mesma role. Ele cria as tabelas de versão, então depois disso o `alembic upgrade head` não tem nada a aplicar:

```bash
cd backend && python -m app.shared.infrastructure.scripts_sql \
  "postgresql+psycopg://nivelo_migracao:<senha>@<host>/nivelo" ../db/0*.sql
```

## Seed de desenvolvimento

A API aplica o `900_seed_dev.sql` no boot quando `SEED=true` (depois das migrações), com a role `nivelo_migracao`, porque o seed grava nos dois schemas. A RLS forçada vale também para a dona das tabelas, então cada bloco da API define o tenant antes (`set_config`). Com `APP_ENV=production`, o seed se recusa a rodar e o container não sobe. O seed é idempotente (`ON CONFLICT DO NOTHING`). A senha de todos os usuários do seed é `nivelo-dev-123`.

## Conferir tudo

`POSTGRES_URL=postgresql+psycopg://postgres:<senha>@127.0.0.1:5432 scripts/verificar_migracoes.sh` sobe o esquema pelo Alembic e pelo `.sql`, compara os dois (colunas, índices, constraints, políticas, RLS e GRANTs) e aplica o seed duas vezes. O CI roda o mesmo script num PostgreSQL 16.
