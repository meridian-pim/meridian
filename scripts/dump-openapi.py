#!/usr/bin/env python
"""把 FastAPI 的 OpenAPI 文档导出成 JSON 文件。

不经过 HTTP，因此 CI 与本地都不需要先起后端、连数据库。
用法：``python scripts/dump-openapi.py <输出路径>``
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: dump-openapi.py <输出路径>", file=sys.stderr)
        return 2

    from meridian.core.config import Settings
    from meridian.main import create_app

    # 不读 .env：生成类型不应依赖本机密钥或数据库是否可达。
    settings = Settings(
        database_url="postgresql+asyncpg://meridian:meridian@localhost:5432/meridian",
        app_secret="0" * 64,
        db_preflight=False,
        scheduler_enabled=False,
    )
    document = create_app(settings).openapi()

    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
