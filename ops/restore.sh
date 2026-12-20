#!/bin/sh
# Restaura uma cópia num banco VAZIO (homologação ou um projeto novo do Supabase). Nunca rode contra produção.
# Uso: TARGET_URL=postgresql://... ./ops/restore.sh backups/tavat-20261220-060000.dump
set -eu
[ -n "${TARGET_URL:-}" ] || { echo "defina TARGET_URL (o banco de destino)"; exit 1; }
[ -f "${1:-}" ] || { echo "informe o arquivo .dump"; exit 1; }
case "$TARGET_URL" in
  *"${PROD_DB_HOST:-__nunca__}"*) echo "TARGET_URL parece ser produção. Abortado."; exit 1 ;;
esac
echo "Restaurando $1 em $(echo "$TARGET_URL" | sed 's#//[^@]*@#//***@#')"
pg_restore --dbname="$TARGET_URL" --no-owner --no-privileges --clean --if-exists --single-transaction "$1"
echo "Pronto. Confira: select count(*) from platform.tenants;"
