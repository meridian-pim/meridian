"""Contact 工具：search / get / create / update / delete / restore / history。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server import MCPServer

from meridian.core.errors import InvalidPayloadError
from meridian.domain.collections.service import CollectionService
from meridian.domain.contacts.schemas import ContactDateFields, ContactFields, ContactValue
from meridian.domain.contacts.service import ContactService
from meridian.domain.contacts.write import ContactWriteService
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.service import ResourceService
from meridian.domain.search.service import SearchService
from meridian.domain.trash.service import TrashService
from meridian.formats.vcard.parse import parse_partial_date
from meridian.mcp.context import (
    create_with_client_token,
    current_principal,
    current_runtime,
    load_owned_resource,
    mcp_session,
    mcp_write_meta,
)
from meridian.mcp.errors import wrap_domain
from meridian.mcp.limits import clamp_limit
from meridian.mcp.serialize import (
    contact_body,
    history_summary,
    search_hit_summary,
    write_result_body,
)

_CONTACT_KIND = "contact"
_CREATE_SCOPE = "contact_create"
_DATE_KINDS = frozenset({"birthday", "anniversary", "custom"})


async def _invoke(action: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    try:
        return await action()
    except Exception as exc:
        wrap_domain(exc)


def _writer() -> ContactWriteService:
    return ContactWriteService(ResourceService(current_runtime()))


def _present(value: str | None) -> bool:
    return value is not None and value.strip() != ""


def _require_display_name(fn: str | None, given_name: str | None, family_name: str | None) -> None:
    if _present(fn) or _present(given_name) or _present(family_name):
        return
    raise InvalidPayloadError("需要 fn，或 given_name / family_name")


def _channel_values(items: list[str] | None) -> list[ContactValue] | None:
    if items is None:
        return None
    values: list[ContactValue] = []
    for item in items:
        text = item.strip()
        if not text:
            raise InvalidPayloadError("邮箱或电话不能为空")
        values.append(ContactValue(value=text))
    return values


def _parse_birthday(value: str) -> ContactDateFields:
    token = value.strip()
    if not token:
        raise InvalidPayloadError("birthday 不能为空")
    try:
        year, month, day = parse_partial_date(token)
    except InvalidPayloadError as exc:
        raise InvalidPayloadError(
            "birthday 请用 1990-05-01 或 --05-01（无年份）", value=value
        ) from exc
    return ContactDateFields(kind="birthday", month=month, day=day, year=year)


def _parse_date_item(item: dict[str, Any]) -> ContactDateFields:
    kind_raw = item.get("kind")
    month = item.get("month")
    day = item.get("day")
    if not isinstance(kind_raw, str) or not kind_raw.strip():
        raise InvalidPayloadError("日期需要 kind、month、day")
    kind = kind_raw.strip().casefold()
    if kind not in _DATE_KINDS:
        raise InvalidPayloadError("日期 kind 必须是 birthday / anniversary / custom", kind=kind_raw)
    if (
        isinstance(month, bool)
        or isinstance(day, bool)
        or not isinstance(month, int)
        or not isinstance(day, int)
    ):
        raise InvalidPayloadError("日期需要整数 month 和 day")
    year = item.get("year")
    if year is not None and (isinstance(year, bool) or not isinstance(year, int)):
        raise InvalidPayloadError("year 必须是整数")
    label = item.get("label")
    if label is not None and not isinstance(label, str):
        raise InvalidPayloadError("label 必须是字符串")
    return ContactDateFields(kind=kind, month=month, day=day, year=year, label=label)


def _merge_dates(
    dates: list[dict[str, Any]] | None, birthday: str | None
) -> list[ContactDateFields] | None:
    parsed: list[ContactDateFields] | None = None
    if dates is not None:
        parsed = [_parse_date_item(item) for item in dates]
    if birthday is None:
        return parsed
    bday = _parse_birthday(birthday)
    if parsed is None:
        return [bday]
    merged = [item for item in parsed if item.kind != "birthday"]
    merged.append(bday)
    return merged


def _fields_from_args(
    *,
    fn: str | None = None,
    given_name: str | None = None,
    family_name: str | None = None,
    emails: list[str] | None = None,
    phones: list[str] | None = None,
    organization: str | None = None,
    notes: str | None = None,
    tags: list[str] | None = None,
    categories: list[str] | None = None,
    dates: list[dict[str, Any]] | None = None,
    birthday: str | None = None,
) -> ContactFields:
    return ContactFields(
        fn=fn,
        given_name=given_name,
        family_name=family_name,
        organization=organization,
        notes=notes,
        emails=_channel_values(emails),
        phones=_channel_values(phones),
        dates=_merge_dates(dates, birthday),
        categories=categories,
        tags=tags,
    )


def _has_update_fields(
    fn: str | None,
    given_name: str | None,
    family_name: str | None,
    emails: list[str] | None,
    phones: list[str] | None,
    organization: str | None,
    notes: str | None,
    tags: list[str] | None,
    categories: list[str] | None,
    dates: list[dict[str, Any]] | None,
    birthday: str | None,
) -> bool:
    return any(
        value is not None
        for value in (
            fn,
            given_name,
            family_name,
            emails,
            phones,
            organization,
            notes,
            tags,
            categories,
            dates,
            birthday,
        )
    )


async def _resolve_addressbook(session: Any, addressbook_id: int | None) -> int:
    if addressbook_id is not None:
        return addressbook_id
    principal = current_principal()
    runtime = current_runtime()
    collection = await CollectionService().get_by_slug(
        session,
        principal.user_id,
        "addressbook",
        runtime.collections.default_contacts_slug,
    )
    return collection.id


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="contact_search",
        description=(
            "按关键词搜索联系人（姓名、组织、邮箱、电话等），覆盖当前用户全部通讯录。"
            "查「张三」或「张三生日」时先用本工具拿到 id，再 contact_get(detail=true) 看生日等详情；"
            "不要用 contact_get 猜名字。"
            "addressbooks 可限定通讯录 id 列表，省略则搜全部。"
            "tags_any 命中任一标签，tags_all 必须同时具备。"
            "limit 省略用默认值，且不会超过系统上限。"
        ),
    )
    async def contact_search(
        query: str,
        addressbooks: list[int] | None = None,
        tags_any: list[str] | None = None,
        tags_all: list[str] | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()

        async def _body() -> dict[str, Any]:
            async with mcp_session() as session:
                result = await SearchService(runtime).search(
                    session,
                    principal.user_id,
                    query=query,
                    kinds={_CONTACT_KIND},
                    start=None,
                    end=None,
                    calendars=None,
                    addressbooks=addressbooks,
                    tags_any=tags_any,
                    tags_all=tags_all,
                    tags_not=None,
                    status=None,
                    priority=None,
                    source=None,
                    limit=clamp_limit(limit, runtime),
                    cursor=None,
                )
                return {"items": [search_hit_summary(hit, principal.tzid) for hit in result.items]}

        return await _invoke(_body)

    @server.tool(
        name="contact_get",
        description=(
            "按数字 id 或 uid: 前缀读取一条联系人。"
            "默认只返回摘要（fn、组织、标签）；detail=true 才给邮箱、电话、职位、备注，"
            "以及生日等日期（dates，kind 为 birthday / anniversary / custom）。"
            "查生日请先 contact_search 再对本工具传 detail=true，不要把完整通讯录拖进上下文。"
        ),
    )
    async def contact_get(id: str, detail: bool = False) -> dict[str, Any]:
        async def _body() -> dict[str, Any]:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, _CONTACT_KIND, id)
                index = await ContactService().get(session, resource.id)
                return await contact_body(session, resource, index, detail=detail)

        return await _invoke(_body)

    @server.tool(
        name="contact_create",
        description=(
            "创建联系人。必须提供 fn，或 given_name / family_name。"
            "addressbook_id 省略则写入默认通讯录。"
            'emails / phones 用字符串列表即可，如 ["a@b.com"]。'
            "birthday 可用 1990-05-01 或 --05-01（无年份）；"
            "更复杂的纪念日请用 dates（kind 为 birthday / anniversary / custom，含 month/day，year 可选）。"
            "client_token 保证幂等：同一用户同一 token 重试返回已有联系人（replayed=true），不会新建。"
        ),
    )
    async def contact_create(
        fn: str | None = None,
        given_name: str | None = None,
        family_name: str | None = None,
        addressbook_id: int | None = None,
        emails: list[str] | None = None,
        phones: list[str] | None = None,
        organization: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
        categories: list[str] | None = None,
        dates: list[dict[str, Any]] | None = None,
        birthday: str | None = None,
        client_token: str | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()

        async def _body() -> dict[str, Any]:
            _require_display_name(fn, given_name, family_name)
            fields = _fields_from_args(
                fn=fn,
                given_name=given_name,
                family_name=family_name,
                emails=emails,
                phones=phones,
                organization=organization,
                notes=notes,
                tags=tags,
                categories=categories,
                dates=dates,
                birthday=birthday,
            )
            async with mcp_session() as session:
                book_id = await _resolve_addressbook(session, addressbook_id)
                writer = _writer()
                meta = mcp_write_meta()

                async def _create() -> Any:
                    return await writer.create(session, principal.user_id, book_id, fields, meta)

                outcome, replayed = await create_with_client_token(
                    session,
                    scope=_CREATE_SCOPE,
                    client_token=client_token,
                    factory=_create,
                )
                if replayed:
                    resource_id = outcome if isinstance(outcome, int) else outcome.resource_id
                    resource = await load_owned_resource(session, _CONTACT_KIND, resource_id)
                    index = await ContactService().get(session, resource.id)
                    body = await contact_body(session, resource, index, detail=False)
                    body["replayed"] = True
                    return body
                result = write_result_body(outcome, book_id)
                result["replayed"] = False
                return result

        return await _invoke(_body)

    @server.tool(
        name="contact_update",
        description=(
            "按 id 部分更新联系人。未传的字段保持不变；空列表清空 emails / phones / dates。"
            "只传 birthday 会把 dates 换成这一条生日；要保留纪念日请同时传 dates。"
            "birthday 格式与 contact_create 相同：1990-05-01 或 --05-01。"
            "id 为数字或 uid: 前缀。"
        ),
    )
    async def contact_update(
        id: str,
        fn: str | None = None,
        given_name: str | None = None,
        family_name: str | None = None,
        emails: list[str] | None = None,
        phones: list[str] | None = None,
        organization: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
        categories: list[str] | None = None,
        dates: list[dict[str, Any]] | None = None,
        birthday: str | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()

        async def _body() -> dict[str, Any]:
            if not _has_update_fields(
                fn,
                given_name,
                family_name,
                emails,
                phones,
                organization,
                notes,
                tags,
                categories,
                dates,
                birthday,
            ):
                raise InvalidPayloadError("没有可更新的字段")
            fields = _fields_from_args(
                fn=fn,
                given_name=given_name,
                family_name=family_name,
                emails=emails,
                phones=phones,
                organization=organization,
                notes=notes,
                tags=tags,
                categories=categories,
                dates=dates,
                birthday=birthday,
            )
            async with mcp_session() as session:
                resource = await load_owned_resource(session, _CONTACT_KIND, id)
                result = await _writer().update(
                    session, principal.user_id, resource.id, fields, mcp_write_meta()
                )
                return write_result_body(result, resource.collection_id, resource_id=resource.id)

        return await _invoke(_body)

    @server.tool(
        name="contact_delete",
        description=(
            "软删除联系人（数字 id 或 uid: 前缀）。删除后可用 contact_restore 从回收站恢复。"
        ),
    )
    async def contact_delete(id: str) -> dict[str, Any]:
        principal = current_principal()

        async def _body() -> dict[str, Any]:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, _CONTACT_KIND, id)
                result = await _writer().delete(
                    session, principal.user_id, resource.id, mcp_write_meta()
                )
                return write_result_body(result, resource.collection_id, resource_id=resource.id)

        return await _invoke(_body)

    @server.tool(
        name="contact_restore",
        description=(
            "恢复联系人。省略 version_no 时从回收站恢复（须已软删除）；"
            "指定 version_no 则回滚到该历史版本（含已删除的联系人）。"
            "先用 contact_history 查看 version_no。"
        ),
    )
    async def contact_restore(id: str, version_no: int | None = None) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()

        async def _body() -> dict[str, Any]:
            async with mcp_session() as session:
                resource = await load_owned_resource(
                    session, _CONTACT_KIND, id, include_deleted=True
                )
                meta = mcp_write_meta()
                if version_no is None:
                    result = await TrashService(runtime).restore(
                        session, principal.user_id, resource.id, meta
                    )
                else:
                    result = await ResourceService(runtime).restore(
                        session,
                        resource_id=resource.id,
                        version_no=version_no,
                        meta=meta,
                    )
                return write_result_body(result, resource.collection_id, resource_id=resource.id)

        return await _invoke(_body)

    @server.tool(
        name="contact_history",
        description=(
            "列出该联系人的版本历史（含已软删除）。"
            "看「改过什么」用本工具；恢复某一版请把 version_no 传给 contact_restore。"
            "id 为数字或 uid: 前缀。"
        ),
    )
    async def contact_history(id: str) -> dict[str, Any]:
        principal = current_principal()

        async def _body() -> dict[str, Any]:
            async with mcp_session() as session:
                resource = await load_owned_resource(
                    session, _CONTACT_KIND, id, include_deleted=True
                )
                rows = await HistoryService().list_for_user(session, principal.user_id, resource.id)
                return {"items": [history_summary(row) for row in rows]}

        return await _invoke(_body)
