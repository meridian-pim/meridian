"""程序化插件客户端 API Token 的签发、授权和校验。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import AuthenticationError, InvalidPayloadError, NotFoundError
from meridian.core.logging import get_logger
from meridian.db.models.audit import AuditLog
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.user import User
from meridian.domain.audit.service import AuditService
from meridian.domain.plugin_api_tokens.permissions import HOST_SCOPES
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.users.service import (
    UNSET,
    AccessTokenExpiration,
    UserService,
    resolve_access_token_expiration,
)
from meridian.plugins.context import PluginApiPermission
from meridian.plugins.loader import get_loaded_plugins

log = get_logger(__name__)
MAX_TOKEN_ID = 2**63 - 1
USAGE_AUDIT_ACTION = "plugin_api_tokens.use"
AUDIT_TARGET_TYPE = "plugin_api_token"
TOKEN_USAGE_LIST_SIZE = 20
USER_AGENT_MAX_LENGTH = 512
SENSITIVE_USER_AGENT_MARKERS = (
    "mra_",
    "mrd_",
    "wdg_",
    "authorization:",
    "cookie:",
    "meridian_session=",
    "meridian_widget=",
    "bearer ",
    "basic ",
)


@dataclass(frozen=True, slots=True)
class IssuedPluginApiToken:
    """签发结果；明文只在创建时返回一次。"""

    token_id: int
    user_id: int
    label: str
    token: str
    scopes: tuple[str, ...]
    created_at: datetime
    expires_at: datetime | None
    key_version: int = 1


@dataclass(frozen=True, slots=True)
class VerifiedPluginApiToken:
    """已验证凭据的最小身份与授权信息。"""

    token_id: int
    user_id: int
    label: str
    scopes: frozenset[str]
    key_version: int = 1


@dataclass(frozen=True, slots=True)
class PluginApiTokenUsage:
    """一次已授权调用的最小元数据。"""

    created_at: datetime
    ip: str | None
    user_agent: str | None
    route: str


def plugin_api_token_prefix(token_id: int) -> str:
    """返回可展示但不含密钥的 Token 前缀。"""
    return f"mra_{token_id}"


def parse_plugin_api_token(token: str) -> tuple[int, str] | None:
    """解析 ``mra_<id>_<secret>``；格式错误时不暴露具体原因。"""
    parts = token.split("_", 2)
    if len(parts) != 3 or parts[0] != "mra" or not parts[2]:
        return None
    try:
        token_id = int(parts[1])
    except ValueError:
        return None
    if not 0 < token_id <= MAX_TOKEN_ID:
        return None
    return token_id, parts[2]


def token_audit_user_agent(user_agent: str | None) -> str | None:
    """保留有界的客户端标识，过滤控制字符并丢弃含凭据的头。"""
    if not user_agent:
        return None
    sanitized = "".join(char for char in user_agent[:USER_AGENT_MAX_LENGTH] if char.isprintable())
    normalized = f"{user_agent.casefold()}\n{sanitized.casefold()}"
    if any(marker in normalized for marker in SENSITIVE_USER_AGENT_MARKERS):
        return None
    return sanitized or None


def registered_plugin_api_permissions() -> list[PluginApiPermission]:
    """列出当前启用插件登记的 API 权限。"""
    registry = get_loaded_plugins()
    return [
        permission
        for plugin in registry.plugins.values()
        if plugin.context.is_enabled()
        for permission in plugin.context.api_permissions
    ]


async def user_plugin_api_permissions(
    session: AsyncSession, user_id: int
) -> list[PluginApiPermission]:
    """列出当前用户启用的插件权限，供令牌签发使用。"""
    permissions = registered_plugin_api_permissions()
    if not permissions:
        return []
    enabled = await PluginSettingsService().enabled_plugin_ids_for_user(session, user_id)
    return [permission for permission in permissions if permission.plugin_id in enabled]


class PluginApiTokenService:
    """管理按用户和 scope 隔离的程序化插件客户端凭据。"""

    def __init__(
        self,
        users: UserService | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._users = users or UserService()
        self._clock = clock or get_clock()

    async def issue_for_user(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        label: str,
        scopes: list[str],
        expires_at: AccessTokenExpiration = UNSET,
    ) -> IssuedPluginApiToken:
        """为指定用户签发 API Token；写入仅 flush，不提交事务。"""
        await self._lock_active_user(session, user_id)
        stripped_label = label.strip()
        if not stripped_label:
            raise InvalidPayloadError("label 不能为空")
        if not scopes or len(set(scopes)) != len(scopes):
            raise InvalidPayloadError("scopes 必须是非空且不重复的权限列表")
        registered_scopes = {
            item.scope for item in await user_plugin_api_permissions(session, user_id)
        }
        unknown_scopes = set(scopes) - registered_scopes - HOST_SCOPES.keys()
        if unknown_scopes:
            raise InvalidPayloadError(
                "包含未登记或所属插件未启用的权限",
                scopes=sorted(unknown_scopes),
            )
        now = self._clock.now()
        resolved_expiry = resolve_access_token_expiration(expires_at, now=now)
        return await self._issue(
            session,
            user_id=user_id,
            label=stripped_label,
            scopes=sorted(scopes),
            expires_at=resolved_expiry,
            now=now,
        )

    async def rotate_for_user(
        self, session: AsyncSession, token_id: int, *, user_id: int, expected: int = 1
    ) -> IssuedPluginApiToken:
        """只更新密钥和版本。保持设备、同步回执、审计对象及原到期时间。"""
        from meridian.domain.users.service import lock_personal_credential

        row = await lock_personal_credential(
            session, PluginApiToken, user_id, token_id, expected, rotating=True
        )
        secret = secrets.token_urlsafe(32)
        row.token_hash = _secret_digest(secret)
        row.key_version += 1
        await session.flush()
        return IssuedPluginApiToken(
            token_id=row.id,
            user_id=row.user_id,
            label=row.label,
            token=f"{plugin_api_token_prefix(row.id)}_{secret}",
            scopes=tuple(row.scopes),
            created_at=row.created_at,
            expires_at=row.expires_at,
            key_version=row.key_version,
        )

    async def _lock_active_user(
        self, session: AsyncSession, user_id: int, *, writing: bool = False
    ) -> None:
        # 先锁账号再操作凭据，与停用账号并批量吊销凭据的顺序一致。
        user = await session.scalar(
            select(User.id)
            .where(User.id == user_id, User.deleted_at.is_(None), User.is_active.is_(True))
            .with_for_update(read=not writing, key_share=writing)
        )
        if user is None:
            raise NotFoundError("用户不存在", user_id=user_id)

    async def _issue(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        label: str,
        scopes: list[str],
        expires_at: datetime | None,
        now: datetime,
    ) -> IssuedPluginApiToken:
        secret = secrets.token_urlsafe(32)
        row = PluginApiToken(
            user_id=user_id,
            label=label,
            token_hash=_secret_digest(secret),
            scopes=scopes,
            expires_at=expires_at,
            created_at=now,
        )
        session.add(row)
        await session.flush()
        log.info(
            "meridian.plugin_api_token.issued",
            token_id=row.id,
            user_id=user_id,
            scopes=row.scopes,
            expires_at=row.expires_at.isoformat() if row.expires_at else None,
        )
        return IssuedPluginApiToken(
            token_id=row.id,
            user_id=user_id,
            label=label,
            token=f"{plugin_api_token_prefix(row.id)}_{secret}",
            scopes=tuple(row.scopes),
            created_at=row.created_at,
            expires_at=row.expires_at,
        )

    async def list_page(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        include_revoked: bool = True,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[tuple[PluginApiToken, str]]:
        """按 ID 倒序列出凭据和用户名，不返回密钥摘要。"""
        stmt = (
            select(PluginApiToken, User.username)
            .join(User, User.id == PluginApiToken.user_id)
            .order_by(PluginApiToken.id.desc())
            .limit(max(1, min(limit, 100)))
        )
        if user_id is not None:
            stmt = stmt.where(PluginApiToken.user_id == user_id)
        if not include_revoked:
            stmt = stmt.where(PluginApiToken.revoked_at.is_(None))
        if before_id is not None:
            stmt = stmt.where(PluginApiToken.id < before_id)
        rows = (await session.execute(stmt)).all()
        return [(token, str(username)) for token, username in rows]

    async def revoke_by_id(
        self, session: AsyncSession, token_id: int, *, user_id: int | None = None
    ) -> PluginApiToken:
        """吊销指定 Token；已吊销或不存在时抛出 NotFoundError。"""
        row = await self._lock_unrevoked_token(session, token_id, user_id=user_id)
        row.revoked_at = self._clock.now()
        await session.flush()
        log.info(
            "meridian.plugin_api_token.revoked",
            token_id=row.id,
            user_id=row.user_id,
        )
        return row

    async def _lock_unrevoked_token(
        self, session: AsyncSession, token_id: int, *, user_id: int | None
    ) -> PluginApiToken:
        stmt = select(PluginApiToken).where(
            PluginApiToken.id == token_id, PluginApiToken.revoked_at.is_(None)
        )
        if user_id is not None:
            stmt = stmt.where(PluginApiToken.user_id == user_id)
        row = await session.scalar(stmt.with_for_update().execution_options(populate_existing=True))
        if row is None:
            raise NotFoundError("插件 API Token 不存在", token_id=token_id)
        return row

    async def record_usage(
        self,
        session: AsyncSession,
        *,
        token_id: int,
        user_id: int,
        ip: str | None,
        user_agent: str | None,
        route: str,
    ) -> None:
        """在同一事务写入已授权调用和最近使用信息；route 仅接收方法及路由模板。"""
        user_agent = token_audit_user_agent(user_agent)
        token_exists = await session.scalar(
            update(PluginApiToken)
            .where(
                PluginApiToken.id == token_id,
                PluginApiToken.user_id == user_id,
                PluginApiToken.revoked_at.is_(None),
            )
            .values(
                last_used_at=self._clock.now(),
                last_used_ip=ip,
                last_used_user_agent=user_agent,
                last_used_route=route,
            )
            .returning(PluginApiToken.id)
        )
        if token_exists is None:
            raise AuthenticationError("插件 API Token 无效或已失效")
        await AuditService(clock=self._clock).record(
            session,
            action=USAGE_AUDIT_ACTION,
            user_id=user_id,
            source="rest",
            target_type=AUDIT_TARGET_TYPE,
            target_id=token_id,
            ip=ip,
            user_agent=user_agent,
            detail={"route": route},
        )

    async def list_usage(
        self, session: AsyncSession, token_id: int, *, user_id: int
    ) -> list[PluginApiTokenUsage]:
        """按时间倒序列出本人令牌最近 20 次调用，包含已吊销令牌的记录。"""
        token_exists = await session.scalar(
            select(PluginApiToken.id).where(
                PluginApiToken.id == token_id, PluginApiToken.user_id == user_id
            )
        )
        if token_exists is None:
            raise NotFoundError("插件 API Token 不存在", token_id=token_id)
        stmt = (
            select(
                AuditLog.created_at,
                AuditLog.ip,
                AuditLog.user_agent,
                AuditLog.detail["route"].astext,
            )
            .where(
                AuditLog.user_id == user_id,
                AuditLog.target_type == AUDIT_TARGET_TYPE,
                AuditLog.target_id == token_id,
                AuditLog.action == USAGE_AUDIT_ACTION,
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(TOKEN_USAGE_LIST_SIZE)
        )
        return [
            PluginApiTokenUsage(created_at, str(ip) if ip is not None else None, user_agent, route)
            for created_at, ip, user_agent, route in (await session.execute(stmt)).all()
        ]

    async def verify(
        self,
        session: AsyncSession,
        token: str,
        *,
        touch: bool = True,
        lock_organization: bool = False,
    ) -> VerifiedPluginApiToken | None:
        """验证 Token、过期时间和用户状态；每次请求都读取数据库以立即生效撤销。"""
        parsed = parse_plugin_api_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        row = await session.get(PluginApiToken, token_id)
        if row is None or row.revoked_at is not None:
            return None
        if not hmac.compare_digest(_secret_digest(secret), row.token_hash):
            return None
        try:
            if not touch:
                # 自查还要核对用户设置，按停用流程的账号、凭据顺序持锁。
                await self._lock_active_user(session, row.user_id, writing=lock_organization)
            # 密钥核对通过后才锁行，等待并发吊销提交后重新检查有效性。
            row = await self._lock_unrevoked_token(session, token_id, user_id=None)
            if not hmac.compare_digest(_secret_digest(secret), row.token_hash):
                return None
            now = self._clock.now()
            if row.expires_at is not None and row.expires_at <= now:
                return None
            user = await self._users.get_active(session, row.user_id)
        except NotFoundError:
            return None
        # 身份自查复用同一验密、行锁和撤销检查，不产生使用记录。
        if touch:
            row.last_used_at = now
            await session.flush()
            log.debug(
                "meridian.plugin_api_token.verified",
                token_id=row.id,
                user_id=user.id,
            )
        return VerifiedPluginApiToken(
            token_id=row.id,
            user_id=user.id,
            label=row.label,
            scopes=frozenset(row.scopes),
            key_version=row.key_version,
        )

    async def is_active(
        self,
        session: AsyncSession,
        *,
        token_id: int,
        user_id: int,
        key_version: int | None = None,
    ) -> bool:
        """复查已认证凭据是否仍有效，不更新最后使用时间。"""
        row = await session.get(PluginApiToken, token_id, populate_existing=True)
        if (
            row is None
            or row.user_id != user_id
            or row.revoked_at is not None
            or (key_version is not None and key_version != row.key_version)
        ):
            return False
        now = self._clock.now()
        if row.expires_at is not None and row.expires_at <= now:
            return False
        try:
            await self._users.get_active(session, user_id)
        except NotFoundError:
            return False
        return True


def _secret_digest(secret: str) -> str:
    """为高熵随机密钥计算固定长度摘要。"""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()
