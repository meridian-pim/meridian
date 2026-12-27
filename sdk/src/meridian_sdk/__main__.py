"""单次调用入口。标准输出只承载协议帧。"""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from meridian_sdk import (
    Connection,
    Context,
    DeviceContext,
    QueryContext,
    Reminder,
    SyncItemInfo,
    UserContext,
)

_output = sys.stdout


def _call(frame: dict[str, object]) -> Any:
    _output.write(json.dumps(frame, allow_nan=False, ensure_ascii=False) + "\n")
    _output.flush()
    return json.loads(sys.stdin.readline())


def _main() -> None:
    sys.stdout = sys.stderr
    request = json.loads(sys.stdin.readline())
    spec = importlib.util.spec_from_file_location(
        "plugin", Path.cwd() / "plugin.py", submodule_search_locations=[str(Path.cwd())]
    )
    if not spec or not spec.loader:
        raise ImportError("插件入口不可用")
    module = importlib.util.module_from_spec(spec)
    sys.modules["plugin"] = module
    spec.loader.exec_module(module)
    callback = getattr(module, request["entry"])
    if "device" in request:
        data = request["device"]
        data["items"] = tuple(
            SyncItemInfo(**{**item, "live_kinds": tuple(item["live_kinds"])})
            for item in data.get("items", [])
        )
        result = callback(DeviceContext(**data))
    elif "payload" in request:
        result = callback(QueryContext(_call), request["payload"])
    else:
        context = UserContext if request["scope"] == "user" else Context
        ctx = context(
            _call,
            request["settings"],
            {k: Connection(**v) for k, v in request["connections"].items()},
        )
        if "reminder" in request:
            callback(ctx, Reminder(**request["reminder"]))
            result = {}
        else:
            result = callback(ctx)
    _output.write(json.dumps({"result": result}, allow_nan=False, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    _main()
