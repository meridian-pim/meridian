"""离线阅读清单。只在独立测试账号中演练完整快照。"""

from hashlib import sha256

from meridian_sdk import TaskFields, UserContext


def publish(ctx: UserContext, books: list[tuple[str, str]], *, complete: bool) -> dict[str, int]:
    """完整性由上游分页协议确认，提交前拒绝空集、重复编号和缺失标题。"""
    if not complete or not books:
        raise ValueError("阅读清单不完整或为空")
    rows: dict[str, TaskFields] = {}
    for key, title in books:
        uid = "reading-book-" + key.strip()
        if not key.strip() or not title.strip() or uid in rows:
            raise ValueError("阅读清单数据无效")
        rows[uid] = TaskFields(summary=title.strip())
    account = sha256(b"offline-library:reader-1").hexdigest()
    conflicts = ctx.apply_snapshot("books", f"{account}:all", rows)
    return {"processed": len(rows), "conflicts": conflicts}


def sync(ctx: UserContext) -> dict[str, int]:
    """使用本地固定的完整清单，同一来源与编号可重复同步。"""
    if ctx.settings["writable_calendars"]:
        if not ctx.settings["calendar_books"]:
            return {"skipped": 1}
    elif not str(ctx.settings["calendar_books_name"]).strip():
        return {"skipped": 1}
    return publish(ctx, [("42", "阅读第一章")], complete=True)
