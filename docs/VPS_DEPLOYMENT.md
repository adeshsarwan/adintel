# AdIntel VPS Deployment

## Target

- Public URL: `https://adintel.pubhub.tech`
- App checkout: `/var/www/adintel-publisher-intelligence`
- Vexulor checkout: `/var/www/adintel-vexulor-site`
- App host: `127.0.0.1`
- App port: `8765`
- Systemd service: `adintel-publisher-intelligence.service`
- nginx site config: `/etc/nginx/sites-available/adintel.pubhub.tech`

## Production Environment

Create `/var/www/adintel-publisher-intelligence/.env` on the VPS only. Keep it mode `600` and never commit it.

Required variables:

```text
DATABASE_URL=

OPENAI_API_KEY=
OPENAI_STORY_MODEL=gpt-4o-mini

VEXULOR_SITE_REPO=/var/www/adintel-vexulor-site
VEXULOR_BASE_URL=https://vexulor.site

ADINTEL_ADMIN_EMAIL=adesh@thebesads.com
ADINTEL_ADMIN_PASSWORD_HASH=
ADINTEL_SESSION_SECRET=

ADINTEL_HOST=127.0.0.1
ADINTEL_PORT=8765
```

Generate the password hash without storing plaintext in Git:

```bash
cd /var/www/adintel-publisher-intelligence
.venv/bin/python main.py hash-password --password-stdin
```

Paste the resulting hash into `ADINTEL_ADMIN_PASSWORD_HASH`. Generate a session secret with:

```bash
python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(48))
PY
```

## Install Or Update

```bash
cd /var/www/adintel-publisher-intelligence
git fetch origin
git checkout feature/pi-v2-vexulor-publishing
git pull --ff-only origin feature/pi-v2-vexulor-publishing
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py migrate
.venv/bin/python main.py validate
```

Do not run `reset-data` on the production database unless explicitly requested.

## Vexulor Publishing Checkout

```bash
cd /var/www/adintel-vexulor-site
git status --short
git pull --ff-only origin main
```

The AdIntel service user must be able to modify and push generated `dist/` changes in this repository using an existing secure GitHub authentication method, such as a deploy key or configured Git credentials.

## systemd

Unit file:

```ini
[Unit]
Description=AdIntel Publisher Intelligence operator console
After=network.target

[Service]
Type=simple
WorkingDirectory=/var/www/adintel-publisher-intelligence
EnvironmentFile=/var/www/adintel-publisher-intelligence/.env
ExecStart=/var/www/adintel-publisher-intelligence/.venv/bin/python main.py serve --host 127.0.0.1 --port 8765
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Apply:

```bash
sudo systemctl daemon-reload
sudo systemctl enable adintel-publisher-intelligence.service
sudo systemctl restart adintel-publisher-intelligence.service
sudo systemctl status adintel-publisher-intelligence.service
journalctl -u adintel-publisher-intelligence.service -n 100 --no-pager
```

## nginx

Back up any existing `adintel.pubhub.tech` config before editing:

```bash
sudo cp /etc/nginx/sites-available/adintel.pubhub.tech /etc/nginx/sites-available/adintel.pubhub.tech.backup_$(date +%Y%m%d_%H%M%S)
```

Proxy target:

```text
http://127.0.0.1:8765
```

Required proxy headers:

```nginx
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
```

Validate before reload:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## Smoke Tests

```bash
curl -I http://127.0.0.1:8765/health
curl -I https://adintel.pubhub.tech
```

Browser checks:

- Anonymous request opens `/login`.
- Login succeeds with the configured operator account.
- Dashboard loads.
- Creative Gallery, Landing Pages, Stories, Campaigns, Topics, Scan Runs, and Pipeline Status load.
- Logout returns to login.

## Rollback

Application rollback:

```bash
cd /var/www/adintel-publisher-intelligence
git log --oneline -5
git checkout <previous-good-sha>
.venv/bin/python main.py migrate
sudo systemctl restart adintel-publisher-intelligence.service
```

nginx rollback:

```bash
sudo cp /etc/nginx/sites-available/adintel.pubhub.tech.backup_<timestamp> /etc/nginx/sites-available/adintel.pubhub.tech
sudo nginx -t
sudo systemctl reload nginx
```

Logs:

```bash
journalctl -u adintel-publisher-intelligence.service -n 200 --no-pager
sudo tail -n 100 /var/log/nginx/error.log
```
