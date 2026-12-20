#!/bin/sh
# Verificação externa de saúde (cron na VPS a cada 5 min, ou um monitor como UptimeRobot no mesmo endereço).
# Avisa ALERT_WEBHOOK_URL (Slack, Discord ou Google Chat aceitam {"text": ...}) quando a API não responde.
# crontab: */5 * * * * APP_URL=https://app.tavat.com.br ALERT_WEBHOOK_URL=... /opt/tavat/ops/healthcheck.sh
set -u
URL="${APP_URL:-http://app.localhost:8090}/api/health"
STATE=/tmp/tavat-health.state
if out=$(curl -fsS --max-time 10 "$URL" 2>&1) && echo "$out" | grep -q '"database": *"ok"\|"database":"ok"'; then
  if [ -f "$STATE" ]; then
    rm -f "$STATE"
    [ -n "${ALERT_WEBHOOK_URL:-}" ] && curl -fsS -H 'Content-Type: application/json' \
      -d '{"text":"Tavat: API voltou ao normal"}' "$ALERT_WEBHOOK_URL" >/dev/null
  fi
  exit 0
fi
if [ ! -f "$STATE" ]; then          # avisa uma vez por queda, não a cada 5 minutos
  date -u > "$STATE"
  [ -n "${ALERT_WEBHOOK_URL:-}" ] && curl -fsS -H 'Content-Type: application/json' \
    -d "{\"text\":\"Tavat: API fora do ar ($URL)\"}" "$ALERT_WEBHOOK_URL" >/dev/null
fi
exit 1
