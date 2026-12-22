"""应用配置。

``.env`` 只留部署不变量；产品行为见 ``app_settings`` 注册表与 ``meridian config``。
本模块字段只从环境变量读取。除本模块外，代码中不允许出现 ``os.environ``。
新增产品/部署配置项时必须同步更新 ``.env.example``。
``db_preflight`` / ``scheduler_enabled`` 是进程旗标，不进 ``.env.example``。
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, ValidationError, field_validator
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
    db_preflight: bool = True  # 单元测试关掉，避免 TestClient 生命周期连库
    # 前端右下角 DEV 水印；默认关。生产不要开。
    dev_watermark: bool = False
    # 第三方插件目录（只扫下一层子目录）。空 = 只加载一等 src/meridian/plugins/<id>/。
    meridian_plugins_dir: Path | None = None
    meridian_plugins_safe_mode: bool = False
    meridian_plugins_failure_mode: Literal["strict", "skip"] = "strict"
    # 演示种子必须显式启用，并使用操作者自行提供的非仓库固定口令。
    demo_seed_enabled: bool = Field(default=False, validation_alias="MERIDIAN_DEMO_SEED_ENABLED")
    demo_seed_password: SecretStr | None = Field(
        default=None, validation_alias="MERIDIAN_DEMO_SEED_PASSWORD"
    )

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


def format_bootstrap_config_error(exc: ValidationError) -> str:
    """把 pydantic 校验失败收成一句给运维看的中文。"""
    parts: list[str] = []
    for error in exc.errors():
        location = error.get("loc") or ()
        field = str(location[0]) if location else ""
        env_name = field.upper()
        err_type = str(error.get("type", ""))
        message = str(error.get("msg", "不合法"))
        if err_type == "missing":
            parts.append(f"缺少 {env_name}")
        elif field == "app_secret":
            parts.append(message)
        else:
            parts.append(f"{env_name}: {message}" if env_name else message)
    if not parts:
        return "配置无效：请复制 .env.example 为 .env 并填写 DATABASE_URL 与 APP_SECRET"
    return (
        "配置无效："
        + "；".join(parts)
        + "。请复制 .env.example 为 .env 并填写 DATABASE_URL 与 APP_SECRET"
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例。测试中用 ``get_settings.cache_clear()`` 重置。"""
    try:
        return Settings()
    except ValidationError as exc:
        sys.stderr.write(format_bootstrap_config_error(exc) + "\n")
        raise SystemExit(1) from exc
