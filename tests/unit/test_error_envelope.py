"""422 也要走统一错误体：不依赖 PostgreSQL，只对异常处理器本身建一个最小应用。"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from meridian.core.errors import NotFoundError
from meridian.main import _register_exception_handlers

pytestmark = pytest.mark.unit


class _Body(BaseModel):
    summary: str = Field(min_length=1)
    priority: int


def _client() -> TestClient:
    app = FastAPI()
    _register_exception_handlers(app)

    @app.post("/echo")
    async def echo(body: _Body) -> dict[str, str]:
        return {"summary": body.summary}

    @app.get("/boom")
    async def boom() -> dict[str, str]:
        raise NotFoundError("资源不存在")

    return TestClient(app, raise_server_exceptions=False)


def test_validation_error_uses_common_envelope() -> None:
    response = _client().post("/echo", json={"priority": "not-an-int"})

    assert response.status_code == 422
    payload = response.json()
    # 关键：不是 FastAPI 默认的 {"detail": [...]}，前端只需要一条解析分支。
    assert "detail" not in payload
    assert payload["error"]["code"] == "validation_error"
    assert payload["error"]["message"]


def test_validation_error_flattens_field_paths() -> None:
    response = _client().post("/echo", json={"priority": "not-an-int"})

    fields = response.json()["error"]["detail"]["fields"]
    # loc 的首段（body/query/path…）对表单定位没用，必须被剥掉。
    assert set(fields) == {"summary", "priority"}
    assert all(not key.startswith("body") for key in fields)


def test_validation_error_keeps_raw_issues() -> None:
    response = _client().post("/echo", json={"priority": "not-an-int"})

    errors = response.json()["error"]["detail"]["errors"]
    assert isinstance(errors, list)
    assert errors, "原始 issue 列表要保留，方便排查非表单场景"


def test_domain_error_envelope_unchanged() -> None:
    response = _client().get("/boom")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "资源不存在", "detail": {}}
    }
