# Frequently asked questions

English · [简体中文](../faq.md) · [User guide](README.md)

## How do I sign in for the first time?

There is no default account. The first administrator uses `/setup` on a new instance, then creates other accounts. Use the username and web password from your administrator. [Quick start](quick-start.md)

## Why does my calendar app reject the password?

Create a separate DAV application password in **Settings → Password & credentials** (**Account & security** in RC.1). You can revoke it independently. Check the HTTPS hostname, certificate and reverse proxy support for WebDAV methods. Try the [home URL](clients.md) if discovery fails. Neither `/app` nor `/admin` is a DAV endpoint.

## What if I forget my web password?

Contact your instance administrator. A DAV password cannot sign you in on the web. Keep the database and instance key intact. Running setup again will not reset your password.

## Can we share or edit a calendar together?

Accounts are separate. Calendar sharing, invitations and calendar access control lists are not available. Managing accounts does not give an administrator a calendar-sharing interface.

## Do changes go back to an external CalDAV account?

No. Remote CalDAV calendars and ICS subscriptions bring data into Meridian for viewing. Personal overlays on read-only sources stay local.

## Is the database volume enough for recovery?

Keep an independent database dump, for example with `pg_dump`, and securely back up the matching `.env`. Test restoring them on an isolated instance. The Compose volume is live storage. See [recovery instructions in Chinese](../../deployment-operations.md#备份与恢复).

## What if I lose APP_SECRET?

You may lose access to encrypted external service credentials. Restore the key that matches the database backup. A newly generated key cannot decrypt existing secrets.

## Are plugins sandboxed?

Legacy plugins run inside Meridian. [SDK v2](../../plugin-sdk-v2.md) in the current source uses a separate virtual environment and a subprocess per call. This isolates dependencies and some failures. It does not prevent access to files or networks available to the operating system account. Install only trusted code. A forced user component still requires the user’s own grants, which they can revoke.

## Why can’t I pause a timer?

The default `v1.10.0-rc.1` image has basic time records. Pause, resume and split require the newer source. See [Time tracking](time.md).

## Which clients and platforms can I use?

Choose CalDAV for events, a client with CalDAV `VTODO` support for tasks, and CardDAV for contacts. See [client setup](clients.md). RC.1 has Linux AMD64 and ARM64 images. Validate each client before relying on it.

## How do I report a problem?

Open a [GitHub issue](https://github.com/meridian-pim/meridian/issues) with the server version, client and OS versions, steps and redacted diagnostics. Leave out passwords, tokens, event content and contact details.

[Plugin permissions and device access](credentials.md)
