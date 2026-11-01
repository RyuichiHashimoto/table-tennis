"""大会日程を自動収集するジョブ。"""

from jobs.schedule.service import run_schedule_import

__all__ = ["run_schedule_import"]
