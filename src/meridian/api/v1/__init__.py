"""``/api/v1`` 路由装配。"""

from __future__ import annotations

from fastapi import APIRouter

from meridian.api.schemas import COMMON_ERROR_RESPONSES
from meridian.api.v1.addressbooks import router as addressbooks_router
from meridian.api.v1.admin import personal_router
from meridian.api.v1.admin import router as admin_router
from meridian.api.v1.admin_error_logs import router as admin_error_logs_router
from meridian.api.v1.admin_plugins import router as admin_plugins_router
from meridian.api.v1.auth import router as auth_router
from meridian.api.v1.calendars import router as calendars_router
from meridian.api.v1.comments import router as comments_router
from meridian.api.v1.contacts import router as contacts_router
from meridian.api.v1.dav_import import router as dav_import_router
from meridian.api.v1.events import router as events_router
from meridian.api.v1.external_sources import router as external_sources_router
from meridian.api.v1.highlights import router as highlights_router
from meridian.api.v1.history import router as history_router
from meridian.api.v1.imex import router as imex_router
from meridian.api.v1.live import router as live_router
from meridian.api.v1.plugins import router as plugins_router
from meridian.api.v1.reminders import router as reminders_router
from meridian.api.v1.search import router as search_router
from meridian.api.v1.setup import router as setup_router
from meridian.api.v1.tags import router as tags_router
from meridian.api.v1.task_sort_presets import router as task_sort_presets_router
from meridian.api.v1.tasks import router as tasks_router
from meridian.api.v1.time_records import router as time_records_router
from meridian.api.v1.trash import router as trash_router
from meridian.api.v1.widget import router as widget_router

api_v1_router = APIRouter(prefix="/api/v1")
_routers = (
    setup_router,
    auth_router,
    live_router,
    calendars_router,
    events_router,
    tasks_router,
    addressbooks_router,
    contacts_router,
    comments_router,
    highlights_router,
    imex_router,
    dav_import_router,
    tags_router,
    task_sort_presets_router,
    time_records_router,
    search_router,
    history_router,
    trash_router,
    widget_router,
    external_sources_router,
    plugins_router,
    reminders_router,
    admin_plugins_router,
    admin_error_logs_router,
    admin_router,
)
for _router in _routers:
    api_v1_router.include_router(_router, responses=COMMON_ERROR_RESPONSES)

api_v1_router.include_router(
    personal_router, prefix="/me", tags=["me"], responses=COMMON_ERROR_RESPONSES
)
