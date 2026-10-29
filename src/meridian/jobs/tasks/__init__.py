"""具体任务：import 本包即登记描述符与 handler。"""

from meridian.jobs.tasks.automation import run as run_automation
from meridian.jobs.tasks.cleanup import run_cleanup
from meridian.jobs.tasks.external_sync import run as run_external_sync  # noqa: F401
from meridian.jobs.tasks.external_sync_dispatch import run_dispatch
from meridian.jobs.tasks.highlights import run_highlights
from meridian.jobs.tasks.occurrence_window import run_occurrence_window
from meridian.jobs.tasks.reindex import run as run_reindex  # noqa: F401
from meridian.jobs.tasks.reminders import run as run_reminders
from meridian.jobs.tasks.restart import run as run_restart  # noqa: F401
from meridian.jobs.tasks.tags import run as run_tags_rewrite

__all__ = [
    "run_automation",
    "run_cleanup",
    "run_dispatch",
    "run_highlights",
    "run_occurrence_window",
    "run_reminders",
    "run_tags_rewrite",
]
