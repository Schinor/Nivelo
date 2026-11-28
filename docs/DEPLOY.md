# Deploy

> **Provisório (Fase 14).** Desde a Fase 14 as imagens do Nivelo usam só o PostgreSQL 16 com RLS
> (ADR 016) e não sobem mais na stack do professor. O deploy na VPS própria é escrito na Fase 15.

## Stack do professor (Atividade 10 e P2)

O passo a passo do deploy no Portainer, com backup, troca de variáveis e caminho de volta, fica no
commit da P2:

```bash
git show bcbb117:docs/DEPLOY.md
```

A stack do professor continua no ar como estava nesse commit, até o ok dele para desligar (Fase 15).
**Não faça Pull and redeploy nela com imagens novas**: se ela puxa a tag `latest`, fixe o `IMAGE_TAG`
no `sha-` da P2 antes, senão os containers não sobem.

## Variáveis do banco (PostgreSQL)

Cada serviço conecta com a própria role (ver `db/README.md` e `.env.example`):

| Variável | Role | Quem usa |
|---|---|---|
| `DATABASE_URL` | `nivelo_api` | API, nas requisições (sujeita à RLS) |
| `DATABASE_URL_SISTEMA` | `nivelo_api_sistema` | API, nas sessões sem tenant (painel admin, webhook do Stripe, relay da outbox) |
| `AUTH_DATABASE_URL` | `nivelo_auth` | auth-service (no container, vira `DATABASE_URL`) |
| `MIGRACAO_DATABASE_URL` | `nivelo_migracao` | `alembic upgrade head` no boot dos dois serviços e o seed de desenvolvimento |

Formato: `postgresql+psycopg://<role>:<senha>@<host>:5432/nivelo`. O banco novo nasce com
`db/postgres/` (roles, schemas e senhas pelas variáveis `NIVELO_*_SENHA`).

## Backup e restauração (rascunho até a Fase 15)

```bash
pg_dump -Fc -U postgres -d nivelo -f nivelo-$(date +%F).dump          # cópia
pg_restore -U postgres -d nivelo_restaurado --no-owner nivelo-AAAA-MM-DD.dump   # num banco novo
```

O script com retenção, a cópia para fora da VPS e o teste de restauração são da Fase 15 (`docs/BACKUP.md`).
