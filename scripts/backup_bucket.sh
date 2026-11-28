#!/usr/bin/env bash
# Backup do bucket do Garage (fotos dos diários) para fora da VPS (ADR 017, docs/BACKUP.md).
# Roda no host, pelo cron, em /opt/nivelo.
#
#   scripts/backup_bucket.sh
#
# Um container temporário do rclone entra na rede interna do compose (o Garage não tem porta
# publicada), lê o bucket com a chave da aplicação e sincroniza com $BACKUP_RCLONE_REMOTE/bucket.
# O "sync" espelha o bucket: um objeto apagado no Nivelo sai da cópia na execução seguinte. Para
# guardar versões, ligue o versionamento no destino (docs/BACKUP.md).
set -euo pipefail

cd "$(dirname "$0")/.."
. scripts/carregar_env.sh

: "${BACKUP_RCLONE_REMOTE:?defina BACKUP_RCLONE_REMOTE (ex.: offsite:nivelo-backup)}"
: "${STORAGE_ACCESS_KEY:?}" "${STORAGE_SECRET_KEY:?}"
BACKUP_RCLONE_CONF="${BACKUP_RCLONE_CONF:-/opt/nivelo/rclone.conf}"
bucket="${STORAGE_BUCKET:-nivelo}"

echo "[$(date -Is)] sync do bucket $bucket para $BACKUP_RCLONE_REMOTE/bucket"
# As chaves vão por variável de ambiente do rclone, não pela linha de comando (ps não mostra)
docker run --rm --network "${BACKUP_REDE:-nivelo-interna}" \
  -e RCLONE_CONFIG_GARAGE_TYPE=s3 \
  -e RCLONE_CONFIG_GARAGE_PROVIDER=Other \
  -e RCLONE_CONFIG_GARAGE_ENDPOINT=http://garage:3900 \
  -e RCLONE_CONFIG_GARAGE_REGION=garage \
  -e RCLONE_CONFIG_GARAGE_ACCESS_KEY_ID="$STORAGE_ACCESS_KEY" \
  -e RCLONE_CONFIG_GARAGE_SECRET_ACCESS_KEY="$STORAGE_SECRET_KEY" \
  -v "$BACKUP_RCLONE_CONF:/config/rclone/rclone.conf:ro" \
  rclone/rclone:1.71.2 sync "garage:$bucket" "$BACKUP_RCLONE_REMOTE/bucket"
echo "[$(date -Is)] OK"
