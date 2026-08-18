"""应用配置。

``.env`` 只留部署不变量；产品行为见 ``app_settings`` 注册表与 ``meridian config``。
本模块字段只从环境变量读取。除本模块外，代码中不允许出现 ``os.environ``。
新增配置项时必须同步更新 ``.env.example``。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, field_validator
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

    # --- 本进程开关 --------------------------------------------------------
    auto_migrate: bool = False
    restart_strategy: Literal["exit", "touch", "disabled"] = "exit"
    scheduler_enabled: bool = True  # 本进程是否允许挂调度器；与注册表 scheduler.enabled 合取

    # --- 启动期日志（连库前就要能打日志；热重载走 logging.*） --------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    @field_validator("app_secret")
    @classmethod
    def _secret_must_be_strong(cls, value: str) -> str:
        # 不提供默认值、不允许弱值：宁可拒绝启动，也不要用可预测的密钥
        # 去签名会话和加密外部日历凭证。
        if len(value) < 32:
            msg = "APP_SECRET 必须至少 32 个字符，用 `openssl rand -hex 32` 生成"
            raise ValueError(msg)
        return value

    @property
    def sqlalchemy_url(self) -> str:
        return str(self.database_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例。测试中用 ``get_settings.cache_clear()`` 重置。"""
    return Settings()
