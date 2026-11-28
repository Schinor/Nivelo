# Backup e restauração

O que precisa de backup na VPS (ADR 017):

| O quê | Onde mora | Script | Frequência |
|---|---|---|---|
| Banco (`auth` e `api`) | volume `postgres-data` | `scripts/backup_postgres.sh` | diário, 03:15 |
| Fotos dos diários | volumes do Garage (bucket `STORAGE_BUCKET`) | `scripts/backup_bucket.sh` | diário, 03:45 |
| `.env`, `certs/` | `/opt/nivelo` | à mão, num gerenciador de senhas | quando mudar |

Redis (eventos de auditoria do log-service), Prometheus e Grafana não entram: são recriáveis. O histórico de prova do diário (revisões, comentários, eventos de domínio na `outbox`) fica no banco.

## Destino fora da VPS

Os dois scripts copiam para um remote do `rclone` (`BACKUP_RCLONE_REMOTE`, ex.: `offsite:nivelo-backup`). O remote é configurado uma vez em `/opt/nivelo/rclone.conf` (`chmod 600`):

```bash
docker run --rm -it -v /opt/nivelo/rclone.conf:/config/rclone/rclone.conf rclone/rclone:1.71.2 config
```

Use um provedor S3 compatível com outra conta (Backblaze B2, Cloudflare R2, Wasabi) ou a sua máquina por SFTP. Ligue o versionamento (ou o "object lock") no bucket de destino: o `sync` espelha a origem, e um objeto apagado no Nivelo some da cópia na execução seguinte. Sem `BACKUP_RCLONE_REMOTE`, o backup do banco falha de propósito: cópia que só existe na VPS não conta.

## Retenção

`backup_postgres.sh` guarda em `/opt/nivelo/backups` os **7 diários** mais novos e, aos domingos, uma cópia em `semanal/`, onde ficam os **4** mais novos. A pasta inteira é sincronizada com o destino.

## Agendamento (cron do host)

```bash
crontab -e   # como o usuário nivelo
```

```cron
15 3 * * * cd /opt/nivelo && scripts/backup_postgres.sh >> /opt/nivelo/backups/backup.log 2>&1
45 3 * * * cd /opt/nivelo && scripts/backup_bucket.sh >> /opt/nivelo/backups/backup.log 2>&1
```

**Confirme:** no dia seguinte, `tail /opt/nivelo/backups/backup.log` termina com `OK` nos dois, e o destino tem `postgres/diario/nivelo-<data>.dump` e `bucket/`.

## Restaurar

### Teste (toda semana, sem tocar na produção)

```bash
cd /opt/nivelo && scripts/testar_restauracao.sh             # o diário mais novo
cd /opt/nivelo && scripts/testar_restauracao.sh <arquivo>   # um dump específico
```

O script sobe um `postgres:16.15` temporário, cria as roles (`db/postgres/10_roles_e_schemas.sql`), restaura o dump e mostra a contagem de linhas das tabelas principais. Compare com a produção:

```bash
docker compose exec -T postgres psql -tA -U postgres -d nivelo \
  -c "SELECT (SELECT count(*) FROM auth.usuarios), (SELECT count(*) FROM api.obras), (SELECT count(*) FROM api.diarios)"
```

Anote a data do teste: o checklist de lançamento (Fase 19) pede uma restauração testada na última semana.

### De verdade (perda do banco)

1. Pare quem escreve: `docker compose stop api auth-service`.
2. Baixe o dump do destino, se o da VPS se perdeu: `rclone copy offsite:nivelo-backup/postgres/diario/nivelo-<data>.dump /opt/nivelo/backups/`.
3. Restaure por cima (o `--clean` apaga e recria cada objeto):

   ```bash
   docker compose exec -T postgres pg_restore -U postgres -d nivelo --clean --if-exists --exit-on-error \
     < /opt/nivelo/backups/diario/nivelo-<data>.dump
   ```

   Se o volume do banco se perdeu inteiro, o container recria as roles e os schemas no primeiro boot (`db/postgres/`) e o comando acima restaura o resto.
4. Suba de novo: `docker compose up -d`. O `alembic upgrade head` do boot não tem nada a aplicar se o dump for da mesma versão do código.
5. Confira `/health/ready` e as contagens.

### Fotos

```bash
docker run --rm --network nivelo-interna \
  -e RCLONE_CONFIG_GARAGE_TYPE=s3 -e RCLONE_CONFIG_GARAGE_PROVIDER=Other \
  -e RCLONE_CONFIG_GARAGE_ENDPOINT=http://garage:3900 -e RCLONE_CONFIG_GARAGE_REGION=garage \
  -e RCLONE_CONFIG_GARAGE_ACCESS_KEY_ID="$STORAGE_ACCESS_KEY" -e RCLONE_CONFIG_GARAGE_SECRET_ACCESS_KEY="$STORAGE_SECRET_KEY" \
  -v /opt/nivelo/rclone.conf:/config/rclone/rclone.conf:ro \
  rclone/rclone:1.71.2 copy offsite:nivelo-backup/bucket "garage:$STORAGE_BUCKET"
```
