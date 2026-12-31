# Manage credentials and plugin access

English · [简体中文](../credentials.md) · [User guide](README.md)

These steps use the current source build. RC.1 lists credentials under **Account & security**.

## Set up a device

Open **Settings → Password & credentials**. Use a [DAV application password](clients.md) for a calendar or address book, an MCP token for an MCP client, a widget credential for a dashboard, or a personal access token (PAT) for a plugin client. Give each device its own label and expiry date. Save the key when it appears. Keep widget URLs private too.

Choose **Rotate** on the existing entry to replace its key. Confirm once, copy the new value and update every client using that entry. The old key stops working immediately. Rotation keeps the device ID, grants and expiry date. If the response gets lost, refresh the list, check the key version and rotate again to get a fresh key.

To retire a device, choose **Revoke**. Check its name and type, then choose **Continue revocation**. Type the last four digits of the public ID shown in the dialog and select **Confirm revocation**. A replacement credential gets a new identity. Keep queued changes from the previous device separate.

## Limit MCP access

Choose categories when creating an MCP token. Write includes read and delete. Open **Granted scopes** from the token menu to review or change permissions. Clear all selections and save to disable every tool. Reconnect the client and refresh its tool list after changes.

Enable and authorize a plugin first, then select its tools on the token. A forced-on plugin still requires your consent. After withdrawing consent, grant access again on the token. Older clients and the CLI that omit scopes receive the fixed legacy feature set. Select third-party plugin tools again after upgrading.

## Connect a plugin

Open **Settings → Plugins**, select the installed plugin and review its grants. To exchange tasks, select a writable local calendar and save. Issue a PAT for the plugin under **Settings → Password & credentials**. Start with read access. Enable each write operation separately when needed. Select the projects and tags the device may read. After approving a new name, select the new object and save before the device can read it.

If you use a Super Productivity (SP) connector, verify the server and account on the device. Confirm each initial match by ID. Review requests to create or rename projects and tags under **Sync requests and conflicts** in your plugin settings. You can discard a conflicting request and start a fresh preview.

Open the handoff panel under Time and check the current device and destination. Compare the running tasks in both apps. SP 21 may start the first unfinished subtask, and its stop command cannot reliably target a specific timer. Verify the active task in SP after confirming a handoff in Meridian. Your client sends commands to SP and retries offline operations. Meridian verifies grants and mappings and stores receipts and conflicts. Check your client’s release notes for supported actions.
