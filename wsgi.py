"""Production WSGI entrypoint for Gunicorn."""
from main import app

application = app
