#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${VIRTUAL_ENV:?Activate the existing website Python 3.14 environment first}"
WEBSITE_COMMIT=$(git rev-parse HEAD)
if test -n "$(git status --porcelain -- . ':!Dockerfile')"; then WEBSITE_COMMIT="${WEBSITE_COMMIT}-dirty"; fi
export WEBSITE_COMMIT
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 PYTHONDONTWRITEBYTECODE=1
exec "$VIRTUAL_ENV/bin/python" -m scripts.local_preview "$@"
