# Connect calendars and contacts

English · [简体中文](../clients.md) · [User guide](README.md)

Use CalDAV for calendars and tasks and CardDAV for contacts. For tasks, check that your client supports `VTODO`. Clients vary in how they handle recurring events, alarms, photos and extensions.

## Create a DAV application password

Sign in on the web. Open **Settings → Password & credentials** (**Settings → Account & security** in RC.1). Create a **DAV application password** for this device. Give it a recognizable label and copy the password immediately into a password manager. You can revoke one device’s password without changing your web password.

Administrators can also run this command in the configured server environment. Set the shell variable `DAV_USER` to the account name first and choose a distinct device label. Both arguments are required.

```bash
meridian create-dav-password --username "$DAV_USER" --label "calendar-client"
```

The command prints the password once to standard output. Use a private terminal without recording, logging or redirection. See `meridian create-dav-password --help` for version-specific options.

## Add the account

1. Add a CalDAV or CardDAV account in your client. Try automatic discovery with `https://<domain>/`.
2. Enter your Meridian username and the new application password. Replace `<domain>` and `<username>` below with the HTTPS host and your username.
3. If discovery fails, use the home URL for your account. If the client needs a specific collection, copy its address from the server instead of guessing its name.

| Client field | URL |
|---|---|
| CalDAV discovery | `https://<domain>/.well-known/caldav` |
| CardDAV discovery | `https://<domain>/.well-known/carddav` |
| Calendar home | `https://<domain>/dav/calendars/<username>/` |
| Address book home | `https://<domain>/dav/addressbooks/<username>/` |

Confirm that the right calendars or address books appear. Add a test entry to a writable collection and verify it in the web app.

## Troubleshoot sync

Use HTTPS and check the certificate. Never put a password in a URL. Try `/compat/` only if the normal `/dav/` path has a specific compatibility issue and your operator recommends it.

Report the client and OS versions, discovery path, sync time and the corresponding HTTP status from the administrator’s DAV logs. Remove credentials, calendar content and contact details. [More help](faq.md)

[Rotate a key or revoke a device](credentials.md)
