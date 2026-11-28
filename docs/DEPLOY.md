# Deploy na VPS

Produção numa VPS própria (ADR 017): um `docker-compose.yml` só do Nivelo em `/opt/nivelo`, com o Caddy na frente (Cloudflare antes dele) e PostgreSQL 16 com RLS (ADR 016). O passo a passo da stack do professor, usado até a P2, está em `git show bcbb117:docs/DEPLOY.md`.

## Checklist

| # | Passo | Feito |
|---|---|---|
| 1 | Servidor endurecido (`docs/SERVIDOR.md` 1 a 6): SSH só por chave, ufw com 22/80/443, fail2ban, atualizações automáticas, Docker | ☐ |
| 2 | Cloudflare: DNS com proxy, SSL Full (strict), certificado de origem em `/opt/nivelo/certs` (`docs/SERVIDOR.md` 7) | ☐ |
| 3 | `/opt/nivelo/.env` preenchido, `chmod 600` | ☐ |
| 4 | Repositório: variáveis `VPS_HOST`, `VPS_USUARIO`, `NIVELO_DOMINIO` e secrets `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS` | ☐ |
| 5 | Primeiro deploy pelo GitHub Actions; todos os containers `healthy` | ☐ |
| 6 | Teste de fumaça: landing com certificado válido, `/health/ready` 200, cadastro, obra, diário com foto, publicar | ☐ |
| 7 | Stripe em modo de teste no domínio novo, checkout de ponta a ponta (`docs/STRIPE.md` 4) | ☐ |
| 8 | Backup rodando no cron e uma restauração testada (`docs/BACKUP.md`) | ☐ |
| 9 | Monitor externo no `/health/ready` (`docs/SERVIDOR.md` 9) | ☐ |
| 10 | `nmap` de fora: só 22, 80 e 443 | ☐ |
| 11 | `docker stats`: todos os containers abaixo do próprio limite | ☐ |
| 12 | Virada (abaixo) | ☐ |

## 1. O `.env` de produção

Em `/opt/nivelo/.env`, com os nomes do `.env.example`. O mínimo para subir:

| Variável | Valor |
|---|---|
| `NIVELO_DOMINIO` | o domínio, sem `https://` |
| `POSTGRES_SENHA`, `NIVELO_MIGRACAO_SENHA`, `NIVELO_API_SENHA`, `NIVELO_API_SISTEMA_SENHA`, `NIVELO_AUTH_SENHA` | `openssl rand -hex 32` cada uma |
| `SECRET_KEY`, `LOG_INTERNAL_TOKEN`, `AUTH_INTERNAL_TOKEN`, `PROMETHEUS_PROXY_PASSWORD`, `GRAFANA_ADMIN_PASSWORD`, `GARAGE_RPC_SECRET` | `openssl rand -hex 32` cada uma |
| `STORAGE_ACCESS_KEY` | `GK` + `openssl rand -hex 12` (o Garage exige `GK` e 24 caracteres hexadecimais) |
| `STORAGE_SECRET_KEY` | `openssl rand -hex 32` |
| `ADMIN_EMAIL`, `ADMIN_SENHA_INICIAL` | o admin da plataforma, criado no primeiro boot; troque a senha no primeiro login |
| `SMTP_*`, `EMAIL_FROM` | o relay de e-mail (Brevo na Fase 16); vazio = nenhum e-mail sai |
| `STRIPE_*` | modo de teste (`docs/STRIPE.md`) |
| `BACKUP_RCLONE_REMOTE` | o destino do backup (`docs/BACKUP.md`) |

O `IMAGE_TAG` é escrito pelo deploy. As URLs do banco são montadas pelo compose a partir das senhas, e o banco nasce com `db/postgres/` no primeiro boot.

> **As senhas das roles só valem no primeiro boot do banco.** Trocar uma `NIVELO_*_SENHA` depois exige `ALTER ROLE ... PASSWORD` no PostgreSQL também (`docs/SERVIDOR.md` 8), senão o serviço não conecta.

## 2. Como o deploy acontece

A cada push na `main` com o CI verde, o job `deploy` do `.github/workflows/ci-cd.yml`:

1. copia `docker-compose.yml`, `caddy/`, `db/postgres/` e `scripts/` para `/opt/nivelo`;
2. grava `IMAGE_TAG=sha-<commit>` no `.env`;
3. roda `docker compose pull` e `docker compose up -d --wait`. As migrações rodam no boot de cada serviço (`alembic upgrade head`, com a role `nivelo_migracao`); se uma falhar, o container não sobe e o `--wait` derruba o job;
4. confere `https://<domínio>/health/ready`.

Sem a variável `VPS_HOST` no repositório, o job é pulado.

### Voltar para a versão anterior

```bash
cd /opt/nivelo
sed -i '/^IMAGE_TAG=/d' .env && echo 'IMAGE_TAG=sha-<commit anterior>' >> .env
docker compose pull && docker compose up -d --wait
```

Se a versão nova aplicou uma migração, restaure o dump de antes dela (`docs/BACKUP.md`). O código antigo não conhece o esquema novo.

## 3. Primeiro deploy

1. Passos 1 a 4 do checklist.
2. Rode o workflow (um push na `main` ou **Actions → CI/CD → Re-run** do último).
3. Na VPS: `cd /opt/nivelo && docker compose ps`. Todos `healthy`.
4. Teste de fumaça no navegador: `https://<domínio>/` abre a landing com o cadeado; cadastro → obra → diário com foto → publicar.
5. Entre com o `ADMIN_EMAIL` e troque a senha.

## 4. Virada (saída da stack do professor)

A produção começa limpa (ADR 017): as contas e assinaturas da stack antiga eram de teste.

1. **Dump final da stack do professor**, conferido e guardado fora do repositório (procedimento em `git show bcbb117:docs/DEPLOY.md`, passo 0).
2. **DNS** do domínio apontando para a VPS (passo 2 do checklist).
3. **Deploy e teste de fumaça** (seção 3), mais o checkout de teste do Stripe no domínio novo.
4. **README** com a URL nova.
5. **Stripe:** desative o destino de webhook antigo (`docs/STRIPE.md` 4).
6. **Desligue a stack antiga só depois do ok do professor.** Os links das evidências da P2 apontam para o subdomínio dele.
