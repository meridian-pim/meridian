"""限流 onset 写入 audit_log。失败只打日志，不抛给调用方。"""

from __future__ import annotations

from typing import Any

from meridian.core.errors import RateLimitedError
from meridian.core.logging import get_logger
from meridian.domain.audit.service import AuditService

log = get_logger("meridian.audit")


def source_for_path(path: str) -> str:
    if path.startswith("/compat"):
        return "compat"
    if path.startswith("/dav") or path.startswith("/.well-known"):
        return "dav"
    if path.startswith("/mcp"):
        return "mcp"
    return "rest"


async def try_record_rate_limited(
    factory: Any,
    exc: RateLimitedError,
    *,
    source: str,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """只在限流 *开始* 时写一行。``factory`` 缺失或写库失败都吞掉。"""
    if factory is None:
        return
    identity = exc.onset_identity
    reason = exc.onset_reason
    until = exc.onset_until
    if identity is None or reason is None or until is None:
        return
    try:
        from meridian.db.session import session_scope

        async with session_scope(factory) as session:
            await AuditService().record(
                session,
                action="auth.rate_limited",
                actor_type="user",
                source=source,
                ip=ip,
                user_agent=user_agent,
                target_type="rate_limit",
                detail={
                    "identity": identity,
                    "reason": reason,
                    "until": until.isoformat(),
                },
            )
    except Exception as error:
        log.warning("meridian.audit.rate_limited_write_failed", error=str(error))
