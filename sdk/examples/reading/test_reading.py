"""在独立安装的 SDK 中验证全量提交与拒绝路径。"""

from unittest import TestCase
from unittest.mock import patch

from meridian_sdk import TaskFields
from meridian_sdk.testing import user_context
from plugin import publish, sync


class ReadingTest(TestCase):
    """按个人日历配置约定一次快照调用。"""

    def test_sync(self) -> None:
        """冲突数从宿主返回，不把尝试数当成实际写入数。"""
        ctx = user_context(settings={"writable_calendars": True, "calendar_books": 7})
        with patch.object(ctx, "apply_snapshot", return_value=1) as apply:
            self.assertEqual(sync(ctx), {"processed": 1, "conflicts": 1})
            stream, source, rows = apply.call_args.args
            self.assertEqual(stream, "books")
            self.assertRegex(source, r"^[a-f0-9]{64}:all$")
            self.assertEqual(rows, {"reading-book-42": TaskFields(summary="阅读第一章")})

    def test_skip(self) -> None:
        """两种模式均可通过留空目标停用本路。"""
        for writable in (True, False):
            ctx = user_context(
                settings={
                    "writable_calendars": writable,
                    "calendar_books": 0,
                    "calendar_books_name": "",
                }
            )
            with patch.object(ctx, "apply_snapshot") as apply:
                self.assertEqual(sync(ctx), {"skipped": 1})
                apply.assert_not_called()

    def test_invalid(self) -> None:
        """不完整或重复的来源不能变成删除依据。"""
        ctx = user_context()
        with patch.object(ctx, "apply_snapshot") as apply:
            for books, complete in (
                ([("1", "部分")], False),
                ([], True),
                ([("1", "甲"), (" 1", "乙")], True),
                ([("1", " ")], True),
            ):
                with self.assertRaises(ValueError):
                    publish(ctx, books, complete=complete)
            apply.assert_not_called()
