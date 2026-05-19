#!/bin/bash
# Enable HTTPS on EC2 — Let's Encrypt when DNS is ready, else self-signed interim cert
set -euo pipefail

API_DOMAIN="${API_DOMAIN:-api.creditchase.in}"
CERTBOT_EMAIL="${CERTBOT_EMAIL:-admin@creditchase.in}"
SSL_DIR="/etc/ssl/credit-api"
NGINX_SITE="/etc/nginx/sites-available/credit-roast-api"

echo "==> Preparing webroot for ACME..."
sudo mkdir -p /var/www/html/.well-known/acme-challenge
sudo chown -R www-data:www-data /var/www/html 2>/dev/null || sudo chown -R nginx:nginx /var/www/html 2>/dev/null || true

echo "==> Checking DNS: ${API_DOMAIN}..."
SERVER_IP=$(curl -sf --connect-timeout 2 http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || true)
if [[ -z "$SERVER_IP" ]]; then
  SERVER_IP=$(curl -sf --connect-timeout 3 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]' || true)
fi
RESOLVED=$(getent ahostsv4 "$API_DOMAIN" 2>/dev/null | awk '{print $1; exit}' || true)
DNS_OK=false
if [[ -n "$RESOLVED" && -n "$SERVER_IP" && "$RESOLVED" == "$SERVER_IP" ]]; then
  DNS_OK=true
  echo "    DNS OK: ${API_DOMAIN} -> ${RESOLVED}"
else
  echo "    DNS not ready (resolved: ${RESOLVED:-none}, server: ${SERVER_IP})"
  echo "    Add A record: api.creditchase.in -> ${SERVER_IP}"
fi

use_letsencrypt() {
  sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq certbot python3-certbot-nginx
  sudo certbot --nginx \
    -d "$API_DOMAIN" \
    --non-interactive \
    --agree-tos \
    -m "$CERTBOT_EMAIL" \
    --redirect
}

use_selfsigned() {
  echo "==> Creating interim self-signed certificate..."
  sudo mkdir -p "$SSL_DIR"
  sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
    -keyout "${SSL_DIR}/privkey.pem" \
    -out "${SSL_DIR}/fullchain.pem" \
    -subj "/CN=${API_DOMAIN}/O=Credit Chase/C=IN" \
    2>/dev/null

  sudo tee "$NGINX_SITE" >/dev/null <<'NGINX'
# Credit Chase API — HTTPS (self-signed interim; run certbot when DNS is ready)

server {
    listen 80;
    listen [::]:80;
    server_name api.creditchase.in 54.87.130.254;

    location ^~ /.well-known/acme-challenge/ {
        root /var/www/html;
        default_type text/plain;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name api.creditchase.in 54.87.130.254;

    ssl_certificate /etc/ssl/credit-api/fullchain.pem;
    ssl_certificate_key /etc/ssl/credit-api/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_prefer_server_ciphers off;

    client_max_body_size 12M;

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
        proxy_connect_timeout 120s;
        proxy_send_timeout 120s;
    }

    location / {
        return 200 'Credit Chase API (HTTPS) — /api/health\n';
        add_header Content-Type text/plain;
    }
}
NGINX

  sudo ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/credit-roast-api
  sudo rm -f /etc/nginx/sites-enabled/default 2>/dev/null || true
  sudo nginx -t
  sudo systemctl reload nginx
  echo ""
  echo "==> Interim HTTPS enabled (self-signed)."
  echo "    Browsers will warn until you run Let's Encrypt after DNS propagates:"
  echo "    CERTBOT_EMAIL=you@gmail.com API_DOMAIN=api.creditchase.in /tmp/setup-ssl.sh"
}

if [[ "$DNS_OK" == true ]]; then
  echo "==> Requesting Let's Encrypt certificate..."
  if use_letsencrypt; then
    echo ""
    echo "==> Let's Encrypt HTTPS active!"
    curl -sf "https://${API_DOMAIN}/api/health" && echo ""
    exit 0
  fi
  echo "    Certbot failed — falling back to self-signed."
fi

use_selfsigned
echo ""
echo "Test (accept browser warning or use -k):"
echo "  curl -k https://54.87.130.254/api/health"
if [[ "$DNS_OK" == true ]]; then
  echo "  curl -k https://${API_DOMAIN}/api/health"
fi
