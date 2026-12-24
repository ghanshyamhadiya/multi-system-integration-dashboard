#!/bin/sh
# Called only after the first deployment has been bootstrapped on the host.
set -eu
umask 077
cd "$(dirname "$0")"
test -f .env
test -n "${1:-}"
grep -q '^HUB_IMAGE=' .env
export HUB_IMAGE="$1"
docker compose config --quiet
docker compose pull hub
stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p backups
docker compose exec -T hub python migrate.py --backup "/data/before-$stamp.db"
docker compose cp "hub:/data/before-$stamp.db" "backups/$stamp.db"
test -s "backups/$stamp.db"
docker compose exec -T hub python -c "from pathlib import Path; Path('/data/before-$stamp.db').unlink()"
cp .env backups/"$stamp.env"
docker compose up -d --wait --wait-timeout 120
docker compose exec -T hub python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=5).close()"
sed "s|^HUB_IMAGE=.*|HUB_IMAGE=$HUB_IMAGE|" .env > .env.next
mv .env.next .env
