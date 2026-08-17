"""对外绝对 URL 拼接。

DAV href 本身仍是站内绝对路径；只有拼 ``server.base_url`` /
``server.dav_base_url`` 时才走这里，以便下一请求读到新快照。
"""

from __future__ import annotations


def join_public_url(base: str, path: str = "") -> str:
    """把注册表里的对外基址和站内路径拼成绝对 URL。

    ``base`` 不含末尾斜杠；``path`` 空或 ``/`` 时只返回基址。
    """
    root = base.rstrip("/")
    if not path or path == "/":
        return root
    if not path.startswith("/"):
        return f"{root}/{path}"
    return f"{root}{path}"
