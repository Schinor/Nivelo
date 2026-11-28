#!/usr/bin/env bash
# Backup do PostgreSQL do Nivelo (ADR 017, docs/BACKUP.md). Roda no host, pelo cron, em /opt/nivelo.
#
#   scripts/backup_postgres.sh
#
# 1. pg_dump -Fc do banco nivelo, pelo container do compose (o banco não tem porta publicada);
# 2. confere que o arquivo abre (pg_restore --list);
# 3. guarda em $BACKUP_DIR/diario; aos domingos copia também para $BACKUP_DIR/semanal;
# 4. retenção: os 7 diários e os 4 semanais mais novos;
# 5. copia a pasta para fora da VPS com o rclone ($BACKUP_RCLONE_REMOTE, ex.: offsite:nivelo-backup),
#    usando o rclone.conf de $BACKUP_RCLONE_CONF. Sem BACKUP_RCLONE_REMOTE, avisa e para com erro:
#    backup que só existe na VPS não conta.
#
# Variáveis (do .env do servidor ou do ambiente): BACKUP_DIR (padrão /opt/nivelo/backups),
# BACKUP_RCLONE_REMOTE, BACKUP_RCLONE_CONF (padrão /opt/nivelo/rclone.conf), COMPOSE_FILE.
set -euo pipefail

cd "$(dirname "$0")/.."
. scripts/carregar_env.sh

BACKUP_DIR="${BACKUP_DIR:-/opt/nivelo/backups}"
BACKUP_RCLONE_CONF="${BACKUP_RCLONE_CONF:-/opt/nivelo/rclone.conf}"
compose=(docker compose -f "${COMPOSE_FILE:-docker-compose.yml}")
hoje="$(date +%F)"
arquivo="$BACKUP_DIR/diario/nivelo-$hoje.dump"

mkdir -p "$BACKUP_DIR/diario" "$BACKUP_DIR/semanal"
chmod 700 "$BACKUP_DIR"

echo "[$(date -Is)] pg_dump do banco nivelo"
"${compose[@]}" exec -T postgres pg_dump -U postgres -d nivelo -Fc > "$arquivo.parcial"
"${compose[@]}" exec -T postgres pg_restore --list < "$arquivo.parcial" > /dev/null
mv "$arquivo.parcial" "$arquivo"
echo "  $(du -h "$arquivo" | cut -f1) em $arquivo"

if [ "$(date +%u)" = "7" ]; then
  cp "$arquivo" "$BACKUP_DIR/semanal/"
fi

manter() {  # manter <pasta> <quantos>: apaga os mais antigos (o nome tem a data, então a ordem é a do nome)
  find "$1" -maxdepth 1 -name 'nivelo-*.dump' | sort -r | tail -n +"$(( $2 + 1 ))" | xargs -r rm -f
}
manter "$BACKUP_DIR/diario" 7
manter "$BACKUP_DIR/semanal" 4

if [ -z "${BACKUP_RCLONE_REMOTE:-}" ]; then
  echo "ERRO: BACKUP_RCLONE_REMOTE vazio; o backup ficou só na VPS" >&2
  exit 1
fi
echo "[$(date -Is)] cópia para $BACKUP_RCLONE_REMOTE/postgres"
docker run --rm \
  -v "$BACKUP_DIR:/backup:ro" \
  -v "$BACKUP_RCLONE_CONF:/config/rclone/rclone.conf:ro" \
  rclone/rclone:1.71.2 sync /backup "$BACKUP_RCLONE_REMOTE/postgres"
echo "[$(date -Is)] OK"
