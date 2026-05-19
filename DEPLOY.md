# Backend production deploy — AWS EC2

**Instance:** `credit-chase` · **IP:** `54.87.130.254` · **API:** `https://api.creditchase.in/api` · **Site:** `https://creditchase.in`

See **[DOMAIN.md](../DOMAIN.md)** for DNS + HTTPS setup.

## One-command deploy

```bash
cd backend
chmod 400 credit-chaser.pem    # first time only
./deploy.sh
```

That's it. The script will:
- SSH to EC2
- Upload all code (rsync)
- Upload your local `.env` (with production paths added)
- Install Python, Nginx, Gunicorn, systemd
- Start the API and run health checks

Override host: `EC2_HOST=1.2.3.4 ./deploy.sh`

---

## Architecture on server

```
Internet :80 → Nginx → 127.0.0.1:8000 → Gunicorn → Flask app
                              ↓
                    SQLite (/var/lib/credit-roast/)
                    S3 (credit-roast-reports-prod)
                    Gemini API
```

Frontend is separate — point its `/api` proxy to `http://54.87.130.254/api` or your domain later.

---

## 1. EC2 security group (verify)

| Port | Purpose |
|------|---------|
| 22 | SSH |
| 80 | HTTP (Nginx → API) |
| 443 | HTTPS (after Certbot) |

Do **not** open port 8000 publicly.

---

## Prerequisites

- `backend/credit-chaser.pem` (gitignored)
- `backend/.env` with Gemini, S3, and admin secrets

Add your frontend URL to `CORS_ORIGINS` in `.env` when the UI is deployed.

## Verify

```bash
curl http://54.87.130.254/api/health
```

Expected: `"status":"ok"`, `"s3_enabled":true`

---

## Useful commands

```bash
sudo systemctl status credit-roast-api
sudo systemctl restart credit-roast-api
sudo journalctl -u credit-roast-api -f
sudo tail -f /var/log/nginx/error.log
```

---

## HTTPS (recommended)

```bash
sudo apt install certbot python3-certbot-nginx -y
sudo certbot --nginx -d yourdomain.com
```

Update `CORS_ORIGINS` to `https://yourdomain.com`.

---

## IAM role (optional, safer than keys in .env)

1. EC2 → Instance → Actions → Security → Modify IAM role  
2. Attach role with S3 `PutObject`/`GetObject` on `credit-roast-reports-prod/reports/*`  
3. Remove `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from `.env`  
4. `sudo systemctl restart credit-roast-api`

---

## Re-deploy after code changes

```bash
cd backend && ./deploy.sh
```

---

## Frontend connection (when ready)

Set frontend API base URL to:

```
http://54.87.130.254/api
```

Or with domain + HTTPS:

```
https://api.yourdomain.com
```

Add that origin to `CORS_ORIGINS` in backend `.env`.
