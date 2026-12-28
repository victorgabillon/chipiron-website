"""Cloud Run entry point: one bounded search owner per container."""

import os

bind = f"0.0.0.0:{int(os.environ.get('PORT', '8080'))}"
workers = 1
worker_class = "gthread"
threads = 4
timeout = 30
graceful_timeout = 25
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
