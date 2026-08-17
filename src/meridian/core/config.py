"""应用配置。

全部配置只从环境变量读取。除本模块外，代码中不允许出现 ``os.environ``。
新增配置项时必须同步更新 ``.env.example``。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- 必填 --------------------------------------------------------------
    database_url: PostgresDsn
    app_secret: str
    base_url: str = "http://localhost:8000"

    # --- DAV ---------------------------------------------------------------
    dav_base_url: str = ""
    dav_max_resource_size: int = 10 * 1024 * 1024
    dav_debug_log: bool = False
    dav_debug_log_retention_days: int = 7

    # --- MCP ---------------------------------------------------------------
    mcp_enabled: bool = True
    mcp_secret: str = ""
    mcp_write_enabled: bool = True

    # --- Web UI ------------------------------------------------------------
    widget_frame_ancestors: str = "'self'"

    # --- 时间与重复日程 -----------------------------------------------------
    default_tzid: str = "UTC"
    occurrence_past_window_days: int = 365
    occurrence_future_window_days: int = 730
    occurrence_max_per_resource: int = 10_000

    # --- 保留策略 ----------------------------------------------------------
    sync_journal_retention_days: int = 90
    tombstone_retention_days: int = 90
    audit_log_retention_days: int = 180
    version_retention_count: int = 0

    # --- 后台任务 ----------------------------------------------------------
    scheduler_enabled: bool = True
    external_sync_default_interval: int = 3600
    external_sync_max_failures: int = 10

    # --- 安全 --------------------------------------------------------------
    login_max_attempts: int = 10
    login_lockout_seconds: int = 900
    rate_limit_per_minute: int = 600
    session_max_age: int = 30 * 24 * 3600
    require_https: bool = False

    # --- 运行时 ------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"
    auto_migrate: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_echo: bool = False

    @field_validator("app_secret")
    @classmethod
    def _secret_must_be_strong(cls, value: str) -> str:
        # 不提供默认值、不允许弱值：宁可拒绝启动，也不要用可预测的密钥
        # 去签名会话和加密外部日历凭证。
        if len(value) < 32:
            msg = "APP_SECRET 必须至少 32 个字符，用 `openssl rand -hex 32` 生成"
            raise ValueError(msg)
        return value

    @field_validator("base_url", "dav_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def _resolve_derived(self) -> Settings:
        if not self.dav_base_url:
            object.__setattr__(self, "dav_base_url", self.base_url)
        # MCP 没有令牌就等于没有鉴权，此时必须整体关闭而不是裸奔。
        if self.mcp_enabled:
            secret = self.mcp_secret.strip()
            if not secret:
                # MCP 没有令牌就等于没有鉴权，此时必须整体关闭而不是裸奔。
                object.__setattr__(self, "mcp_enabled", False)
                object.__setattr__(self, "mcp_secret", "")
            elif len(secret) < 32:
                msg = (
                    "MCP_SECRET 必须至少 32 个字符，用 `openssl rand -hex 32` 生成；留空则关闭 MCP"
                )
                raise ValueError(msg)
            else:
                object.__setattr__(self, "mcp_secret", secret)
        # tombstone 比同步日志留得短，会出现"客户端还在问、日志已经没了"的空档。
        if self.tombstone_retention_days < self.sync_journal_retention_days:
            msg = "TOMBSTONE_RETENTION_DAYS 不得小于 SYNC_JOURNAL_RETENTION_DAYS"
            raise ValueError(msg)
        return self

    @property
    def sqlalchemy_url(self) -> str:
        return str(self.database_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例。测试中用 ``get_settings.cache_clear()`` 重置。"""
    return Settings()
