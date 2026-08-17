"""Alembic 命令封装，供 CLI 与测试调用。"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config


def alembic_ini() -> Path:
    return Path(__file__).resolve().parents[3] / "alembic.ini"


def alembic_config() -> Config:
    return Config(str(alembic_ini()))


def upgrade_head() -> None:
    command.upgrade(alembic_config(), "head")


def downgrade_base() -> None:
    command.downgrade(alembic_config(), "base")
