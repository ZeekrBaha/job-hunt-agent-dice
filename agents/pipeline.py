"""End-to-end orchestrator: scrape → dedupe → score → apply → report."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from rich.console import Console

from agents.applier import apply_to
from agents.matcher import score_jobs
from agents.reporter import send_report
from agents.scraper_dice import scrape_dice
from agents.scraper_linkedin import scrape_linkedin
from agents.storage import Application, Run, export_applications_csv, init_db, session, upsert_job
from sqlalchemy import select
from config import settings
from obs.tracing import init_phoenix

console = Console()


async def run_once() -> dict:
    init_phoenix()
    await init_db()
    run = Run()
    notes: list[str] = []

    console.log("[cyan]Scraping Dice + LinkedIn…")
    dice_jobs, linkedin_jobs = await asyncio.gather(
        scrape_dice(), scrape_linkedin(), return_exceptions=True
    )
    scraped = []
    for result in (dice_jobs, linkedin_jobs):
        if isinstance(result, Exception):
            msg = f"scraper error: {result}"
            notes.append(msg)
            console.log(f"[red]{msg}")
            continue
        scraped.extend(result)
    run.scraped_count = len(scraped)

    console.log(f"[cyan]Scoring {len(scraped)} jobs against resume…")
    scored = score_jobs(scraped)

    new_jobs = []
    async for s in session():
        for j in scored:
            if await upsert_job(s, j):
                new_jobs.append(j)
    console.log(f"[cyan]{len(new_jobs)} new of {len(scored)} scraped (rest already seen)")

    matched = sorted(
        [j for j in scored if j.match_score >= settings.min_match_score],
        key=lambda j: j.match_score,
        reverse=True,
    )

    unapplied_new = [j for j in matched if j in new_jobs]

    unapplied_old = []
    async for s in session():
        for j in matched:
            if j not in new_jobs:
                existing_app = await s.execute(
                    select(Application).where(Application.job_id == j.id)
                )
                if not existing_app.scalar_one_or_none():
                    unapplied_old.append(j)

    unapplied = unapplied_new + unapplied_old
    run.matched_count = len(matched)
    console.log(
        f"[green]{len(matched)} match ≥ {settings.min_match_score} "
        f"({len(unapplied)} not yet applied to: {len(unapplied_new)} new + {len(unapplied_old)} old)"
    )
    matched = unapplied

    if matched:
        apps = await apply_to(matched)
    else:
        apps = []
        console.log("[yellow]Skipping apply step: no matched jobs to process")
    run.applied_count = sum(1 for a in apps if a.status == "applied")
    if notes:
        run.notes = "\n".join(notes)

    async for s in session():
        s.add_all(apps)
        run.finished_at = datetime.now(timezone.utc)
        s.add(run)
        await s.commit()

    csv_path = await export_applications_csv()
    console.log(f"[cyan]CSV written: {csv_path}")

    report_id = send_report(matched, apps, run.scraped_count, run.matched_count, run.applied_count)
    console.log(f"[green]Report sent: {report_id}" if report_id else "[yellow]Report skipped")

    return {
        "scraped": run.scraped_count,
        "matched": run.matched_count,
        "applied": run.applied_count,
        "report_id": report_id,
    }
