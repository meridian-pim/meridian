"""领域异常。

领域层只抛这里的异常，由各 adapter 翻译成 HTTP 状态码、DAV 错误 XML 或 MCP 错误。
领域层**不允许** ``raise HTTPException`` —— 否则它就无法在没有 HTTP 的场景
（MCP、后台任务、测试）里被复用。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


class MeridianError(Exception):
    """所有领域异常的基类。

    ``code`` 是稳定的机器可读标识，会出现在 REST 错误体与 MCP 错误里，
    因此一旦发布就不要改。
    """

    code = "internal_error"

    def __init__(self, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class NotFoundError(MeridianError):
    code = "not_found"


class ConflictError(MeridianError):
    """资源已存在，或违反唯一性约束（如集合内 UID 重复）。"""

    code = "conflict"


class PreconditionFailedError(MeridianError):
    """If-Match / If-None-Match 校验失败 —— 对应 HTTP 412。

    这是防止 Lost Update 的关键异常，不要为了"让客户端好过"而降级成静默覆盖。
    """

    code = "precondition_failed"


class PreconditionRequiredError(MeridianError):
    """写操作要求提供前置条件但客户端未提供 —— 对应 HTTP 428。"""

    code = "precondition_required"


class ReadOnlyCollectionError(MeridianError):
    """试图写入 external 或 generated 集合。"""

    code = "read_only_collection"


class InvalidPayloadError(MeridianError):
    """iCalendar / vCard 无法解析，或结构不符合要求。"""

    code = "invalid_payload"


class UnsupportedComponentError(MeridianError):
    """组件类型不在集合的 supported-calendar-component-set 内。"""

    code = "unsupported_component"


class ResourceTooLargeError(MeridianError):
    code = "resource_too_large"


class QuotaExceededError(MeridianError):
    """集合或用户超出存储配额。"""

    code = "quota_exceeded"


class InvalidSyncTokenError(MeridianError):
    """sync-token 非法或已超出保留窗口，客户端需要全量重新同步。"""

    code = "invalid_sync_token"


class PermissionDeniedError(MeridianError):
    code = "permission_denied"


class AuthenticationError(MeridianError):
    code = "authentication_failed"


class RateLimitedError(MeridianError):
    """限流 / 锁定。

    ``onset_*`` 只在一个窗口的第一次拒绝时带上，供审计写库；不进 ``detail``，
    因此不会出现在 REST 错误体里。
    """

    code = "rate_limited"

    def __init__(
        self,
        message: str,
        *,
        onset_identity: str | None = None,
        onset_reason: str | None = None,
        onset_until: datetime | None = None,
        **detail: Any,
    ) -> None:
        super().__init__(message, **detail)
        self.onset_identity = onset_identity
        self.onset_reason = onset_reason
        self.onset_until = onset_until


class ExternalSyncError(MeridianError):
    """外部源同步失败。不应中断其它源的同步。"""

    code = "external_sync_failed"


class UnknownSettingError(MeridianError):
    code = "unknown_setting"


class InvalidSettingError(MeridianError):
    code = "invalid_setting"


class UnknownJobError(MeridianError):
    code = "unknown_job"


class JobConflictError(MeridianError):
    """retry 时同一 ``dedupe_key`` 仍有 pending/running 项（enqueue 本身幂等返回已有行，不抛此错）。"""

    code = "job_conflict"


class InvalidJobError(MeridianError):
    """任务 payload 不合法。"""

    code = "invalid_job"


class SetupAlreadyCompleteError(MeridianError):
    """实例已有用户，首次向导不能再跑。对应 HTTP 409。"""

    code = "setup_already_complete"
