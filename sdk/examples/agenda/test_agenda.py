"""仅依赖已安装 SDK 与标准库，验证业务入口和调用参数。"""

from unittest import TestCase
from unittest.mock import Mock, patch

from meridian_sdk.testing import user_context
from plugin import status, sync


class AgendaTest(TestCase):
    """以单用户设置运行示例，显式约定宿主回应。"""

    def test_import(self) -> None:
        """导入后按本地编号关联状态。"""
        ctx = user_context(settings={"title": "检查新日程"})
        with (
            patch.object(ctx, "import_task", Mock(return_value=42)) as create,
            patch.object(ctx, "set", Mock()) as save,
            patch.object(ctx, "get", Mock(return_value=42)) as read,
        ):
            self.assertEqual(sync(ctx), {"processed": 1})
            create.assert_called_once_with("demo-1", "检查新日程")
            save.assert_called_once_with("last_task", 42)
            self.assertEqual(status(ctx, {}), {"task": 42})
            read.assert_called_once_with("last_task")
