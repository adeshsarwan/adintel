#!/bin/bash
# First-boot setup for the AdIntel niche finder on a small Ubuntu 24.04 Compute Engine VM.
# Used as the VM's startup script. Safe to run on every boot: the full install runs once,
# later boots only pull the latest code on the branch and restart the app.
set -euo pipefail

BRANCH="${ADINTEL_BRANCH:-feature/niche-finder}"
DOMAIN="${ADINTEL_DOMAIN:-adintel.pubhub.tech}"
ADMIN_EMAIL="${ADINTEL_ADMIN_EMAIL:-adesh@thebesads.com}"
HOME_DIR=/opt/adintel
APP_DIR=$HOME_DIR/app
VENV=$HOME_DIR/venv
MARK=/var/lib/adintel-bootstrap.done
log() { echo "[adintel-bootstrap] $*"; }

if [ -f "$MARK" ]; then
  log "already installed; updating code and restarting"
  sudo -u adintel git -C "$APP_DIR" pull --ff-only origin "$BRANCH" || log "git pull failed; keeping current code"
  sudo -u adintel "$VENV/bin/pip" install -q -r "$APP_DIR/requirements.txt" || true
  install -m 755 "$APP_DIR/scripts/adintel-set-password" "$APP_DIR/scripts/adintel-set-proxy" /usr/local/bin/ || true
  systemctl restart adintel
  exit 0
fi

export DEBIAN_FRONTEND=noninteractive

# 2 GB swap: an e2-small has 2 GB of memory, and Chromium plus PostgreSQL can exceed it briefly.
if [ ! -f /swapfile ]; then
  log "adding swap"
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

log "installing packages"
apt-get update -q
apt-get install -y -q git python3-venv python3-pip postgresql caddy openssl

id adintel >/dev/null 2>&1 || useradd --system --create-home --home-dir "$HOME_DIR" --shell /bin/bash adintel
if [ ! -d "$APP_DIR/.git" ]; then
  log "cloning $BRANCH"
  sudo -u adintel git clone -b "$BRANCH" https://github.com/adeshsarwan/adintel "$APP_DIR"
fi

log "python environment and Chromium"
[ -x "$VENV/bin/python" ] || sudo -u adintel python3 -m venv "$VENV"
sudo -u adintel "$VENV/bin/pip" install -q --upgrade pip
sudo -u adintel "$VENV/bin/pip" install -q -r "$APP_DIR/requirements.txt"
"$VENV/bin/playwright" install-deps chromium
sudo -u adintel "$VENV/bin/playwright" install chromium

if [ ! -f "$APP_DIR/.env" ]; then
  log "database and secrets"
  DB_PASS=$(openssl rand -hex 20)
  SESSION_SECRET=$(openssl rand -hex 32)
  ADMIN_PASS=$(openssl rand -base64 18 | tr -d '/+=')
  sudo -u postgres psql -v ON_ERROR_STOP=1 -q <<SQL
DO \$\$ BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'adintel') THEN
    ALTER ROLE adintel WITH LOGIN PASSWORD '$DB_PASS';
  ELSE
    CREATE ROLE adintel WITH LOGIN PASSWORD '$DB_PASS';
  END IF;
END \$\$;
SQL
  sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='adintel'" | grep -q 1 || sudo -u postgres createdb -O adintel adintel
  ADMIN_HASH=$(printf '%s' "$ADMIN_PASS" | sudo -u adintel "$VENV/bin/python" "$APP_DIR/main.py" hash-password --password-stdin)
  umask 077
  cat > "$APP_DIR/.env" <<ENV
DATABASE_URL=postgresql://adintel:$DB_PASS@localhost/adintel
ADINTEL_ADMIN_EMAIL=$ADMIN_EMAIL
ADINTEL_ADMIN_PASSWORD_HASH='$ADMIN_HASH'
ADINTEL_SESSION_SECRET=$SESSION_SECRET
ADINTEL_HOST=127.0.0.1
ADINTEL_PORT=8765

PI_LANDING_CRAWL=1
PI_CRAWL_DEFAULT_COUNTRY=
PI_CRAWL_OBSERVE_SECONDS=20
PI_CRAWL_BLOCK_MEDIA=1
PI_CRAWL_HEADLESS=1
PI_STORY_PIPELINE=0

# Residential proxy: fill these in, then run: sudo systemctl restart adintel
PI_PROXY_SERVER=
PI_PROXY_USERNAME=
PI_PROXY_PASSWORD=
PI_PROXY_USERNAME_TEMPLATE={username}
ENV
  chown adintel:adintel "$APP_DIR/.env"
  printf '%s\n' "$ADMIN_PASS" > /root/adintel-admin-password.txt
  chmod 600 /root/adintel-admin-password.txt
  umask 022
fi

log "migrations"
sudo -u adintel bash -c "cd '$APP_DIR' && '$VENV/bin/python' main.py migrate"

install -m 755 "$APP_DIR/scripts/adintel-set-password" /usr/local/bin/adintel-set-password
install -m 755 "$APP_DIR/scripts/adintel-set-proxy" /usr/local/bin/adintel-set-proxy

cat > /etc/systemd/system/adintel.service <<UNIT
[Unit]
Description=AdIntel niche finder
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=adintel
WorkingDirectory=$APP_DIR
ExecStart=$VENV/bin/python main.py serve --host 127.0.0.1 --port 8765
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/caddy/Caddyfile <<CADDY
$DOMAIN {
  encode gzip
  reverse_proxy 127.0.0.1:8765
}
CADDY

systemctl daemon-reload
systemctl enable --now adintel
systemctl restart caddy
touch "$MARK"
log "done: https://$DOMAIN (certificate is issued once DNS points here)"
