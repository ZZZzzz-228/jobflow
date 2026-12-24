#!/bin/sh
set -eu

# Apply database migrations before starting the API or worker process.
cd /app
python -m alembic upgrade head

exec "$@"

