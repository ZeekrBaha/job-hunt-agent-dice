"""SQLite persistence for jobs, applications, runs. Async SQLAlchemy."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy import String, Float, Text, DateTime, ForeignKey, UniqueConstraint, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from config import settings


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_job_source_extid"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(32))  # dice | linkedin
    external_id: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(256))
    company: Mapped[str] = mapped_column(String(256))
    location: Mapped[str] = mapped_column(String(256))
    url: Mapped[str] = mapped_column(String(512))
    description: Mapped[str] = mapped_column(Text)
    match_score: Mapped[float] = mapped_column(Float, default=0.0)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    applications: Mapped[list["Application"]] = relationship(back_populates="job")


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    status: Mapped[str] = mapped_column(
        String(32)
    )  # pending | applied | applied_unconfirmed | failed | skipped
    message: Mapped[str] = mapped_column(Text, default="")
    applied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    job: Mapped[Job] = relationship(back_populates="applications")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scraped_count: Mapped[int] = mapped_column(default=0)
    matched_count: Mapped[int] = mapped_column(default=0)
    applied_count: Mapped[int] = mapped_column(default=0)
    notes: Mapped[str] = mapped_column(Text, default="")


def job_fingerprint(source: str, external_id: str) -> str:
    return hashlib.sha1(f"{source}:{external_id}".encode()).hexdigest()


_DB_PATH = settings.data_dir / "jobs.db"
settings.data_dir.mkdir(parents=True, exist_ok=True)

_engine = create_async_engine(f"sqlite+aiosqlite:///{_DB_PATH.as_posix()}", future=True)
_Session = async_sessionmaker(_engine, expire_on_commit=False)


async def init_db() -> None:
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def session() -> AsyncIterator[AsyncSession]:
    async with _Session() as s:
        yield s


async def upsert_job(s: AsyncSession, j: Job) -> bool:
    """Returns True if newly inserted, False if already seen."""
    existing = await s.get(Job, j.id)
    if existing:
        return False
    s.add(j)
    await s.commit()
    return True


async def jobs_today(s: AsyncSession, min_score: float) -> list[Job]:
    stmt = select(Job).where(Job.match_score >= min_score).order_by(Job.match_score.desc())
    result = await s.execute(stmt)
    return list(result.scalars())


async def export_applications_csv(path: Path | None = None) -> Path:
    """Mirror the full applications log to CSV for Excel/Sheets. Idempotent — overwrites."""
    import csv
    out = path or (settings.data_dir / "applied_jobs.csv")
    async with _Session() as s:
        stmt = (
            select(
                Application.applied_at,
                Application.status,
                Application.message,
                Job.match_score,
                Job.source,
                Job.title,
                Job.company,
                Job.location,
                Job.url,
            )
            .join(Job, Application.job_id == Job.id)
            .order_by(Application.applied_at.desc())
        )
        rows = (await s.execute(stmt)).all()
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["applied_at", "status", "message", "score", "source", "title", "company", "location", "url"]
        )
        for r in rows:
            w.writerow([r[0].isoformat() if r[0] else "", *r[1:]])
    return out
