#!/bin/sh
set -eu

# Run schema migrations before serving so every deploy starts on the latest revision.
python -m alembic upgrade head

exec uvicorn orion_api.main:app --host 0.0.0.0 --port "${PORT:-10000}"
