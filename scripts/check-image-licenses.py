"""核对生产镜像中的分发包与经审查的许可证材料。"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from importlib import metadata
from pathlib import Path

AUDIT = Path("/audit")
ROOT = Path("/app")
ASSETS = ROOT / "src/meridian/web/dist/assets"
PYTHON_INVENTORY = Path("docs/release/python-dependency-licenses.json")


def normalize(name: str) -> str:
    """使用 Python 包标准化名称比较分发项。"""
    return re.sub(r"[-_.]+", "-", name).lower()


def require(condition: bool, message: str) -> None:
    """审查不通过时给出具体原因。"""
    if not condition:
        raise ValueError(message)


def main() -> None:
    """校验镜像实际内容及审查清单。"""
    hashes = json.loads((AUDIT / "docs/release/license-text-sha256.json").read_text())
    seen_python: set[str] = set()
    seen_npm: set[str] = set()
    py = json.loads((AUDIT / PYTHON_INVENTORY).read_text())["packages"]
    reviewed = {normalize(x["name"]): x for x in py if x["distribution"] == "runtime"}
    expected = {name for name, x in reviewed.items() if x["selected_for_linux_python313"]}
    found: dict[str, metadata.Distribution] = {}
    for dist in metadata.distributions():
        name = normalize(dist.metadata["Name"])
        if name == "meridian":
            continue
        require(name not in found, f"重复 Python 分发项: {name}")
        found[name] = dist
    require(
        set(found) == expected,
        f"Python 分发项不一致: 未审查={sorted(set(found) - expected)}, 缺失={sorted(expected - set(found))}",
    )
    for name, dist in found.items():
        item = reviewed[name]
        require(dist.version == item["version"], f"Python 版本未审查: {name} {dist.version}")
        require(bool(item["spdx_licenses_reviewed"]), f"Python 缺少许可标识: {name}")
        # 清单仅记录已登记的元数据值，所有运行依赖都须通过许可文本指纹校验。
        require(
            (dist.metadata.get("License-Expression") or dist.metadata.get("License"))
            == item["declared_license_metadata"]
            or item["declared_license_metadata"] is None,
            f"Python 许可元数据变化: {name}",
        )
        docs = item["license_documents_in_environment"]
        require(bool(docs), f"Python 未登记许可证文件: {name}")
        site = Path(str(dist.locate_file("")))
        for doc in docs:
            path = site / doc
            require(
                path.is_file() and path.stat().st_size > 0, f"Python 许可文件缺失: {name} {doc}"
            )
            key = item["name"] + "/" + doc
            seen_python.add(key)
            require(
                hashlib.sha256(path.read_bytes()).hexdigest() == hashes["python"].get(key),
                f"Python 许可文本未审查: {key}",
            )
    npm = json.loads((AUDIT / "docs/release/npm-dependency-licenses.json").read_text())["packages"]
    expected_npm = {x["package_path"]: x for x in npm if x["category"] == "static-runtime"}
    manifest = json.loads((ASSETS / "third-party/THIRD-PARTY-NOTICES.json").read_text())["packages"]
    actual = {x["package_path"]: x for x in manifest}
    require(
        len(actual) == len(manifest) and set(actual) == set(expected_npm),
        "npm 发行清单与审查清单不一致",
    )
    for path, item in actual.items():
        ref = expected_npm[path]
        require(
            (item["name"], item["version"], item["license"])
            == (ref["name"], ref["version"], ref["license"]),
            f"npm 依赖或许可未审查: {path}",
        )
        require(bool(item["license_files"]), f"npm 缺少许可文件: {path}")
        for filename in item["license_files"]:
            file = ASSETS / "third-party/npm" / path / filename
            require(
                file.is_file() and file.stat().st_size > 0, f"npm 许可文件缺失: {path}/{filename}"
            )
            key = path + "/" + filename
            seen_npm.add(key)
            require(
                hashlib.sha256(file.read_bytes()).hexdigest() == hashes["npm"].get(key),
                f"npm 许可文本未审查: {key}",
            )
        override = ref.get("license_text_override")
        if override:
            # 上游发行物自带原文时，文件名可能与构建使用的覆盖文件名不同。
            require(
                any(
                    (ASSETS / "third-party/npm" / path / name).read_bytes()
                    == (AUDIT / override).read_bytes()
                    for name in item["license_files"]
                ),
                f"npm 覆盖文本不匹配: {path}",
            )
        else:
            require(
                set(item["license_files"]) == set(ref["license_files"]),
                f"npm 许可文件清单变化: {path}",
            )
    require(seen_python == set(hashes["python"]), "Python 许可指纹集合不一致")
    require(seen_npm == set(hashes["npm"]), "npm 许可指纹集合不一致")
    source = AUDIT / "frontend/vditor-licenses"
    dest = ASSETS / "vditor/licenses"
    require(
        {p.name for p in source.iterdir()} == {p.name for p in dest.iterdir()},
        "Vditor 许可文件集合不一致",
    )
    for file in source.iterdir():
        require(
            file.is_file()
            and file.stat().st_size > 0
            and file.read_bytes() == (dest / file.name).read_bytes(),
            f"Vditor 许可文件不匹配: {file.name}",
        )
    for filename, reviewed_name in (
        ("highlight.js/LICENSE", "highlight.js-dist-BSD-3-Clause.txt"),
        ("mathjax/LICENSE", "MathJax-Apache-2.0.txt"),
        ("wavedrom/LICENSE.WaveDrom", "WaveDrom-dist-MIT.txt"),
    ):
        require(
            (ASSETS / "vditor/dist/js" / filename).read_bytes()
            == (source / reviewed_name).read_bytes(),
            f"Vditor 原包许可文件不匹配: {filename}",
        )
    for installed, reviewed_file in (
        (ROOT / "LICENSE", AUDIT / "LICENSE"),
        (ROOT / "NOTICE", AUDIT / "NOTICE"),
        (ROOT / "THIRD-PARTY-NOTICES.md", AUDIT / "THIRD-PARTY-NOTICES.md"),
        (ASSETS / "vditor/THIRD-PARTY-NOTICES.md", AUDIT / "THIRD-PARTY-NOTICES.md"),
        (ROOT / "share/licenses" / PYTHON_INVENTORY.name, AUDIT / PYTHON_INVENTORY),
    ):
        require(
            installed.read_bytes() == reviewed_file.read_bytes(), f"镜像许可材料不匹配: {installed}"
        )
    print(
        f"许可证审查通过: Python {len(found)}, npm {len(actual)}, Vditor {len(list(source.iterdir()))}"
    )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        print(f"许可证审查失败: {exc}", file=sys.stderr)
        sys.exit(1)
