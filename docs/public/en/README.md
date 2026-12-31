# Meridian user guide

English · [简体中文](../README.md)

Already have an account? Open `/app` on your server. Create an event or log a bit of work. If you need an account, ask the administrator.

## Start here

- [See what Meridian does](product.md) or [set up your own instance](quick-start.md).
- [Connect a calendar or address book](clients.md).
- [Compare planned and actual time](time.md) or [find answers](faq.md).
- [Organize tasks and use Quick create](organize.md) · [Manage credentials and plugins](credentials.md)

## Finding older items and adjusting the interface

Open **Trash** to find items by deletion date. The list opens on the last seven days. Choose **All** or **Custom** and apply the filter to look further back. Both dates count, using your account’s default time zone. The same date rules apply to **Logs → Error logs** in the admin console.

Go to **Settings → Appearance → Interface motion** and choose **None**, **Balanced** or **Expressive**. Your browser remembers the choice. If your system requests reduced motion, Meridian turns animations off.

Administrators can edit several values in **System settings** and save them together. Check the prompt for when changes take effect and schedule a restart if required.

## Offline access

While online, go to **Settings → Offline access**, select **Enable offline access**, choose a date range and save. Wait for **Ready** and check the download time and dates on each browser you use. Only enable this on a trusted device. The download includes your contact list.

By default, you get events, tasks and time records for today, the previous three days and the next five days, plus undated tasks. Event and task details cover yesterday through the day after tomorrow. Contact details are optional.

Open **Today** or **Tasks → All** to read your copy. Comments and project filters still need a connection. Wait for the read-only message to disappear before editing. Offline changes are never queued.

If a download fails, reconnect and select **Retry**. Clearing either cache requires a fresh download. To stop automatic downloads, turn off offline access and save.

## Which version am I using?

These pages follow the source tree. The default Compose image, [v1.10.0-rc.1](https://github.com/meridian-pim/meridian/releases/tag/v1.10.0-rc.1), supports basic time tracking. The two tracks, segmented timers and top bar menu require the newer source. Check your own release tag for version-specific instructions.

[Build from source](../../../README.md#quick-start) · [Deployment and recovery](../../deployment-operations.md) · [Implementation status](../../current-state.md) · [Known issues](../../known-issues.md). The maintainer references are in Chinese.

[Upgrade a running instance](../../operations/en/README.md) · [Develop a plugin](../../developers/en/plugins.md)

## License

Meridian uses the [MIT license](../../../LICENSE). See [third-party notices](../../../THIRD-PARTY-NOTICES.md) and the [dependency audit](../../release/dependency-license-audit.md).
