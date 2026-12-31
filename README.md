# Meridian

English · [简体中文](README.zh-CN.md)

Meridian is a self-hosted, extensible, agent-friendly calendar server with a built-in web interface. Manage your events, tasks, contacts, and time logs, and sync calendars, tasks, and contacts across devices via CalDAV and CardDAV.

[User guide](docs/public/en/README.md) · [Quick start](#quick-start) · [Sync across devices](#sync-across-devices) · [Track time](docs/public/en/time.md) · [Use an AI agent](#use-an-ai-agent) · [Maintainer docs in Chinese](docs/README.md)

[Projects and Quick create](docs/public/en/organize.md) · [Credentials and plugins](docs/public/en/credentials.md) · [Upgrade a server](docs/operations/en/README.md) · [Build a plugin](docs/developers/en/plugins.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/en/week-dark.png">
  <img alt="Personal events and a school timetable in week view" src="docs/screenshots/en/week-light.png" width="100%">
</picture>

<details>
<summary>More screenshots · Today, event details, and time tracking</summary>

**Today’s agenda and tasks**

![Today’s agenda and tasks](docs/screenshots/en/today.png)

**Event details, comments, and timer**

![Event details, comments, and timer](docs/screenshots/en/event.png)

**Time logged throughout the day**

![Time logged throughout the day](docs/screenshots/en/time.png)

</details>

## Why I built Meridian

I wanted a free, open-source calendar I could host on its own, with CalDAV support and a web app I enjoyed using. I couldn’t find one that fit, so I built Meridian. [Full story in Chinese](docs/why-meridian.zh-CN.md)

I later added overlays and plugins. For example, a plugin can sync classes and assignments from a school’s learning management system. An overlay lets you shorten a class name without missing room changes. [Write a Python plugin](docs/developers/en/plugins.md)

## Quick start

RC.1 includes basic time tracking. [Side-by-side tracks, pause and the timer menu](docs/public/en/time.md) require the current source. Start with an empty database and complete setup privately on the Docker host.

For an existing instance, keep its database and keys and follow the [upgrade steps](docs/deployment-operations.md#升级). For a fresh install in a new directory, use the published [v1.10.0-rc.1 release candidate](https://github.com/meridian-pim/meridian/releases/tag/v1.10.0-rc.1). Compose defaults to `ghcr.io/meridian-pim/meridian:v1.10.0-rc.1` for Linux AMD64 and ARM64. The `latest` tag is currently unavailable.

Install Git, Docker, Docker Compose, and OpenSSL. The following commands get the deployment files. Compose starts PostgreSQL alongside Meridian.

```sh
git clone https://github.com/meridian-pim/meridian.git
cd meridian
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

In `.env`, set `APP_SECRET` to the first value. Uncomment `POSTGRES_PASSWORD` and set it to the second. Pin the image in `.env` as shown below. This also works with older Compose files that default to `latest`.

```dotenv
MERIDIAN_IMAGE=ghcr.io/meridian-pim/meridian:v1.10.0-rc.1
```

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
```

Open [127.0.0.1:8000](http://127.0.0.1:8000/) on the Docker host to create the first administrator account. Set up an HTTPS reverse proxy before connecting other devices. Before upgrading, read the release notes and back up the database and its matching `.env`. [Deployment and backups](docs/deployment-operations.md)

<details>
<summary>Build an unreleased branch from source</summary>

The release candidate contains the code shipped with that tag. To try unreleased changes, check out the desired branch in a separate clone, prepare a fresh `.env` as above, and use the command below in place of the pull and startup commands. It builds `meridian:local` and starts a development database. Use a separate Docker host if you already run Meridian. Ports 5432 and 8000 must be free.

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local.yml up -d --build
```

For an existing source installation, keep your project directory, database configuration, and `MERIDIAN_IMAGE=meridian:local`. The base file no longer defines `build`. Follow the [upgrade steps](docs/deployment-operations.md#升级), replacing the image pull with `docker build -t meridian:local .`.

</details>

## Sync across devices

Create a DAV app password for each device under **Settings → Password & credentials** (**Account & security** in RC.1). Enter your server’s HTTPS URL, username, and app password in your CalDAV or CardDAV client. [Client setup](docs/public/en/clients.md)

## Use an AI agent

Enable MCP and create an MCP token on the same credentials page. Configure your agent to use Streamable HTTP at `https://your-domain.example/mcp` with the token as a Bearer credential. Try asking “What’s on my calendar next Thursday?” You can also manage tasks and update contacts.

## Project status and contributions

I use Meridian every day, and it’s changing quickly. I’m still working on the plugin system and ironing out rough edges in the web app. Issues and pull requests are welcome.

If you run into a sync problem, please include the client name, version, and steps to reproduce it. Remove personal details and credentials from screenshots and logs before posting.

[Development guide (Chinese)](DEVELOPMENT.md) · [All screenshots](docs/screenshots/README.md)

## License

[MIT](LICENSE) © 2026 He Xianglong (Loong). Commercial use and forks are welcome.
