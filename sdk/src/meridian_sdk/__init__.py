"""Meridian 插件的公开类型。入口由宿主绑定身份并注入上下文。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Literal, TypedDict, cast

__all__ = [
    "ChangeResult",
    "Connection",
    "Context",
    "DeviceContext",
    "EventFields",
    "Occurrence",
    "QueryContext",
    "Reminder",
    "SyncItemInfo",
    "TaskFields",
    "UserContext",
]


@dataclass(frozen=True)
class Reminder:
    """宿主为当前收件人渲染的单条提醒。"""

    id: str
    type: str
    title: str
    body: str
    tag: str | None


type ChangeResult = Literal["applied", "missing", "conflict"]


@dataclass(frozen=True)
class Connection:
    """本次运行已获授权的连接。禁止将凭据写入日志和插件存储。"""

    name: str
    endpoint: str
    account: str
    credential: str = field(repr=False)
    shared: bool = False


@dataclass(frozen=True, kw_only=True)
class EventFields:
    """完整快照中的单次事件。全天结束日期不包含在内。"""

    summary: str
    dtstart: date | datetime
    dtend: date | datetime
    time_type: Literal["zoned", "date"]
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    categories: list[str] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class TaskFields:
    """完整快照中的待办。"""

    summary: str
    due: datetime | None = None
    time_type: Literal["zoned"] | None = None
    tzid: str | None = None
    description: str | None = None
    status: str | None = None
    percent_complete: int | None = None
    completed: datetime | None = None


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
class SyncItemInfo:
    """已启用并经本人选择的同步项。"""

    id: str
    name: str
    description: str
    owner_plugin_id: str
    live_kinds: tuple[str, ...]


@dataclass(frozen=True)
class DeviceContext:
    """设备同步的单次只读投影，仅包含该请求获准读取的分区。"""

    operation: Literal["config", "snapshot", "items", "snapshots", "live-status"]
    settings: Mapping[str, object] = field(repr=False)
    now: str
    tzid: str
    events: list[Occurrence] = field(default_factory=list, repr=False)
    tasks: list[Occurrence] = field(default_factory=list, repr=False)
    dates: list[Occurrence] = field(default_factory=list, repr=False)
    records: list[dict[str, object]] = field(default_factory=list, repr=False)
    items: tuple[SyncItemInfo, ...] = ()
    snapshots: list[dict[str, object]] = field(default_factory=list, repr=False)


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

    def report_snapshot_failure(
        self,
        stage: str,
        code: Literal[
            "captcha_required",
            "identity_changed",
            "authentication",
            "timeout",
            "remote",
            "invalid_data",
            "failed",
        ],
    ) -> None:
        """记录登录或已声明同步流的脱敏故障，令本次同步失败。禁止传入原文。"""
        self._call({"op": "snapshot_failure", "stream": stage, "code": code})

    def apply_snapshot(
        self, stream: str, source: str, rows: Mapping[str, EventFields | TaskFields]
    ) -> int:
        """提交已验证完整的单路快照，独立提交，返回归属冲突数。源以账号摘要加冒号开头。"""
        import json

        self._call({"op": "snapshot_begin", "stream": stream})
        batch: list[dict[str, object]] = []
        size = 0
        for uid, fields in rows.items():
            values = {
                key: value.isoformat() if isinstance(value, date) else value
                for key, value in asdict(fields).items()
            }
            row: dict[str, object] = {"uid": uid, "fields": values}
            length = len(json.dumps(row, ensure_ascii=False).encode()) + 2
            if length > 192 * 1024:
                raise ValueError("快照单项过大")
            if size + length > 192 * 1024:
                self._call({"op": "snapshot_part", "stream": stream, "rows": batch})
                batch = []
                size = 0
            batch.append(row)
            size += length
        result = self._call(
            {"op": "snapshot_apply", "stream": stream, "source": source, "rows": batch}
        )
        if type(result) is not int:
            raise RuntimeError("快照事务未提交")
        return result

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
