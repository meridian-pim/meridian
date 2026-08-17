"""断言 Phase 0 覆盖率门槛：formats/ ≥ 90%，domain/resources ≥ 85%。"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _pct(files: dict[str, object], needle: str) -> float:
    covered = 0
    total = 0
    for path, info in files.items():
        normalized = path.replace("\\", "/")
        if needle not in normalized:
            continue
        summary = info["summary"]  # type: ignore[index]
        covered += int(summary["covered_lines"]) + int(summary.get("covered_branches", 0))
        total += int(summary["num_statements"]) + int(summary.get("num_branches", 0))
    if total == 0:
        return 0.0
    return 100.0 * covered / total


def main() -> int:
    report = Path("coverage.json")
    if not report.exists():
        sys.stderr.write("coverage.json 不存在，请先运行 pytest --cov --cov-report=json\n")
        return 1

    files = json.loads(report.read_text(encoding="utf-8"))["files"]
    formats = _pct(files, "/meridian/formats/")
    resources = _pct(files, "/meridian/domain/resources/")
    sys.stdout.write(f"formats/: {formats:.1f}% (need ≥ 90)\n")
    sys.stdout.write(f"domain/resources/: {resources:.1f}% (need ≥ 85)\n")

    ok = True
    if formats < 90:
        sys.stderr.write("formats/ 覆盖率不足\n")
        ok = False
    if resources < 85:
        sys.stderr.write("domain/resources 覆盖率不足\n")
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
