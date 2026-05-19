#!/bin/bash
# Run Certbot on EC2 for api.creditchase.in (from your Mac)
# Usage:
#   CERTBOT_EMAIL=you@gmail.com ./setup-ssl.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PEM="${PEM:-$SCRIPT_DIR/credit-chaser.pem}"
EC2_HOST="${EC2_HOST:-54.87.130.254}"
EC2_USER="${EC2_USER:-ubuntu}"
API_DOMAIN="${API_DOMAIN:-api.creditchase.in}"
CERTBOT_EMAIL="${CERTBOT_EMAIL:-}"

[[ -f "$PEM" ]] || { echo "PEM not found: $PEM"; exit 1; }
[[ -n "$CERTBOT_EMAIL" ]] || { echo "Set CERTBOT_EMAIL=your@email.com"; exit 1; }

SSH="ssh -i $PEM -o StrictHostKeyChecking=accept-new ${EC2_USER}@${EC2_HOST}"

echo "==> Uploading SSL setup script..."
scp -i "$PEM" -o StrictHostKeyChecking=accept-new \
  "$SCRIPT_DIR/deploy/setup-ssl.sh" "${EC2_USER}@${EC2_HOST}:/tmp/setup-ssl.sh"

echo "==> Running Certbot on server..."
$SSH "chmod +x /tmp/setup-ssl.sh && API_DOMAIN=$API_DOMAIN CERTBOT_EMAIL=$CERTBOT_EMAIL /tmp/setup-ssl.sh"

echo ""
echo "==> Verify from your Mac:"
if curl -sf "https://${API_DOMAIN}/api/health" | python3 -m json.tool 2>/dev/null; then
  true
else
  curl -sf "https://${API_DOMAIN}/api/health" || echo "(verify failed — wait for DNS or try: curl -k https://${API_DOMAIN}/api/health)"
fi
