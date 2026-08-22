"""工时记录 sidecar。不走 ResourceService，不写 raw_data。"""

from meridian.domain.time_records.service import TimeRecordService, tags_from_description

__all__ = ["TimeRecordService", "tags_from_description"]
