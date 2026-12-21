# CEE deployment and upgrade bundle

This directory holds the deployment-shaped artifacts for the CEE API and durable worker. They are
examples, not a claim of a production-hardened deployment: Docker build and container startup are
not exercised by the CI workflows in this repository.

## Services

- `api` — `create_production_app_from_env()` (Bearer session authentication; no development identity).
- `worker` — `cee-worker` with `cee.acquisition.handlers:register_handlers` (acquisition + extraction).
- `mysql` — MySQL 8.4 with a persistent named volume.
- `artifacts` volume — local artifact storage. Set `CEE_STORAGE_BACKEND=s3` and the `CEE_S3_*`
  variables to use the S3-compatible adapter instead.

## First run

```sh
docker compose -f deploy/docker-compose.yml build
docker compose -f deploy/docker-compose.yml up -d mysql
docker compose -f deploy/docker-compose.yml run --rm api alembic upgrade head
docker compose -f deploy/docker-compose.yml up -d api worker
```

Provision the first identity with the operator CLI (run inside the API container or any host with
the backend dependencies and `CEE_DATABASE_URL`):

```sh
python -m cee.identity.provision create-user --username alice --password '<strong-password>'
python -m cee.identity.provision ensure-tenant --tenant-id tenant-1 --name 'Example tenant'
python -m cee.identity.provision grant-membership --user-id usr-... --tenant-id tenant-1 --role owner
```

Users then call `POST /auth/login` with `{username, password, tenant_id}` and send
`Authorization: Bearer <session_token>`. Roles are `owner`, `admin`, `member` (write access) and
`viewer` (read-only). Sessions are revocable via `POST /auth/logout`; only token hashes are stored.

## Upgrade

1. Take a tenant backup: `python -m cee.backup create --tenant-id tenant-1 --destination /backups/<stamp>`.
2. Run `deploy/upgrade.sh` (or `alembic upgrade head`) once before starting new API/worker processes.
3. Start the new API and worker, then check `/health` and `/metrics`.
4. Rollback: restore the previous release and, if the schema changed, apply the matching Alembic
   downgrade only after a verified backup. The backup service restores case data and artifact bytes;
   identity/session/activity tables are deployment administration data and are not part of that backup.

The monitoring endpoint `/metrics` is Prometheus text with request counts, duration sums, in-flight
requests, and 5xx error totals. Each response also carries an `X-CEE-Request-ID` header that matches
the `reference` field of activity-log entries.
