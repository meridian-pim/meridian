"""Alembic 命令封装，供 CLI 与测试调用。"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config


def alembic_ini() -> Path:
    return Path(__file__).resolve().parents[3] / "alembic.ini"


def alembic_config(*, sqlalchemy_url: str | None = None) -> Config:
    cfg = Config(str(alembic_ini()))
    # 应用内调用沿用宿主进程日志配置，不重置 root handlers。
    cfg.attributes["configure_logger"] = False
    if sqlalchemy_url:
        cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
    return cfg


def upgrade_head(*, sqlalchemy_url: str | None = None) -> None:
    command.upgrade(alembic_config(sqlalchemy_url=sqlalchemy_url), "head")


def downgrade(revision: str, *, sqlalchemy_url: str | None = None) -> None:
    command.downgrade(alembic_config(sqlalchemy_url=sqlalchemy_url), revision)


def downgrade_base(*, sqlalchemy_url: str | None = None) -> None:
    downgrade("base", sqlalchemy_url=sqlalchemy_url)
