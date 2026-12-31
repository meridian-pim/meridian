# Deploy and upgrade Meridian

English · [简体中文](../README.md) · [Documentation](../../README.md)

For a new installation, follow [Quick start](../../public/en/quick-start.md). Use a fresh database. The default Compose image runs RC.1. To try projects and device exchange, follow the source build instructions on that page. Keep the service local while you create the first administrator at `/setup`. Check `/ready` before exposing the HTTPS endpoint.

## Upgrade an existing instance

Record the running image and database revision. Confirm the target build includes the features you use. Pause device uploads and stop the application and workers. Keep the original Compose project and volumes. Back up PostgreSQL and the matching `.env` securely. Test the restore in isolation. You need the original `APP_SECRET` to decrypt stored connection secrets.

For the standard Compose database, pin the target image in the existing configuration. Run these commands in the original deployment directory after taking a backup. For a local image, set `MERIDIAN_IMAGE=meridian:local` and substitute `docker build -t meridian:local .` for the pull step after stopping the service.

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml stop meridian
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull meridian
docker compose -f docker-compose.yml -f docker-compose.postgres.yml run --rm --no-deps meridian meridian migrate
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
docker compose -f docker-compose.yml -f docker-compose.postgres.yml ps
```

RC.1 ends at `0044`. This branch requires `0050`. Check readiness, sign in and open a calendar before resuming device writes.

For rollback, restore the matching image, database backup and keys together. Key rotation, project folders, event or time links to projects and resolved timer conflicts can block downgrades. Earlier revisions discard timer receipts and project links. Recheck credentials and pending device operations after a restore.

[First-run instructions](../../public/en/quick-start.md) · [Recovery commands in Chinese](../../deployment-operations.md#备份与恢复)
