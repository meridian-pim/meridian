"""用户与 DAV 应用密码。CLI / seed 走这里，不直接写 SQL。"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.passwords import hash_password, verify_password
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.user import DavCredential, User
from meridian.db.models.widget_token import WidgetToken
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService

_USER_AGENT_MAX_LEN = 512
MIN_PASSWORD_LENGTH = 8
_WEEK_START_MIN = 1
_WEEK_START_MAX = 7
DEFAULT_ACCESS_TOKEN_TTL = timedelta(days=90)


class CalendarOverlapMode(StrEnum):
    """日历事件重叠显示模式。"""

    OVERLAY = "overlay"
    SEPARATE = "separate"
    READABLE = "readable"


class LocalePreference(StrEnum):
    """用户界面语言偏好。"""

    AUTO = "auto"
    ZH_CN = "zh-CN"
    EN_US = "en-US"


class _Unset:
    __slots__ = ()


_UNSET = _Unset()
UNSET = _UNSET
type AccessTokenExpiration = datetime | _Unset | None


def resolve_access_token_expiration(
    expires_at: AccessTokenExpiration,
    *,
    now: datetime,
) -> datetime | None:
    """解析 Bearer 访问凭据有效期；省略时默认90天，显式None代表永久。"""
    if isinstance(expires_at, _Unset):
        return now + DEFAULT_ACCESS_TOKEN_TTL
    if expires_at is None:
        return None
    if expires_at.tzinfo is None or expires_at <= now:
        raise InvalidPayloadError("expires_at 必须是未来的时区感知时间")
    return expires_at


@dataclass(frozen=True)
class CreatedDavPassword:
    id: int
    user_id: int
    label: str
    password: str
    created_at: datetime
    expires_at: datetime | None
    show_original: bool


@dataclass(frozen=True, slots=True)
class UserListItem:
    user: User
    dav_credential_count: int
    mcp_token_count: int


@dataclass(frozen=True, slots=True)
class DavCredentialListItem:
    credential: DavCredential
    username: str


async def lock_personal_credential[T: (DavCredential, McpToken, WidgetToken, PluginApiToken)](
    session: AsyncSession,
    model: type[T],
    user_id: int,
    row_id: int,
    expected: int,
    *,
    rotating: bool,
) -> T:
    """先锁本人再按完整编号锁凭据，等待后复查归属、版本和有效性。"""
    owner = await session.scalar(
        select(User.id)
        .where(User.id == user_id, User.deleted_at.is_(None), User.is_active.is_(True))
        .with_for_update(read=True)
    )
    if not owner or not 0 < row_id < 2**63:
        raise NotFoundError("凭据不可用")
    row = await session.scalar(
        select(model)
        .where(model.user_id == user_id, model.id == row_id, model.revoked_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not row
        or row.key_version != expected
        or (rotating and row.expires_at is not None and row.expires_at <= get_clock().now())
    ):
        raise NotFoundError("凭据不可用或版本已变化，请重新加载")
    return row


class UserService:
    def __init__(self, collections: CollectionService | None = None) -> None:
        self._collections = collections or CollectionService()

    async def get_by_username(self, session: AsyncSession, username: str) -> User:
        stmt = select(User).where(User.username == username, User.deleted_at.is_(None))
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", username=username)
        return user

    async def get(self, session: AsyncSession, user_id: int) -> User:
        """按 id 加载未软删用户（含停用）。不存在时抛 NotFoundError。只查询。"""
        stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", user_id=user_id)
        return user

    async def create_user(
        self,
        session: AsyncSession,
        *,
        username: str,
        password: str,
        tzid: str,
        runtime: RuntimeSettings,
        display_name: str | None = None,
        email: str | None = None,
        is_admin: bool = False,
        week_start: int | None = None,
    ) -> User:
        """创建用户并确保默认集合。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：插入 ``users`` 行，并可能插入默认日历 / 通讯录 / Highlights。
        """
        name = _normalize_username(username)
        existing = await session.scalar(
            select(User).where(func.lower(User.username) == name.lower(), User.deleted_at.is_(None))
        )
        if existing is not None:
            raise ConflictError("用户名已存在", username=name)
        user = User(
            username=name,
            display_name=(display_name or name).strip() or name,
            email=_normalize_email(email),
            password_hash=await asyncio.to_thread(hash_password, password),
            is_admin=is_admin,
            default_tzid=_require_iana_tzid(tzid),
            week_start=_require_week_start(week_start) if week_start is not None else 1,
        )
        session.add(user)
        await session.flush()
        await self._collections.ensure_defaults(session, user.id, runtime)
        return user

    async def count_alive(self, session: AsyncSession) -> int:
        """未软删用户数（含停用）。只查询。"""
        n = await session.scalar(
            select(func.count()).select_from(User).where(User.deleted_at.is_(None))
        )
        return int(n or 0)

    async def rotate_dav_password(
        self, session: AsyncSession, user_id: int, row_id: int, expected: int
    ) -> tuple[DavCredential, str]:
        """原位替换有效应用密码，保留原配置和使用历史。"""
        row = await lock_personal_credential(
            session, DavCredential, user_id, row_id, expected, rotating=True
        )
        password = secrets.token_urlsafe(24)
        row.password_hash = await asyncio.to_thread(hash_password, password)
        row.key_version += 1
        await session.flush()
        return row, password

    async def create_dav_password(
        self,
        session: AsyncSession,
        *,
        username: str,
        label: str,
        show_original: bool = False,
        expires_at: datetime | None = None,
    ) -> CreatedDavPassword:
        user = await self.get_by_username(session, username)
        return await self.create_dav_password_for_user(
            session,
            user_id=user.id,
            label=label,
            show_original=show_original,
            expires_at=expires_at,
        )

    async def create_dav_password_for_user(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        label: str,
        show_original: bool = False,
        expires_at: datetime | None = None,
    ) -> CreatedDavPassword:
        """签发一条 DAV 应用密码。明文只在返回值里出现一次。只 flush，不 commit。"""
        user = await self.get(session, user_id)
        stripped = label.strip()
        if not stripped:
            raise InvalidPayloadError("label 不能为空")
        password = secrets.token_urlsafe(24)
        hashed = await asyncio.to_thread(hash_password, password)
        now = get_clock().now()
        resolved_expiry = resolve_access_token_expiration(expires_at, now=now)
        row = DavCredential(
            user_id=user.id,
            label=stripped,
            password_hash=hashed,
            show_original=show_original,
            created_at=now,
            expires_at=resolved_expiry,
        )
        session.add(row)
        await session.flush()
        return CreatedDavPassword(
            id=row.id,
            user_id=user.id,
            label=stripped,
            password=password,
            created_at=row.created_at,
            expires_at=row.expires_at,
            show_original=row.show_original,
        )

    async def get_by_username_ci(self, session: AsyncSession, username: str) -> User:
        """按用户名大小写不敏感查找存活且启用的用户。

        不写库、不提交事务。用户不存在、已停用或已软删除时抛出 NotFoundError。
        """
        stmt = select(User).where(
            func.lower(User.username) == username.lower(),
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", username=username)
        return user

    async def authenticate_password(
        self, session: AsyncSession, *, username: str, password: str
    ) -> User | None:
        """用登录密码校验用户（REST 会话，不是 DAV 应用密码）。

        按用户名大小写不敏感加载用户；不存在、已停用、已软删除或密码不匹配时
        返回 None，不区分失败原因。不提交事务。
        """
        try:
            user = await self.get_by_username_ci(session, username)
        except NotFoundError:
            return None
        if await asyncio.to_thread(verify_password, password, user.password_hash):
            return user
        return None

    async def get_active(self, session: AsyncSession, user_id: int) -> User:
        """按 id 加载存活且启用的用户。不存在或已停用时抛 NotFoundError。"""
        stmt = select(User).where(
            User.id == user_id,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", user_id=user_id)
        return user

    async def active_profile(
        self, session: AsyncSession, user_id: int, *, lock: bool = False
    ) -> User:
        """仅加载助手身份与普通偏好，不读口令散列、设备留存或安全字段。"""
        stmt = (
            select(User)
            .where(User.id == user_id, User.deleted_at.is_(None), User.is_active)
            .options(
                load_only(
                    User.id,
                    User.username,
                    User.default_tzid,
                    User.week_start,
                    User.locale_preference,
                    User.calendar_overlap_mode,
                    User.time_reminder_lead_minutes,
                    raiseload=True,
                )
            )
        )
        if lock:
            stmt = stmt.with_for_update(key_share=True).execution_options(populate_existing=True)
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在")
        return user

    async def bump_session_epoch(self, session: AsyncSession, user: User) -> None:
        """递增 REST 会话世代，使已签发的会话 cookie 全部失效。只 flush。"""
        user.session_epoch = int(user.session_epoch) + 1
        await session.flush()

    async def update_profile(
        self,
        session: AsyncSession,
        user: User,
        *,
        display_name: str | _Unset | None = UNSET,
        email: str | _Unset | None = UNSET,
        default_tzid: str | _Unset | None = UNSET,
        week_start: int | _Unset | None = UNSET,
        calendar_overlap_mode: CalendarOverlapMode | str | _Unset | None = UNSET,
        locale_preference: LocalePreference | str | _Unset | None = UNSET,
        time_reminder_lead_minutes: int | _Unset | None = UNSET,
        sync_settings: dict[str, object] | _Unset | None = UNSET,
    ) -> User:
        """更新当前用户资料与界面偏好。

        省略的字段保持不变。``email`` 为 ``None`` 或空串时清除邮箱
        （与外部源 PATCH「省略=保持、空串=清除」一致）。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：改 ``users`` 行；不写历史、不碰会话世代。
        """
        changed = False
        if not isinstance(display_name, _Unset):
            if display_name is None or not display_name.strip():
                raise InvalidPayloadError("display_name 不能为空")
            user.display_name = display_name.strip()
            changed = True
        if not isinstance(email, _Unset):
            user.email = _normalize_email(email)
            changed = True
        if not isinstance(default_tzid, _Unset):
            if default_tzid is None:
                raise InvalidPayloadError("default_tzid 不能为空")
            user.default_tzid = _require_iana_tzid(default_tzid)
            changed = True
        if not isinstance(week_start, _Unset):
            if week_start is None:
                raise InvalidPayloadError(
                    "week_start 必须是 1（周一）到 7（周日）",
                    week_start=week_start,
                )
            user.week_start = _require_week_start(week_start)
            changed = True
        if not isinstance(calendar_overlap_mode, _Unset):
            if calendar_overlap_mode is None:
                raise InvalidPayloadError("calendar_overlap_mode 不能为空")
            user.calendar_overlap_mode = _require_calendar_overlap_mode(str(calendar_overlap_mode))
            changed = True
        if not isinstance(locale_preference, _Unset):
            if locale_preference is None:
                raise InvalidPayloadError("locale_preference 不能为空")
            user.locale_preference = _require_locale_preference(str(locale_preference))
            changed = True
        if not isinstance(time_reminder_lead_minutes, _Unset):
            if time_reminder_lead_minutes is None:
                raise InvalidPayloadError(
                    "time_reminder_lead_minutes 必须是 0 到 1440",
                    time_reminder_lead_minutes=time_reminder_lead_minutes,
                )
            user.time_reminder_lead_minutes = _require_reminder_lead(time_reminder_lead_minutes)
            changed = True
        if not isinstance(sync_settings, _Unset):
            if sync_settings is None:
                raise InvalidPayloadError("sync_settings 不能为空")
            user.sync_settings = sync_settings
            changed = True
        if not changed:
            raise InvalidPayloadError("没有可更新的字段")
        await session.flush()
        return user

    async def change_password(
        self,
        session: AsyncSession,
        user: User,
        *,
        current_password: str,
        new_password: str,
    ) -> User:
        """校验当前登录密码后写入新密码，并递增 ``session_epoch``。

        校验路径与 ``authenticate_password`` 相同（``verify_password`` 在
        ``asyncio.to_thread`` 中执行）。当前密码错误或新密码过短时抛
        ``InvalidPayloadError``（已登录场景不要用 401，以免前端跳登录）。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：改 ``users.password_hash`` 与 ``users.session_epoch``，使既有
        REST 会话 cookie 全部失效。调用方需用新世代重签当前请求的 cookie。
        不写明文密码。
        """
        if not await asyncio.to_thread(verify_password, current_password, user.password_hash):
            raise InvalidPayloadError("当前密码不正确")
        if len(new_password) < MIN_PASSWORD_LENGTH:
            raise InvalidPayloadError(
                f"新密码至少 {MIN_PASSWORD_LENGTH} 个字符",
                min_length=MIN_PASSWORD_LENGTH,
            )
        user.password_hash = await asyncio.to_thread(hash_password, new_password)
        await self.bump_session_epoch(session, user)
        return user

    async def authenticate_dav(
        self, session: AsyncSession, *, username: str, password: str
    ) -> tuple[User, DavCredential] | None:
        """用 DAV 应用密码校验用户。

        按用户名大小写不敏感加载用户；不存在、已停用或已软删除时返回 None，
        不区分失败原因。只核验 ``revoked_at IS NULL`` 的凭据，密码校验在
        ``asyncio.to_thread`` 中执行。不更新 ``last_used_at``，不提交事务。
        """
        try:
            user = await self.get_by_username_ci(session, username)
        except NotFoundError:
            return None
        stmt = (
            select(DavCredential)
            .where(
                DavCredential.user_id == user.id,
                DavCredential.revoked_at.is_(None),
                (
                    DavCredential.expires_at.is_(None)
                    | (DavCredential.expires_at > get_clock().now())
                ),
            )
            .order_by(DavCredential.id)
        )
        credentials = (await session.scalars(stmt.execution_options(populate_existing=True))).all()
        for credential in credentials:
            if await asyncio.to_thread(verify_password, password, credential.password_hash):
                # 慢校验期间可能已轮换。只在命中后锁定这一行，避免锁住全部应用密码。
                active = await session.scalar(
                    stmt.where(
                        DavCredential.id == credential.id,
                        DavCredential.key_version == credential.key_version,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                return (user, active) if active else None
        return None

    async def touch_dav_credential(
        self,
        session: AsyncSession,
        credential: DavCredential,
        *,
        user_agent: str | None,
        clock: Clock | None = None,
    ) -> None:
        """更新凭据最近使用时间与 User-Agent。

        ``last_used_at`` 取自 ``clock``（默认 ``get_clock()``），``last_user_agent``
        截断到 512 字符。只 flush，不提交事务。
        """
        now = (clock or get_clock()).now()
        credential.last_used_at = now
        if user_agent is None:
            credential.last_user_agent = None
        else:
            credential.last_user_agent = user_agent[:_USER_AGENT_MAX_LEN]
        await session.flush()

    async def list_page(
        self,
        session: AsyncSession,
        *,
        before_id: int | None = None,
        limit: int = 50,
        is_admin: bool | None = None,
        is_active: bool | None = None,
    ) -> list[UserListItem]:
        """列出未软删用户及未吊销凭证计数。一次 JOIN 聚合，不 N+1。只查询。

        ``before_id`` 为上一页最后一项 id（不含）。顺序为 id 降序。
        """
        dav_counts = (
            select(DavCredential.user_id, func.count().label("n"))
            .where(DavCredential.revoked_at.is_(None))
            .group_by(DavCredential.user_id)
            .subquery()
        )
        mcp_counts = (
            select(McpToken.user_id, func.count().label("n"))
            .where(McpToken.revoked_at.is_(None))
            .group_by(McpToken.user_id)
            .subquery()
        )
        stmt = (
            select(User, func.coalesce(dav_counts.c.n, 0), func.coalesce(mcp_counts.c.n, 0))
            .outerjoin(dav_counts, dav_counts.c.user_id == User.id)
            .outerjoin(mcp_counts, mcp_counts.c.user_id == User.id)
            .where(User.deleted_at.is_(None))
            .order_by(User.id.desc())
            .limit(limit)
        )
        if before_id is not None:
            stmt = stmt.where(User.id < before_id)
        if is_admin is not None:
            stmt = stmt.where(User.is_admin.is_(is_admin))
        if is_active is not None:
            stmt = stmt.where(User.is_active.is_(is_active))
        rows = (await session.execute(stmt)).all()
        return [
            UserListItem(
                user=user,
                dav_credential_count=int(dav_n),
                mcp_token_count=int(mcp_n),
            )
            for user, dav_n, mcp_n in rows
        ]

    async def counts_for(self, session: AsyncSession, user_id: int) -> tuple[int, int]:
        """返回该用户未吊销的 DAV 应用密码数与 MCP token 数。两次 COUNT，不逐行加载。"""
        dav_n = await session.scalar(
            select(func.count())
            .select_from(DavCredential)
            .where(DavCredential.user_id == user_id, DavCredential.revoked_at.is_(None))
        )
        mcp_n = await session.scalar(
            select(func.count())
            .select_from(McpToken)
            .where(McpToken.user_id == user_id, McpToken.revoked_at.is_(None))
        )
        return int(dav_n or 0), int(mcp_n or 0)

    async def admin_update(
        self,
        session: AsyncSession,
        user: User,
        *,
        actor_id: int,
        display_name: str | _Unset | None = UNSET,
        email: str | _Unset | None = UNSET,
        default_tzid: str | _Unset | None = UNSET,
        week_start: int | _Unset | None = UNSET,
        is_admin: bool | _Unset = UNSET,
        is_active: bool | _Unset = UNSET,
    ) -> User:
        """管理员更新用户资料、管理员标记或启用状态。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：改 ``users`` 行；停用时递增 ``session_epoch``。
        拒绝自我降权 / 自我停用，以及使系统失去最后一名在职管理员。
        """
        would_drop_admin = (
            user.is_admin
            and user.is_active
            and (
                (not isinstance(is_admin, _Unset) and is_admin is False)
                or (not isinstance(is_active, _Unset) and is_active is False)
            )
        )
        if would_drop_admin:
            await self._assert_not_last_active_admin(session, user)
        if not isinstance(is_admin, _Unset) and is_admin is False:
            self._assert_not_self(user, actor_id, action="demote")
        if not isinstance(is_active, _Unset) and is_active is False:
            self._assert_not_self(user, actor_id, action="deactivate")

        profile_touched = not (
            isinstance(display_name, _Unset)
            and isinstance(email, _Unset)
            and isinstance(default_tzid, _Unset)
            and isinstance(week_start, _Unset)
        )
        if profile_touched:
            await self.update_profile(
                session,
                user,
                display_name=display_name,
                email=email,
                default_tzid=default_tzid,
                week_start=week_start,
            )
        changed = profile_touched
        if not isinstance(is_admin, _Unset):
            user.is_admin = bool(is_admin)
            changed = True
        if not isinstance(is_active, _Unset):
            next_active = bool(is_active)
            if next_active != user.is_active:
                user.is_active = next_active
                if not next_active:
                    await self.bump_session_epoch(session, user)
                    await self.revoke_all_access_credentials(session, user.id)
            changed = True
        if not changed:
            raise InvalidPayloadError("没有可更新的字段")
        await session.flush()
        return user

    async def reset_password(self, session: AsyncSession, user: User, *, new_password: str) -> User:
        """管理员重置登录密码并递增 ``session_epoch``。只 flush，不 commit。不写明文。"""
        if len(new_password) < MIN_PASSWORD_LENGTH:
            raise InvalidPayloadError(
                f"新密码至少 {MIN_PASSWORD_LENGTH} 个字符",
                min_length=MIN_PASSWORD_LENGTH,
            )
        user.password_hash = await asyncio.to_thread(hash_password, new_password)
        await self.bump_session_epoch(session, user)
        return user

    async def soft_delete(self, session: AsyncSession, user: User, *, actor_id: int) -> User:
        """软删除用户：停用、吊销全部访问凭据并递增会话世代。

        事务边界：调用方持有 session；只 flush，不 commit。
        拒绝删除自己，以及删除最后一名在职管理员。
        """
        if user.is_admin and user.is_active:
            await self._assert_not_last_active_admin(session, user)
        self._assert_not_self(user, actor_id, action="delete")
        now = get_clock().now()
        user.deleted_at = now
        user.is_active = False
        await self.bump_session_epoch(session, user)
        await self.revoke_all_access_credentials(session, user.id, now=now)
        await session.flush()
        return user

    async def revoke_all_access_credentials(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        now: datetime | None = None,
    ) -> None:
        """在调用方事务中统一吊销用户的四类访问凭据。"""
        revoked_at = now or get_clock().now()
        for model in (DavCredential, McpToken, WidgetToken, PluginApiToken):
            await session.execute(
                update(model)
                .where(model.user_id == user_id, model.revoked_at.is_(None))
                .values(revoked_at=revoked_at)
            )
        await session.flush()

    async def list_dav_credentials_page(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        include_revoked: bool = True,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[DavCredentialListItem]:
        """列出 DAV 应用密码（含用户名）。一次 JOIN，不返回 password_hash。只查询。"""
        stmt = (
            select(DavCredential, User.username)
            .join(User, User.id == DavCredential.user_id)
            .order_by(DavCredential.id.desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.where(DavCredential.user_id == user_id)
        if not include_revoked:
            stmt = stmt.where(DavCredential.revoked_at.is_(None))
        if before_id is not None:
            stmt = stmt.where(DavCredential.id < before_id)
        rows = (await session.execute(stmt)).all()
        return [
            DavCredentialListItem(credential=credential, username=str(username))
            for credential, username in rows
        ]

    async def get_dav_credential(self, session: AsyncSession, credential_id: int) -> DavCredential:
        """按 id 加载 DAV 应用密码。不存在时抛 NotFoundError。只查询。"""
        row = await session.get(DavCredential, credential_id)
        if row is None:
            raise NotFoundError("DAV 应用密码不存在", credential_id=credential_id)
        return row

    async def revoke_dav_credential(
        self, session: AsyncSession, credential_id: int, *, user_id: int | None = None
    ) -> DavCredential:
        """吊销 DAV 应用密码。已吊销或不存在时抛 NotFoundError。只 flush。"""
        row = await self.get_dav_credential(session, credential_id)
        if row.revoked_at is not None or (user_id is not None and row.user_id != user_id):
            raise NotFoundError("DAV 应用密码不存在", credential_id=credential_id)
        row.revoked_at = get_clock().now()
        await session.flush()
        return row

    async def update_dav_show_original(
        self,
        session: AsyncSession,
        credential_id: int,
        *,
        show_original: bool,
        user_id: int | None = None,
    ) -> DavCredential:
        """创建后改覆盖层视图开关。已吊销或不存在时抛 NotFoundError。只 flush。"""
        row = await self.get_dav_credential(session, credential_id)
        if row.revoked_at is not None or (user_id is not None and row.user_id != user_id):
            raise NotFoundError("DAV 应用密码不存在", credential_id=credential_id)
        row.show_original = show_original
        await session.flush()
        return row

    def _assert_not_self(self, user: User, actor_id: int, *, action: str) -> None:
        if user.id != actor_id:
            return
        if action == "demote":
            raise InvalidPayloadError("不能取消自己的管理员权限")
        if action == "deactivate":
            raise InvalidPayloadError("不能停用当前登录账号")
        raise InvalidPayloadError("不能删除当前登录账号")

    async def _assert_not_last_active_admin(self, session: AsyncSession, user: User) -> None:
        stmt = (
            select(User.id)
            .where(
                User.deleted_at.is_(None),
                User.is_admin.is_(True),
                User.is_active.is_(True),
            )
            .order_by(User.id)
            .with_for_update()
        )
        admin_ids = [int(item) for item in (await session.scalars(stmt)).all()]
        if user.id in admin_ids and len(admin_ids) <= 1:
            raise InvalidPayloadError("不能移除最后一名管理员")


def _normalize_username(username: str) -> str:
    stripped = username.strip()
    if not stripped:
        raise InvalidPayloadError("用户名不能为空")
    if any(ch.isspace() for ch in stripped) or "/" in stripped:
        raise InvalidPayloadError("用户名不能包含空白或斜杠", username=stripped)
    return stripped


def _normalize_email(email: str | None) -> str | None:
    if email is None:
        return None
    stripped = email.strip()
    return stripped or None


def _require_iana_tzid(tzid: str) -> str:
    stripped = tzid.strip()
    if not stripped:
        raise InvalidPayloadError("default_tzid 不能为空")
    if stripped not in available_timezones():
        raise InvalidPayloadError("default_tzid 不是合法的 IANA 时区", default_tzid=stripped)
    try:
        ZoneInfo(stripped)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidPayloadError(
            "default_tzid 不是合法的 IANA 时区", default_tzid=stripped
        ) from exc
    return stripped


def _require_week_start(week_start: int) -> int:
    if week_start < _WEEK_START_MIN or week_start > _WEEK_START_MAX:
        raise InvalidPayloadError(
            "week_start 必须是 1（周一）到 7（周日）",
            week_start=week_start,
        )
    return week_start


def _require_calendar_overlap_mode(value: str) -> str:
    try:
        return CalendarOverlapMode(value).value
    except ValueError as exc:
        allowed = ", ".join(mode.value for mode in CalendarOverlapMode)
        raise InvalidPayloadError(
            f"calendar_overlap_mode 必须是以下值之一：{allowed}",
            calendar_overlap_mode=value,
        ) from exc


def _require_locale_preference(value: str) -> str:
    try:
        return LocalePreference(value).value
    except ValueError as exc:
        allowed = ", ".join(preference.value for preference in LocalePreference)
        raise InvalidPayloadError(
            f"locale_preference 必须是以下值之一：{allowed}",
            locale_preference=value,
        ) from exc


def _require_reminder_lead(minutes: int) -> int:
    if minutes < 0 or minutes > 1440:
        raise InvalidPayloadError(
            "time_reminder_lead_minutes 必须是 0 到 1440",
            time_reminder_lead_minutes=minutes,
        )
    return minutes
