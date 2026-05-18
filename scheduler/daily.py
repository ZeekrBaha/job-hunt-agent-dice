"""APScheduler daily cron wrapper."""
from __future__ import annotations

import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from rich.console import Console

from agents.pipeline import run_once

console = Console()


async def start(hour: int = 7, minute: int = 0) -> None:
    sched = AsyncIOScheduler(timezone="America/Chicago")
    sched.add_job(run_once, CronTrigger(hour=hour, minute=minute), id="job-hunt-daily")
    sched.start()
    console.log(f"[green]Scheduled daily at {hour:02d}:{minute:02d} CT. Ctrl+C to exit.")
    await asyncio.Event().wait()
