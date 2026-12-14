#!/usr/bin/env bash
# Sets up the backend on a fresh Ubuntu 24.04 server, with HTTPS.
# Open ports 22, 80 and 443 on the server, clone this repository there, create backend/.env,
# then run from the repository folder:  bash deploy/setup-server.sh
# Safe to run again, for example after "git pull".
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -f "$REPO/backend/.env" ]; then
  echo "Create $REPO/backend/.env first (copy backend/.env.example and fill it in)."
  exit 1
fi
chmod 600 "$REPO/backend/.env"

sudo apt-get update
sudo apt-get install -y python3-venv caddy curl

# Spare memory on disk, so a small server does not stop the app when memory runs short.
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

cd "$REPO/backend"
python3 -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt
.venv/bin/python get_models.py
.venv/bin/python check_keys.py

sudo tee /etc/systemd/system/hr-interviewer.service >/dev/null <<EOF
[Unit]
Description=HR Interviewer backend
After=network-online.target
Wants=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=$REPO/backend
ExecStart=$REPO/backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable hr-interviewer
sudo systemctl restart hr-interviewer

# A free host name made from the server's address, so that HTTPS works without buying a domain.
HOST="$(curl -fsS https://checkip.amazonaws.com | tr . -).sslip.io"
printf '%s {\n\treverse_proxy 127.0.0.1:8000\n}\n' "$HOST" | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl restart caddy

echo
echo "Backend address: https://$HOST"
echo "In Vercel, set BACKEND_URL to that address and deploy the frontend folder."
echo "Check it with: curl https://$HOST/api/health"
