#!/usr/bin/env bash
# Run locally on the Forma server. Keep the existing application and DB configuration.
set -euo pipefail
umask 077
cd /opt/dgi
exec 9>.deploy.lock
flock -n 9
export DGI_IMAGE="$(cat current)"
[[ "$DGI_IMAGE" =~ ^dgi:[0-9a-f]{40}$ && -f compose.yaml ]]
for file in compose.override.yaml compose.override.yml forma-search.yml; do
  if [[ -e "$file" || -L "$file" ]]; then echo "Already exists: $file" >&2; exit 1; fi
done
docker compose config --services | grep -qx app
tmp=$(mktemp -d .search.XXXXXX)
trap 'rm -f "$tmp/settings" "$tmp/override"; rmdir "$tmp"' EXIT
cat > "$tmp/settings" <<'SETTINGS'
use_default_settings:
  engines:
    keep_only:
      - yandex

search:
  default_lang: ru-RU
  formats:
    - json

server:
  limiter: false
  public_instance: false
  image_proxy: false

engines:
  - name: yandex
    disabled: false
    timeout: 7.0
SETTINGS
chmod 644 "$tmp/settings"
cat > "$tmp/override" <<'YAML'
services:
  app:
    environment:
      WEB_SEARCH_PROVIDER: searxng
      SEARXNG_BASE_URL: http://searxng:8080
  searxng:
    image: ghcr.io/searxng/searxng:2026.12.12-24d2ed53d
    restart: unless-stopped
    environment:
      FORCE_OWNERSHIP: "false"
YAML
printf '      SEARXNG_SECRET: "%s"\n' "$(openssl rand -hex 32)" >> "$tmp/override"
cat >> "$tmp/override" <<'YAML'
    volumes:
      - ./forma-search.yml:/etc/searxng/settings.yml:ro
    healthcheck:
      test: ["CMD", "/usr/local/searxng/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3).close()"]
      interval: 5s
      timeout: 4s
      retries: 15
YAML
docker compose -f compose.yaml -f "$tmp/override" config --quiet
docker compose -f compose.yaml -f "$tmp/override" pull searxng
mv "$tmp/settings" forma-search.yml
mv "$tmp/override" compose.override.yaml
rollback() {
  docker compose rm -sf searxng || true
  mv compose.override.yaml "$tmp/override"
  mv forma-search.yml "$tmp/settings"
  docker compose up -d --no-deps --wait app
}
trap rollback ERR
docker compose up -d --no-deps --wait searxng
docker compose up -d --no-deps --wait app
docker compose exec -T app python - <<'PY'
import asyncio
from ai_engine.config import AISettings
from tools.web_search import search_web
r = asyncio.run(search_web("Томский государственный университет", AISettings()))
print("Search:", r.status, "pages:", len(r.pages))
raise SystemExit(int(not r.pages))
PY
