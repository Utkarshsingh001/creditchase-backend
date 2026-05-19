#!/bin/bash
# One-command production deploy to AWS EC2
# Usage: cd backend && ./deploy.sh
#
# Requires:
#   - credit-chaser.pem in this folder
#   - .env with GEMINI, S3, ADMIN secrets filled in
set -euo pipefail

# --- Config (override via env vars if needed) ---
EC2_HOST="${EC2_HOST:-54.87.130.254}"
EC2_USER="${EC2_USER:-ubuntu}"
API_DOMAIN="${API_DOMAIN:-api.creditchase.in}"
FRONTEND_DOMAIN="${FRONTEND_DOMAIN:-creditchase.in}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PEM="${PEM:-$SCRIPT_DIR/credit-chaser.pem}"
REMOTE_DIR="/opt/credit-roast/backend"
PUBLIC_URL="https://${API_DOMAIN}"
PUBLIC_URL_FALLBACK="http://${EC2_HOST}"

# --- Colors ---
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log()  { echo -e "${GREEN}==>${NC} $*"; }
warn() { echo -e "${YELLOW}!!${NC} $*"; }
die()  { echo -e "${RED}ERROR:${NC} $*" >&2; exit 1; }

# --- Preflight ---
[[ -f "$PEM" ]] || die "PEM not found: $PEM (place credit-chaser.pem in backend/)"
[[ -f "$SCRIPT_DIR/.env" ]] || die ".env not found. Copy .env.example and fill secrets."
command -v rsync >/dev/null || die "rsync required (brew install rsync)"
command -v ssh >/dev/null   || die "ssh required"
command -v scp >/dev/null   || die "scp required"

chmod 400 "$PEM" 2>/dev/null || true

SSH="ssh -i $PEM -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15"
SCP="scp -i $PEM -o StrictHostKeyChecking=accept-new"
RSYNC_SSH="ssh -i $PEM -o StrictHostKeyChecking=accept-new"
TARGET="${EC2_USER}@${EC2_HOST}"

log "Target: $TARGET"
log "Testing SSH..."
$SSH "$TARGET" "echo ok" >/dev/null || die "Cannot SSH to $TARGET — check PEM and security group (port 22)"

# --- Build production .env locally (temp file) ---
ENV_TMP=$(mktemp)
trap 'rm -f "$ENV_TMP"' EXIT

cat "$SCRIPT_DIR/.env" > "$ENV_TMP"
# Force production paths (strip local overrides)
sed -i.bak -e '/^DATA_DIR=/d' -e '/^FLASK_ENV=/d' -e '/^GUNICORN_BIND=/d' -e '/^CORS_ORIGINS=/d' "$ENV_TMP" 2>/dev/null || \
  sed -i '' -e '/^DATA_DIR=/d' -e '/^FLASK_ENV=/d' -e '/^GUNICORN_BIND=/d' -e '/^CORS_ORIGINS=/d' "$ENV_TMP"
echo 'DATA_DIR=/var/lib/credit-roast' >> "$ENV_TMP"
echo 'FLASK_ENV=production' >> "$ENV_TMP"
echo 'GUNICORN_BIND=127.0.0.1:8000' >> "$ENV_TMP"
echo "CORS_ORIGINS=https://${FRONTEND_DOMAIN},https://www.${FRONTEND_DOMAIN},https://frontend-beta-smoky-12.vercel.app,http://localhost:5173,http://localhost:5174,http://${EC2_HOST}" >> "$ENV_TMP"
rm -f "$ENV_TMP.bak"

# --- Sync code ---
log "Creating remote directory..."
$SSH "$TARGET" "sudo mkdir -p /opt/credit-roast /var/lib/credit-roast && sudo chown -R ubuntu:ubuntu /opt/credit-roast /var/lib/credit-roast"

log "Syncing backend code..."
rsync -avz --delete \
  -e "$RSYNC_SSH" \
  --exclude 'venv/' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.env' \
  --exclude '.env.*' \
  --exclude 'credit_health.db' \
  --exclude '*.pem' \
  --exclude '.git/' \
  "$SCRIPT_DIR/" "$TARGET:$REMOTE_DIR/"

log "Uploading .env..."
$SCP "$ENV_TMP" "$TARGET:$REMOTE_DIR/.env"
$SSH "$TARGET" "chmod 600 $REMOTE_DIR/.env"

# --- Remote setup (idempotent) ---
log "Configuring server (packages, venv, systemd, nginx)..."
$SSH "$TARGET" bash -s <<REMOTE
set -euo pipefail
REMOTE_DIR="/opt/credit-roast/backend"
cd "\$REMOTE_DIR"

echo "  -> apt packages..."
sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  python3 python3-venv python3-pip nginx rsync curl

echo "  -> Python venv + dependencies..."
python3 -m venv venv
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install -r requirements.txt -q

echo "  -> Database..."
set -a && source .env && set +a
./venv/bin/python -c "from database import init_db; init_db(); import database; print('DB:', database.DB_PATH)"

echo "  -> systemd service..."
sudo cp deploy/credit-roast-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable credit-roast-api
sudo systemctl restart credit-roast-api

echo "  -> nginx..."
sudo cp deploy/nginx-api.conf /etc/nginx/sites-available/credit-roast-api
sudo ln -sf /etc/nginx/sites-available/credit-roast-api /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default 2>/dev/null || true
sudo nginx -t
sudo systemctl enable nginx
sudo systemctl reload nginx

echo "  -> Service status..."
sleep 2
sudo systemctl is-active credit-roast-api
sudo systemctl is-active nginx
REMOTE

# --- Health checks ---
log "Health check (on server)..."
$SSH "$TARGET" "curl -sf http://127.0.0.1:8000/api/health | head -c 200; echo"

log "Health check (public HTTPS)..."
if curl -sf --connect-timeout 10 "${PUBLIC_URL}/api/health" >/dev/null 2>&1; then
  echo ""
  curl -s "${PUBLIC_URL}/api/health" | python3 -m json.tool 2>/dev/null || curl -s "${PUBLIC_URL}/api/health"
  echo ""
  log "Deploy successful (HTTPS)!"
elif curl -sf --connect-timeout 10 "${PUBLIC_URL_FALLBACK}/api/health" >/dev/null 2>&1; then
  echo ""
  curl -s "${PUBLIC_URL_FALLBACK}/api/health" | python3 -m json.tool 2>/dev/null || curl -s "${PUBLIC_URL_FALLBACK}/api/health"
  echo ""
  log "Deploy successful (HTTP on IP — enable HTTPS next)"
  warn "DNS: Point api.creditchase.in → ${EC2_HOST}, then:"
  warn "  CERTBOT_EMAIL=you@gmail.com ./setup-ssl.sh"
else
  warn "Public health check failed — check security group (ports 80, 443) and DNS."
  log "Try: curl ${PUBLIC_URL_FALLBACK}/api/health"
  log "Or:  curl ${PUBLIC_URL}/api/health (after SSL)"
fi

echo ""
log "API base:  ${PUBLIC_URL}/api"
log "Frontend:  https://${FRONTEND_DOMAIN}"
log "SSL setup: CERTBOT_EMAIL=you@gmail.com ./setup-ssl.sh"
log "Docs:      ../DOMAIN.md"
echo ""
log "SSH: ssh -i $PEM $TARGET"
log "Logs: ssh -i $PEM $TARGET 'sudo journalctl -u credit-roast-api -f'"
