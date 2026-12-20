#!/bin/sh
# Cópia de segurança lógica do banco (pg_dump), além dos backups diários do Supabase Cloud.
# Roda no serviço "backup" do docker-compose.prod.yml: uma vez por dia, guarda BACKUP_KEEP_DAYS dias.
# Uso manual: docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backup once
set -eu

DIR=/backups
KEEP=${BACKUP_KEEP_DAYS:-14}
HOUR=${BACKUP_HOUR_UTC:-6}          # 6h UTC = 3h em Brasília

run_backup() {
  stamp=$(date -u +%Y%m%d-%H%M%S)
  file="$DIR/tavat-$stamp.dump"
  echo "[backup] começando $file"
  # Formato custom: compactado e restaurável por partes (pg_restore). Só os schemas da aplicação e o auth.
  if pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges \
       --schema=platform --schema=identity --schema=organization --schema=workforce --schema=scheduling \
       --schema=billing --schema=marketplace --schema=engagements --schema=reputation --schema=matching \
       --schema=audit --schema=notification --schema=availability --schema=professionals \
       --schema=auth --schema=storage --schema=supabase_migrations \
       --file="$file.partial"; then
    mv "$file.partial" "$file"
    size=$(du -h "$file" | cut -f1)
    echo "[backup] pronto: $file ($size)"
    find "$DIR" -name 'tavat-*.dump' -mtime +"$KEEP" -print -delete
    [ -n "${BACKUP_HEALTHCHECK_URL:-}" ] && wget -q -O /dev/null "$BACKUP_HEALTHCHECK_URL" || true
  else
    rm -f "$file.partial"
    echo "[backup] FALHOU" >&2
    [ -n "${ALERT_WEBHOOK_URL:-}" ] && wget -q -O /dev/null --header 'Content-Type: application/json' \
      --post-data "{\"text\":\"Tavat: backup do banco falhou em $(hostname)\"}" "$ALERT_WEBHOOK_URL" || true
    return 1
  fi
}

if [ "${1:-loop}" = "once" ]; then
  run_backup
  exit $?
fi

while true; do
  now=$(date -u +%H)
  if [ "$now" = "$(printf '%02d' "$HOUR")" ]; then
    run_backup || true
    sleep 3600
  fi
  sleep 300
done
