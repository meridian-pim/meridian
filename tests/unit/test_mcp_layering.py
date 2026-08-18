"""验收：MCP 适配层不得 import sqlalchemy 或 meridian.db。"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_MCP_ROOT = Path(__file__).resolve().parents[2] / "src" / "meridian" / "mcp"
_FORBIDDEN_ROOTS = ("sqlalchemy", "meridian.db")


def _is_forbidden(module: str) -> bool:
    return any(module == root or module.startswith(f"{root}.") for root in _FORBIDDEN_ROOTS)


def _imports_in(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return found


def test_mcp_package_has_no_sqlalchemy_or_db_imports() -> None:
    offenders: list[str] = []
    for path in sorted(_MCP_ROOT.rglob("*.py")):
        for module in _imports_in(path):
            if _is_forbidden(module):
                rel = path.relative_to(_MCP_ROOT.parent.parent.parent)
                offenders.append(f"{rel}: {module}")
    assert offenders == [], "MCP adapter imported persistence modules:\n" + "\n".join(offenders)
