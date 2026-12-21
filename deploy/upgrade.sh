#!/usr/bin/env sh
# Upgrade the CEE schema before starting the new API/worker processes.
# Run with the same CEE_DATABASE_URL and release checkout as the services.
set -eu
alembic upgrade head
alembic current
