"""Typer CLI entrypoint."""
from __future__ import annotations

import asyncio

import typer
from rich.console import Console

from agents.pipeline import run_once
from scheduler.daily import start as start_scheduler

app = typer.Typer(help="Job-Hunt Agent — scrape, match, apply, report.")
console = Console()


@app.command()
def run() -> None:
    """Run the full pipeline once (scrape → score → apply → report)."""
    result = asyncio.run(run_once())
    console.print_json(data=result)


@app.command()
def schedule(hour: int = 7, minute: int = 0) -> None:
    """Run the pipeline daily at HH:MM local time (America/Chicago)."""
    asyncio.run(start_scheduler(hour=hour, minute=minute))


if __name__ == "__main__":
    app()
