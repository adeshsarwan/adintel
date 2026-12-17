# Running the niche finder on Google Compute Engine

One small VM runs the app, the scans and the browser crawler. PostgreSQL can run on the same VM to start with; move it to Cloud SQL later if you want managed backups.

## 1. Create the VM

Suggested starting point:

- Machine type: `e2-standard-2` (2 vCPU, 8 GB). Chromium needs the memory; one crawl runs at a time.
- Region: `southamerica-east1` (São Paulo) keeps latency low for Brazilian and Argentine pages. Any region works, because the residential proxy decides the visitor's country.
- Image: Ubuntu 24.04 LTS, 30 GB disk.
- Firewall: no public port is needed. Reach the dashboard through an SSH tunnel (below) or put nginx with HTTPS in front, as in `docs/VPS_DEPLOYMENT.md`.

```bash
gcloud compute instances create adintel-niche-finder \
  --zone=southamerica-east1-a --machine-type=e2-standard-2 \
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
  --boot-disk-size=30GB
gcloud compute ssh adintel-niche-finder --zone=southamerica-east1-a
```

## 2. Install

```bash
sudo apt-get update
sudo apt-get install -y git python3-venv postgresql
sudo -u postgres createuser --pwprompt adintel
sudo -u postgres createdb -O adintel adintel

sudo mkdir -p /opt/adintel && sudo chown "$USER" /opt/adintel
git clone -b feature/niche-finder https://github.com/adeshsarwan/adintel /opt/adintel
cd /opt/adintel
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
sudo .venv/bin/playwright install-deps chromium
.venv/bin/playwright install chromium
cp .env.example .env && chmod 600 .env
```

Edit `.env`:

```text
DATABASE_URL=postgresql://adintel:PASSWORD@localhost/adintel
PI_PROXY_SERVER=http://gate.your-provider.example:PORT
PI_PROXY_USERNAME=...
PI_PROXY_PASSWORD=...
PI_PROXY_USERNAME_TEMPLATE=   # copy the country-targeting format from the provider dashboard
ADINTEL_ADMIN_PASSWORD_HASH=  # python main.py hash-password --password-stdin
ADINTEL_SESSION_SECRET=       # python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then:

```bash
.venv/bin/python main.py migrate
.venv/bin/python main.py crawl-url --url "https://example.com" --country BR   # checks Chromium + proxy
```

The `crawl-url` output shows `"proxy_used": true` when the proxy is in use, and `"status": "captured"` when the page loaded.

## 3. Run as a service

`/etc/systemd/system/adintel.service`:

```ini
[Unit]
Description=AdIntel niche finder
After=network-online.target postgresql.service

[Service]
User=YOUR_USER
WorkingDirectory=/opt/adintel
ExecStart=/opt/adintel/.venv/bin/python main.py serve --host 127.0.0.1 --port 8765
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now adintel
```

Open the dashboard from your laptop through an SSH tunnel:

```bash
gcloud compute ssh adintel-niche-finder --zone=southamerica-east1-a -- -L 8765:127.0.0.1:8765
# then browse http://127.0.0.1:8765
```

## Proxy traffic

With media blocked, a landing page plus its redirects usually uses around 1–2 MB, so 10,000 pages a month is roughly 10–20 GB of residential traffic. Watch the provider's usage page during the first scans and adjust `PI_CRAWL_OBSERVE_SECONDS` (longer catches more ad refreshes and bids, and uses a little more traffic).
