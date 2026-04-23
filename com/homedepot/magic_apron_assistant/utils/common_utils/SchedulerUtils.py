from zoneinfo import ZoneInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler


class SchedulerUtils:
    # Class-level attributes for shared state
    scheduler = None

    @staticmethod
    async def initialize():

        est = ZoneInfo('US/Eastern')
        SchedulerUtils.scheduler = AsyncIOScheduler(timezone=est)
        SchedulerUtils.scheduler.start()


    @staticmethod
    async def add_job(func, **kwargs):
        SchedulerUtils.scheduler.add_job(func, 'cron', **kwargs)

    @staticmethod
    async def shutdown_scheduler():
        SchedulerUtils.scheduler.shutdown()

