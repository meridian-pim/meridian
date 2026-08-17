"""进程内后台任务。

APScheduler cron 只入队；进程内 worker 从 PostgreSQL ``job_queue`` 领取并执行。
第一阶段只跑单个 uvicorn worker。多进程领取靠 ``FOR UPDATE SKIP LOCKED``。
"""
