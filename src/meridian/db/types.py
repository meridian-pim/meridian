"""领域枚举。列类型仍是 TEXT + CHECK，不用 PostgreSQL ENUM，便于演进。"""

from __future__ import annotations

from enum import StrEnum


class CollectionType(StrEnum):
    CALENDAR = "calendar"
    ADDRESSBOOK = "addressbook"


class SourceType(StrEnum):
    LOCAL = "local"
    EXTERNAL = "external"
    GENERATED = "generated"


class ComponentType(StrEnum):
    VEVENT = "VEVENT"
    VTODO = "VTODO"
    VJOURNAL = "VJOURNAL"
    VCARD = "VCARD"


class TimeType(StrEnum):
    DATE = "date"
    FLOATING = "floating"
    ZONED = "zoned"
    UTC = "utc"


class VersionChangeType(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    RESTORE = "restore"


class JournalChangeType(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    AGENT = "agent"
    EXTERNAL = "external"


class ChangeSource(StrEnum):
    DAV = "dav"
    COMPAT = "compat"
    REST = "rest"
    MCP = "mcp"
    SYNC = "sync"
    JOB = "job"
    IMPORT = "import"


class GeneratedKind(StrEnum):
    BIRTHDAY = "birthday"
    ANNIVERSARY = "anniversary"
    CUSTOM_DATE = "custom_date"


class OverlayKind(StrEnum):
    ADD = "add"
    PATCH = "patch"
    HIDE = "hide"


class OverlayScope(StrEnum):
    THIS = "this"
    THIS_AND_FUTURE = "this_and_future"
    ALL = "all"


class ContactDateKind(StrEnum):
    BIRTHDAY = "birthday"
    ANNIVERSARY = "anniversary"
    CUSTOM = "custom"


class ExternalKind(StrEnum):
    CALDAV = "caldav"
    CARDDAV = "carddav"
    ICS = "ics"


class JobState(StrEnum):
    PENDING = "pending"
    WAITING = "waiting"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobRunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class JobTrigger(StrEnum):
    CRON = "cron"
    MANUAL = "manual"
    ON_CHANGE = "on_change"
    HOOK = "hook"
    RETRY = "retry"
    STARTUP = "startup"
    AFTER = "after"


class SyncRunOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    INCOMPLETE = "incomplete"
