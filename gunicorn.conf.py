import multiprocessing
import os

# Bind locally — Nginx proxies public traffic to this port
bind = os.getenv("GUNICORN_BIND", "127.0.0.1:8000")

# t3.micro (1 GiB): keep workers low
workers = int(os.getenv("GUNICORN_WORKERS", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "2"))
worker_class = "gthread"
worker_connections = 1000
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
keepalive = 5

# Logs
accesslog = os.getenv("GUNICORN_ACCESS_LOG", "-")
errorlog = os.getenv("GUNICORN_ERROR_LOG", "-")
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")

# Process naming
proc_name = "credit-roast-api"

# Restart workers after requests to limit memory leaks on small instances
max_requests = 500
max_requests_jitter = 50
