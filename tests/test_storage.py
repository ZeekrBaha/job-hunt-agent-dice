import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agents.storage import Base, Job, job_fingerprint, upsert_job


def _job(source: str = "dice", external_id: str = "abc123", **overrides) -> Job:
    defaults = dict(
        id=job_fingerprint(source, external_id),
        source=source,
        external_id=external_id,
        title="QA Automation Engineer",
        company="Acme",
        location="Remote",
        url="https://www.dice.com/job/abc123",
        description="Test job description",
        match_score=0.8,
    )
    defaults.update(overrides)
    return Job(**defaults)


@pytest.fixture
async def session():
    # Isolated in-memory SQLite — never touches the real data/jobs.db.
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as s:
        yield s
    await engine.dispose()


async def test_upsert_job_returns_true_for_a_new_job(session: AsyncSession):
    assert await upsert_job(session, _job()) is True


async def test_upsert_job_returns_false_for_a_duplicate(session: AsyncSession):
    await upsert_job(session, _job())
    duplicate = _job()  # same source + external_id → same fingerprint id
    assert await upsert_job(session, duplicate) is False


async def test_upsert_job_does_not_overwrite_the_existing_row(session: AsyncSession):
    await upsert_job(session, _job(title="Original Title"))
    await upsert_job(session, _job(title="Different Title"))

    stored = await session.get(Job, job_fingerprint("dice", "abc123"))
    assert stored.title == "Original Title"


async def test_upsert_job_treats_different_sources_as_distinct_jobs(session: AsyncSession):
    dice_job = _job(source="dice", external_id="abc123")
    linkedin_job = _job(source="linkedin", external_id="abc123")

    assert await upsert_job(session, dice_job) is True
    assert await upsert_job(session, linkedin_job) is True


async def test_job_fingerprint_is_deterministic():
    assert job_fingerprint("dice", "abc123") == job_fingerprint("dice", "abc123")


async def test_job_fingerprint_differs_by_source():
    assert job_fingerprint("dice", "abc123") != job_fingerprint("linkedin", "abc123")
