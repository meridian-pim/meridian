"""资源写入管线。``ResourceService`` 懒加载，避免 tags ↔ resources 循环导入。"""

from meridian.domain.resources.schemas import PutResult, WriteMeta

__all__ = ["PutResult", "ResourceService", "WriteMeta"]


def __getattr__(name: str) -> object:
    if name == "ResourceService":
        from meridian.domain.resources.service import ResourceService

        return ResourceService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
