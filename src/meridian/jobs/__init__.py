"""进程内后台任务（APScheduler）。

包含：外部同步、Important Dates 重算、occurrence 窗口滚动、tombstone 与日志清理。

因为任务在应用进程内，第一阶段只跑单个 uvicorn worker。
将来需要多 worker 时用 PostgreSQL advisory lock 互斥，而不是引入 Redis 或 Celery。
"""

from meridian.jobs.scheduler import JobScheduler, create_scheduler

__all__ = ["JobScheduler", "create_scheduler"]
