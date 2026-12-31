# What can I do with Meridian?

English · [简体中文](../product.md) · [User guide](README.md)

Use the web app at `/app` to plan a day, check off a task or [log time](time.md). The current source adds planned and actual tracks, segmented timers and a top bar menu to the basic time records available in `v1.10.0-rc.1`.

[Organize tasks and use Quick create](organize.md) · [Manage credentials and plugins](credentials.md)

## What you can do

- **Calendar and tasks.** Schedule events, set reminders, repeat events and manage tasks with due dates, priorities and tags. Calendar views include month, week, day and agenda. [Connect a CalDAV client](clients.md) to sync events and tasks. Task support varies by client.
- **Contacts.** Manage address books, contact details and photos. Use CardDAV for device sync.
- **Time.** Start a timer or enter a finished session. You can link a record to an event or task or keep it independent. DAV clients do not receive time segments as appointments.
- **History.** Search, tag, import and export records. Review resource history and recover deleted items. Meridian keeps the original iCalendar and vCard data alongside the fields it extracts for display and search.
- **External calendars.** Pull a remote CalDAV calendar or subscribe to ICS. A personal overlay changes your view of a read-only item without writing back to its source. Important contact dates can appear as Highlights.
- **Other entry points.** The daily dashboard is at `/widget`. Use the REST API or, if enabled, a separate MCP token for an agent. See the [agent example](../../../README.md#use-an-ai-agent).
- **Accounts.** Administrators manage accounts and instance settings at `/admin`. Each user manages their own calendars, contacts and sync sources. See **Settings → Personal data** and **External sync**.

## Limits and operator responsibilities

There is no calendar sharing, collaborative editing, invitation management or calendar ACL support. External CalDAV imports are one-way.

Install only reviewed plugins. Legacy code runs in the host process. The current [SDK v2](../../plugin-sdk-v2.md) uses a separate environment and child processes, with no security sandbox. Administrators can require a user component to be enabled. Each user still controls their own grants.

Protect accounts, the database, backups and `APP_SECRET`. The server connects to user-supplied CalDAV and ICS URLs. Restrict outbound access if untrusted users can add sources. See [operations](../../deployment-operations.md) and [known issues](../../known-issues.md) in Chinese.
