#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${VIRTUAL_ENV:?Activate the website Python 3.14 environment first}"
WEBSITE_COMMIT=$(git rev-parse HEAD)
if test -n "$(git status --porcelain -- . ':!Dockerfile')"; then WEBSITE_COMMIT="${WEBSITE_COMMIT}-dirty"; fi
export WEBSITE_COMMIT
exec "$VIRTUAL_ENV/bin/gunicorn" --config gunicorn.conf.py flaskapp.flask_app:app
