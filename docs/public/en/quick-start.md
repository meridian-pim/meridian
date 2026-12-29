# Quick start

English · [简体中文](../quick-start.md) · [User guide](README.md)

For a new instance, use the published [v1.10.0-rc.1 candidate](https://github.com/meridian-pim/meridian/releases/tag/v1.10.0-rc.1) for Linux AMD64 or ARM64. It is a prerelease. Use an isolated database for evaluation. Pin the full tag. This release does not update `latest`.

## First run

Install Git, Docker with Compose, curl and OpenSSL. Use a fresh directory. If you already have an instance, preserve its database and secrets and follow the upgrade steps below.

```sh
git clone https://github.com/meridian-pim/meridian.git
cd meridian
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

Use a private terminal to generate secrets. Put the first random value in `APP_SECRET`. Uncomment `POSTGRES_PASSWORD` and use the second value. Keep both private. Set this line in `.env` once to select the candidate:

```dotenv
MERIDIAN_IMAGE=ghcr.io/meridian-pim/meridian:v1.10.0-rc.1
```

Start the app (`meridian`) and database (`postgres`):

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
docker compose -f docker-compose.yml -f docker-compose.postgres.yml ps
```

If GHCR is unavailable, get the matching architecture archive and `SHA256SUMS` from the release. Verify the checksum, use `docker load`, check the tag and skip pulling the app. You still need the PostgreSQL image.

Keep access local until setup is complete. On the Docker host, open [Meridian](http://127.0.0.1:8000/) and follow `/setup` to create the first administrator. The administrator can then create regular accounts. Check the process and database readiness:

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
```

`/health` checks the process. `/ready` also checks database connectivity. Next, [connect a device](clients.md) or [log time](time.md).

## Try this branch from source

The default candidate contains only the code from its release tag. Check out your chosen revision in a separate clone and prepare a new `.env`. Use an isolated host with ports 5432 and 8000 free. Replace the pull and startup commands with this development build:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local.yml up -d --build
```

This builds `meridian:local` with a separate development database. Keep it away from production data. To upgrade an existing source installation, keep the original project, volumes and database settings. Set `MERIDIAN_IMAGE=meridian:local`, build the chosen checkout with `docker build -t meridian:local .` instead of pulling, then migrate. The local development override changes the database connection.

## Protect your data

1. Terminate HTTPS at a trusted reverse proxy. Keep the application port private.
2. Back up PostgreSQL and the matching `.env` securely. Keep the original `APP_SECRET` to decrypt stored external credentials. Test recovery in isolation. Never run `docker compose down -v` on an instance whose data you need.
3. Stop old app processes before migrating an existing database. RC.1 ends at `0044`. This source requires `0045`. An empty database initializes automatically. With automatic upgrades off by default, run the target version’s migration explicitly for an existing database. For rollback, restore a compatible backup and application together.
4. With an external PostgreSQL server, omit `docker-compose.postgres.yml` and set a container-reachable `DATABASE_URL` for a dedicated database user. Keep PostgreSQL private.

See the operator’s guide in Chinese for [upgrades](../../deployment-operations.md#升级) and [backup and recovery](../../deployment-operations.md#备份与恢复).
