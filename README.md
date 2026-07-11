# Job-Hunt Agent (Dice)

Daily **Dice** job scraper → **resume matcher** → **auto-applier** → **email report**.
Headless Playwright + sentence-transformers + APScheduler, with Langfuse + Phoenix observability.

> **Scope note**: This project is **Dice-only** in practice. A LinkedIn scraper and applier are scaffolded in the repo (`agents/scraper_linkedin.py`, `_apply_linkedin` in `agents/applier.py`) but have **not been exercised end-to-end** — treat them as starting points, not battle-tested code. The pipeline calls both, but if `LINKEDIN_EMAIL` is blank the LinkedIn scraper returns `[]` immediately.

---

## What it does

Wakes up once a day, scrapes new Dice postings, scores each one against your resume with semantic similarity, auto-submits Easy-Apply for matches above a configurable threshold, persists every action to SQLite, and emails you an HTML digest of what was scraped / matched / applied.

A typical run on Dice: **~55 scraped → ~17 new → ~16 applied → 1 email**.

---

## Architecture

```
                    ┌───────────────────────┐
                    │   APScheduler cron    │  daily @ 07:00 CT
                    │  (scheduler/daily.py) │
                    └───────────┬───────────┘
                                │ awaits
                                ▼
                    ┌───────────────────────┐
                    │   pipeline.run_once   │  orchestrator
                    └───────────┬───────────┘
                                │
              ┌─────────────────┼─────────────────┐
              ▼                 ▼                 ▼
     ┌────────────────┐ ┌────────────────┐ ┌────────────────┐
     │  scraper_dice  │ │scraper_linkedin│ │   stealth.py   │
     │  (Playwright)  │ │  (Playwright)  │ │  UA/viewport/  │
     │  pages 1..5    │ │  auth-cached   │ │  human delays  │
     └────────┬───────┘ └────────┬───────┘ └────────────────┘
              │                  │
              └────────┬─────────┘
                       ▼
              ┌────────────────────┐
              │  Job[] (raw)       │
              └─────────┬──────────┘
                        ▼
              ┌────────────────────┐
              │   matcher.py       │  sentence-transformers
              │  all-MiniLM-L6-v2  │  cosine(resume, JD)
              └─────────┬──────────┘
                        ▼
              ┌────────────────────┐
              │  storage.upsert    │  dedupe via sha1(source:ext_id)
              │  (SQLite + async   │  → new vs already-seen
              │   SQLAlchemy)      │
              └─────────┬──────────┘
                        ▼
                ┌───────────────┐
                │ score ≥ 0.72? │
                └───┬───────┬───┘
                  no│       │yes + not-yet-applied
                    │       ▼
                    │  ┌─────────────────┐
                    │  │   applier.py    │  Playwright Easy-Apply
                    │  │  Dice + LI flow │  gated by AUTO_APPLY
                    │  └────────┬────────┘
                    │           ▼
                    │  Application{applied|skipped|failed}
                    │           │
                    └─────┬─────┘
                          ▼
                ┌─────────────────────┐
                │  storage (commit)   │  Job + Application + Run
                │  + CSV export       │  data/applied_jobs.csv
                └──────────┬──────────┘
                           ▼
                ┌─────────────────────┐
                │   reporter.py       │  Jinja HTML → Resend
                │  daily digest email │
                └─────────────────────┘

   Side-channels (no-ops if unconfigured):
   ─ obs/tracing.py → Langfuse (LLM spans) + Arize Phoenix (OTel)
   ─ agents/llm.py  → Claude (default) | OpenAI (LLM_PROVIDER)
```

### Module map

| File | Role |
|---|---|
| [agents/cli.py](agents/cli.py) | Typer entrypoint — `job-hunt run` / `job-hunt schedule` |
| [agents/pipeline.py](agents/pipeline.py) | Orchestrator: scrape → score → dedupe → apply → report |
| [agents/scraper_dice.py](agents/scraper_dice.py) | Dice search scraper (5 pages × keywords × locations) |
| [agents/scraper_linkedin.py](agents/scraper_linkedin.py) | LinkedIn jobs scraper with cached `storage_state` |
| [agents/matcher.py](agents/matcher.py) | Resume↔JD cosine similarity via `all-MiniLM-L6-v2` |
| [agents/applier.py](agents/applier.py) | Easy-Apply automation — Dice 3-step wizard, LinkedIn modal |
| [agents/stealth.py](agents/stealth.py) | Anti-detection: random UA, viewport, human typing/scroll |
| [agents/reporter.py](agents/reporter.py) | Jinja HTML email via Resend |
| [agents/storage.py](agents/storage.py) | Async SQLAlchemy — `Job`, `Application`, `Run` + CSV export |
| [agents/llm.py](agents/llm.py) | Swappable Claude / OpenAI client |
| [scheduler/daily.py](scheduler/daily.py) | APScheduler async cron (America/Chicago) |
| [config/settings.py](config/settings.py) | Pydantic `Settings` from `.env` |
| [obs/tracing.py](obs/tracing.py) | Langfuse decorator + Phoenix OTel registration |

---

## Features

### Scraping
- **Dice (primary, tested)**: filters `easyApply=true`, last 14 days, 100/page, up to 5 pages × keyword × location.
- **LinkedIn (scaffolded, untested)**: filters set for last 24h (`f_TPR=r86400`), remote (`f_WT=2`), sorted by date. Runs concurrently with Dice via `asyncio.gather` when credentials are set.
- **Resilient**: a single scraper exception is captured per source — the other source still completes.
- **Stealth**: random user-agent, random viewport, human-cadence delays, mouse jitter, scroll, `navigator.webdriver` patched.

### Matching
- Local **sentence-transformers** (`all-MiniLM-L6-v2`) — no API cost per job.
- Resume read once (PDF via `pypdf` or text), embedding cached with `lru_cache`.
- Cosine similarity over normalized embeddings; threshold `MIN_MATCH_SCORE` (default `0.72`).

### Dedupe
- `Job.id = sha1(source:external_id)` — stable across runs.
- `upsert_job` returns `True` only on first sight → new vs. already-seen split.
- Re-runs cheap: previously-seen jobs skip the apply queue unless they have no `Application` row yet.

### Auto-apply (gated)
- **Off by default** (`AUTO_APPLY=false`) — first day is observe-only.
- Cap: `MAX_APPLIES_PER_RUN` (default `10`; `0` = unlimited — not recommended).
- **Dice flow (tested)**: persistent login (`data/dice_auth.json`) → click `apply-button` → walk wizard (Next × 3) → Submit → confirm via banner / URL redirect / `Applied` button state / submit-button-disappearance / page-text scan. If none of those signals fire, the submission is recorded as `applied_unconfirmed`, not `applied` — a submit click with no detectable confirmation is not counted toward the "applied" success metric, though it still counts against `MAX_APPLIES_PER_RUN` and won't be re-attempted next run.
- **LinkedIn flow (untested in practice)**: click `jobs-apply-button` → submit modal → wait for "application sent".
- Per-attempt outcome stored on `Application{status, message}`: `applied | applied_unconfirmed | skipped | failed`.

### Reporting
- HTML email via **Resend** (Jinja template).
- Stats line + sortable table: score / title / company / source / status.
- Skipped silently when `RESEND_API_KEY` or `REPORT_EMAIL_TO` missing.

### Persistence
- **SQLite** at `data/jobs.db` via async SQLAlchemy 2.0.
- Three tables: `jobs`, `applications`, `runs` (with `scraped_count`, `matched_count`, `applied_count`, `notes`).
- Idempotent CSV mirror at `data/applied_jobs.csv` for Excel / Sheets.

### Scheduling
- **APScheduler** AsyncIO cron, default 07:00 America/Chicago.
- `job-hunt schedule --hour 9 --minute 30` for custom time.

### Observability
- **Langfuse** decorator wraps LLM calls — auto-disabled if keys missing.
- **Arize Phoenix** OTel auto-instruments Anthropic + OpenAI calls. Run `python -m phoenix.server.main serve` (→ http://localhost:6006).

### LLM (optional, for future cover-letter / classification features)
- `agents/llm.py` exposes a uniform `complete(system, user)` interface.
- `LLM_PROVIDER=claude` (default, `claude-opus-4-7`) or `openai`.

---

## Quick start

```bash
cd ~/Desktop/llm-ai-projects/job-hunt-agent_dice

# 1. env
uv venv && source .venv/bin/activate
uv pip install -e .
python -m playwright install chromium

# 2. config
cp .env.example .env
# fill ANTHROPIC_API_KEY (or OPENAI_*), RESEND_API_KEY, REPORT_EMAIL_*,
# LINKEDIN_EMAIL/PASSWORD, DICE_EMAIL/PASSWORD, SEARCH_KEYWORDS, SEARCH_LOCATIONS

# 3. resume
cp /path/to/your-resume.pdf resumes/resume.pdf

# 4. dry run (AUTO_APPLY=false)
job-hunt run
# → JSON: {"scraped": N, "matched": M, "applied": 0, "report_id": "..."}
```

Once the first report looks right, flip `AUTO_APPLY=true` in `.env` and schedule:

```bash
job-hunt schedule --hour 7 --minute 0   # daily at 07:00 CT
```

---

## Configuration (`.env`)

| Key | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | — | LLM creds (optional today; reserved for future features) |
| `LLM_PROVIDER` | `claude` | `claude` or `openai` |
| `RESEND_API_KEY` | — | Email send; report skipped if blank |
| `REPORT_EMAIL_FROM` / `REPORT_EMAIL_TO` | — | Sender + recipient |
| `LINKEDIN_EMAIL` / `LINKEDIN_PASSWORD` | — | First-time login only; session cached |
| `DICE_EMAIL` / `DICE_PASSWORD` | — | Same — `data/dice_auth.json` |
| `SEARCH_KEYWORDS` | `QA Automation Engineer, SDET` | Comma-separated |
| `SEARCH_LOCATIONS` | `Remote` | Comma-separated |
| `MIN_MATCH_SCORE` | `0.72` | Cosine threshold for "matched" |
| `AUTO_APPLY` | `false` | Master gate for any submission |
| `MAX_APPLIES_PER_RUN` | `10` | 0 = uncapped — not recommended with `AUTO_APPLY=true` |
| `LANGFUSE_*` / `PHOENIX_COLLECTOR_ENDPOINT` | — | Tracing (optional) |

---

## Layout

```
agents/             # scraping, matching, applying, reporting, llm, stealth
config/settings.py  # Pydantic Settings from .env
scheduler/daily.py  # APScheduler cron
obs/tracing.py      # Langfuse + Phoenix
data/               # SQLite DB + cached auth JSON + applied_jobs.csv (gitignored)
resumes/            # your resume.pdf (gitignored)
tests/              # pytest suite
```

---

## Safety notes

- **Session files contain auth cookies** — `data/dice_auth.json` and `data/linkedin_auth.json` are sensitive; keep them gitignored.
- LinkedIn/Dice can rate-limit aggressive automation. Defaults are tuned for "one person job-hunting" cadence, not scale. Increase `MAX_APPLIES_PER_RUN` cautiously.
- Submission confirmation on Dice has multiple fallbacks (banner / redirect / button-state / button-disappearance) because Dice's confirmation UI has changed unannounced — see `_apply_dice` in [applier.py](agents/applier.py).

---

## Roadmap

- [ ] LLM cover-letter generator per job (wire into existing `agents/llm.py`)
- [ ] Adzuna / Indeed connectors
- [ ] Slack notifier alongside email
- [ ] RAGAS eval on matcher precision
