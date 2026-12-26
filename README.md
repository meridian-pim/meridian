# Meridian

English · [简体中文](README.zh-CN.md)

Meridian is a self-hosted, extensible, agent-friendly calendar server with a built-in web interface. Manage your events, tasks, contacts, and time logs, and sync calendars, tasks, and contacts across devices via CalDAV and CardDAV.

[Quick start](#quick-start) · [Sync across devices](#sync-across-devices) · [Use an AI agent](#use-an-ai-agent) · [Docs in Chinese](docs/README.md)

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

I later added overlays and plugins. For example, a plugin can sync classes and assignments from a school’s learning management system. An overlay lets you shorten a class name without missing room changes. [Write a Python plugin](docs/14-plugin-api.md)

## Quick start

To try a release candidate, use the [prerelease images](https://github.com/meridian-pim/meridian/releases) for Linux AMD64 or ARM64. Pin the exact RC tag. Release candidates never update `latest`. Read the upgrade notes and back up the database and its matching `.env` before migrating.

With Docker, Docker Compose, and OpenSSL installed, build Meridian from source. Compose starts PostgreSQL alongside it.

```sh
git clone https://github.com/meridian-pim/meridian.git
cd meridian
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

In `.env`, set `APP_SECRET` to the first random value and `POSTGRES_PASSWORD` to the second. Add `MERIDIAN_IMAGE=meridian:local`.

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --build
```

Open [127.0.0.1:8000](http://127.0.0.1:8000/) on the Docker host to create the first administrator account. Set up an HTTPS reverse proxy before connecting other devices. Back up `.env` along with the database. [Deployment and backups](docs/deployment-operations.md)

## Sync across devices

Create a DAV app password for each device in your account security settings. Enter your server’s HTTPS URL, username, and app password in your CalDAV or CardDAV client. [Client setup](docs/public/clients.md)

## Use an AI agent

Enable MCP and create an MCP token in your account security settings. Configure your agent to use Streamable HTTP at `https://your-domain.example/mcp` with the token as a Bearer credential. Try asking “What’s on my calendar next Thursday?” You can also manage tasks and update contacts.

## Project status and contributions

I use Meridian every day, and it’s changing quickly. I’m still working on the plugin system and ironing out rough edges in the web app. Issues and pull requests are welcome.

If you run into a sync problem, please include the client name, version, and steps to reproduce it. Remove personal details and credentials from screenshots and logs before posting.

[Development guide (Chinese)](DEVELOPMENT.md) · [All screenshots](docs/screenshots/README.md)

## License

[MIT](LICENSE) © 2026 He Xianglong (Loong). Commercial use and forks are welcome.
