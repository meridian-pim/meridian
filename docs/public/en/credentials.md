# Manage credentials and plugin access

English · [简体中文](../credentials.md) · [User guide](README.md)

These steps use the current source build. RC.1 lists credentials under **Account & security**.

## Set up a device

Open **Settings → Password & credentials**. Use a [DAV application password](clients.md) for a calendar or address book, an MCP token for an MCP client, a widget credential for a dashboard, or a personal access token (PAT) for a plugin client. Give each device its own label and expiry date. Save the key when it appears. Keep widget URLs private too.

Choose **Rotate** on the existing entry to replace its key. Confirm once, copy the new value and update every client using that entry. The old key stops working immediately. Rotation keeps the device ID, grants and expiry date. If the response gets lost, refresh the list, check the key version and rotate again to get a fresh key.

To retire a device, choose **Revoke**. Check its name and type, then choose **Continue revocation**. Type the last four digits of the public ID shown in the dialog and select **Confirm revocation**. A replacement credential gets a new identity. Keep queued changes from the previous device separate.

## Limit MCP access

Choose categories when creating an MCP token. Write includes read. For events, tasks and contacts it also allows deletion. Open **Granted scopes** from the token menu to review or change permissions. Clear all selections and save to disable every tool. Reconnect the client and refresh its tool list after changes.

Enable and authorize a plugin first, then select its tools on the token. A forced-on plugin still requires your consent. After withdrawing consent, grant access again on the token. Older clients and the CLI that omit scopes receive the fixed legacy feature set. Select third-party plugin tools again after upgrading.

### Personal preferences and plugins

Select **Preferences**. Read `preferences_get`, then send its `revision` and only the desired `changes` to `preferences_update`. For example, `{"week_start":1}` selects Monday. Available fields cover language, IANA time zone, week start, overlapping events and time reminder lead (0–1440 minutes). On conflict, read again and check the current values. Refresh the web page to see updates.

Choose **View status**, **Enable or disable**, **Read basic settings** and **Edit basic settings** separately for each plugin. Use the revision from `my_plugins` with `my_plugin_toggle`. Read fields and revision with `my_plugin_settings` before sending partial changes to `my_plugin_update`. Reviewed options currently cover the built-in Example badge and the calendar_tools SDK sample’s display mode and page size. The two sample fields demonstrate saving and reading settings. They do not change the calendar list.

After disabling a plugin, the same toggle grant can enable it again. Grant tool and settings access again separately. Forced-on plugins cannot be toggled. After withdrawing SDK consent, authorize the plugin and token again on the web. Use the web for connections, credentials, devices and changes to unreviewed plugins.

### Business tools

- Select **Projects & hierarchy** for `project_tree`. Add event or task access to filter local resources with `event_projects` or `todo_tree`. Changing membership or parenting requires write access to both categories. Read the version first and refresh on conflicts. Keep IDs and versions as strings. Pass JSON `null` explicitly to detach or move to the root.
- **Time & timers** enables `time_list` and `time_summary`. For example, `{"start":"2026-12-31"}` covers one day in your time zone. An explicit `end` is exclusive. Check `timer_status` for the segment ID and version before pausing, resuming or finishing. Resume returns a new segment. Confirm handoffs on the web. Use a unique `client_token` for each new subtask, manual entry or timer start. Check the result before retrying.
- Trash, tag management and extended search also require reading events, tasks and contacts. Page through `trash_list` by date and use the returned restore tool for one item at a time. Read `tag_catalog` before edits. Renaming requires write access to all three resource types and supports up to 50 writable local resources. Confirm merges, deletions and larger jobs on the web. Check progress with `tag_operation`.
- `search_extended` covers authorized types. Select time read separately to match descriptions. Plugin search requires a separate per-plugin search grant. Only the built-in Example ping is supported, with kind, ID and title on the first page. Reuse the filters with `next_cursor`.

## Connect a plugin

Open **Settings → Plugins**, select the installed plugin and review its grants. To exchange tasks, select a writable local calendar and save. Issue a PAT for the plugin under **Settings → Password & credentials**. Start with read access. Enable each write operation separately when needed. Select the projects and tags the device may read. After approving a new name, select the new object and save before the device can read it.

If you use a Super Productivity (SP) connector, verify the server and account on the device. Confirm each initial match by ID. Review requests to create or rename projects and tags under **Sync requests and conflicts** in your plugin settings. You can discard a conflicting request and start a fresh preview.

Open the handoff panel under Time and check the current device and destination. Compare the running tasks in both apps. SP 21 may start the first unfinished subtask, and its stop command cannot reliably target a specific timer. Verify the active task in SP after confirming a handoff in Meridian. Your client sends commands to SP and retries offline operations. Meridian verifies grants and mappings and stores receipts and conflicts. Check your client’s release notes for supported actions.
