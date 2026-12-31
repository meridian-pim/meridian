# Build a directory plugin

English · [简体中文](../plugins.md) · [Documentation](../../README.md)

## Run the agenda example

Use a clean source checkout, Python 3.13 or later, uv and a prepared project environment. The commands below use a cached build backend. Run them from the repository root with a fresh output directory.

```sh
uv build --offline --wheel sdk --out-dir tmp/sdk-dist
mkdir -p tmp/sdk-example
cp -R sdk/examples/agenda tmp/sdk-example/agenda
dest=tmp/sdk-example/agenda
uv venv --offline --python .venv/bin/python "$dest/.venv"
uv pip install --offline --no-deps --python "$dest/.venv/bin/python" tmp/sdk-dist/meridian_sdk-2.1.0-py3-none-any.whl
"$dest/.venv/bin/python" -m unittest discover -s "$dest"
```

Open the [manifest](../../../sdk/examples/agenda/meridian.toml) and [callback](../../../sdk/examples/agenda/plugin.py) side by side. The manifest requests `tasks.write` for the current user. The callback reads the title from settings, imports the task with the stable source ID `demo-1`, stores the result in user storage and returns a count. Keep that ID when the title changes. Raise an error if a page is missing. External writes need their own retry and receipt handling.

## Load it on a test server

Use a disposable account and an empty local calendar. Put the reviewed files directly under `MERIDIAN_PLUGINS_DIR/agenda/`. Build a fresh POSIX virtual environment at `agenda/.venv` on the destination and install the matching SDK wheel there. Keep each directory name unique because the host uses it to look up grants and data. A worker inherits the service account’s file and network access. Review the code before enabling it.

Restart all server processes. Check the plugin list for loading errors. Enable the plugin for the test user, grant access, choose the calendar and save. Run sync twice. You should find one task. Change the configured title and run sync again to check the mapping.

## Choose an extension

For a project page, start with the [overview](../../../sdk/examples/project_digest/meridian.toml), [board](../../../sdk/examples/project_board/meridian.toml) or [timeline](../../../sdk/examples/project_timeline/meridian.toml). The host renders the page. Request separate grants for details, status changes and milestone edits.

A device client keeps its PAT locally. Verify the account and device using the [identity endpoint](../../plugin-sdk-v2.md#设备-pat-身份自查). Use the [task example](../../../sdk/examples/task_bridge/meridian.toml) to connect one calendar. Before writing a project or tag, [check the current object](../../../sdk/examples/task_catalog/README.md) against the saved ID, binding and version. The client handles external accounts, offline queues and retries. See the [host contract in Chinese](../../plugin-sdk-v2.md#设备待办交换-v1).
