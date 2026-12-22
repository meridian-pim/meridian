"""插件身份。id 等于目录名。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
PLUGIN_API_VERSION = 1

PluginOrigin = Literal["in-tree", "dir"]
PluginFailureMode = Literal["strict", "skip"]


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginInfo:
    id: str
    name: str
    version: str
    origin: PluginOrigin
    path: Path
