"""Meridian 插件的公开类型。入口由宿主绑定身份并注入上下文。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, TypedDict, cast

__all__ = ["ChangeResult", "Connection", "Context", "Occurrence", "QueryContext", "UserContext"]


type ChangeResult = Literal["applied", "missing", "conflict"]


@dataclass(frozen=True)
class Connection:
    """本次运行已获授权的连接。禁止将凭据写入日志和插件存储。"""

    name: str
    endpoint: str
    account: str
    credential: str = field(repr=False)
    shared: bool = False


class Occurrence(TypedDict):
    """用户选定日历中的可见实例，时间为 ISO 格式。"""

    id: int | str
    collection_id: int
    uid: str | None
    recurrence_id: str | None
    summary: str | None
    instance_start: str | None
    instance_end: str | None
    due: str | None
    status: str | None
    is_all_day: bool
    undated: bool
    overlay: str | None
    overlay_hidden: bool
    priority: int | None
    percent_complete: int | None


@dataclass(frozen=True)
class QueryContext:
    """设备查询只可读取当前用户的插件数据。"""

    _call: Callable[[dict[str, object]], object] = field(repr=False)

    def get(self, key: str, default: object = None) -> object:
        """读取本作用域的非敏感 JSON 数据。"""
        return self._call({"op": "get", "key": key, "default": default})


@dataclass(frozen=True)
class Context(QueryContext):
    """实例任务的独立设置和私有存储。"""

    settings: Mapping[str, object] = field(repr=False)
    connections: Mapping[str, Connection] = field(repr=False)

    def set(self, key: str, value: object) -> None:
        """在宿主事务中写入一项 JSON 数据。"""
        self._call({"op": "set", "key": key, "value": value})

    def delete(self, key: str) -> None:
        """删除当前作用域的私有键。"""
        self._call({"op": "delete", "key": key})


@dataclass(frozen=True)
class UserContext(Context):
    """单个已授权用户的上下文，日历由用户在宿主中选择。"""

    def occurrences(
        self, kind: Literal["tasks", "events"], start: datetime, end: datetime
    ) -> list[Occurrence]:
        """读取带时区的半开时间窗口，应用个人覆盖和隐藏规则。"""
        return cast(
            list[Occurrence],
            self._call({"op": kind, "start": start.isoformat(), "end": end.isoformat()}),
        )

    def import_task(
        self,
        remote_id: str,
        summary: str,
        *,
        due: date | None = None,
        connection: str | None = None,
    ) -> int:
        """按来源标识首次创建待办，重试返回已有 ID。"""
        result = self._call(
            {
                "op": "import_task",
                "remote": remote_id,
                "summary": summary,
                "date": due.isoformat() if due else None,
                "connection": connection,
            }
        )
        return cast(int, result)

    def import_event(
        self, remote_id: str, summary: str, day: date, *, connection: str | None = None
    ) -> int:
        """按来源标识首次创建全天事件，重试返回已有 ID。"""
        result = self._call(
            {
                "op": "import_event",
                "remote": remote_id,
                "summary": summary,
                "date": day.isoformat(),
                "connection": connection,
            }
        )
        return cast(int, result)

    def rename_imported(
        self,
        kind: Literal["tasks", "events"],
        remote_id: str,
        summary: str,
        *,
        connection: str | None = None,
    ) -> ChangeResult:
        """仅修改本插件导入且没有被本地编辑的资源标题。"""
        return cast(
            ChangeResult,
            self._call(
                {
                    "op": "rename_imported",
                    "kind": kind,
                    "remote": remote_id,
                    "summary": summary,
                    "connection": connection,
                }
            ),
        )

    def delete_imported(
        self,
        kind: Literal["tasks", "events"],
        remote_id: str,
        *,
        connection: str | None = None,
    ) -> ChangeResult:
        """需对应的删除授权。软删除未被本地编辑的映射资源。"""
        return cast(
            ChangeResult,
            self._call(
                {
                    "op": "delete_imported",
                    "kind": kind,
                    "remote": remote_id,
                    "connection": connection,
                }
            ),
        )
