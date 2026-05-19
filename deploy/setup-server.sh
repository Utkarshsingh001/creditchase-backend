#!/bin/bash
# One-time setup on Ubuntu EC2 (run as ubuntu user with sudo)
set -euo pipefail

APP_DIR=/opt/credit-roast
REPO_DIR="${APP_DIR}/backend"

echo "==> Installing system packages..."
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-venv python3-pip nginx git

echo "==> Creating app directories..."
sudo mkdir -p "$APP_DIR" /var/lib/credit-roast
sudo chown -R ubuntu:ubuntu "$APP_DIR" /var/lib/credit-roast

if [ ! -d "$REPO_DIR" ]; then
  echo "ERROR: Copy your backend code to $REPO_DIR first (rsync or git clone)."
  exit 1
fi

cd "$REPO_DIR"

echo "==> Python virtualenv..."
python3 -m venv venv
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install -r requirements.txt -q

if [ ! -f .env ]; then
  echo "==> Create .env from .env.production.example and fill secrets!"
  cp .env.production.example .env
  chmod 600 .env
fi

echo "==> Initializing database..."
./venv/bin/python -c "from database import init_db; init_db(); print('DB ok:', __import__('database').DB_PATH)"

echo "==> Installing systemd service..."
sudo cp deploy/credit-roast-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable credit-roast-api
sudo systemctl restart credit-roast-api

echo "==> Installing nginx config..."
sudo cp deploy/nginx-api.conf /etc/nginx/sites-available/credit-roast-api
sudo ln -sf /etc/nginx/sites-available/credit-roast-api /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx

echo ""
echo "==> Done! Test:"
echo "  curl http://127.0.0.1:8000/api/health"
echo "  curl http://$(curl -s http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || echo 'YOUR_IP')/api/health"
echo ""
echo "Edit $REPO_DIR/.env then: sudo systemctl restart credit-roast-api"
