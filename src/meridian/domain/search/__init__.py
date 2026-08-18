"""统一 Search Service（Web UI 与 MCP 共用）。"""

from meridian.domain.search.schemas import SearchHit, SearchQuery, SearchResult
from meridian.domain.search.service import SearchService

__all__ = ["SearchHit", "SearchQuery", "SearchResult", "SearchService"]
