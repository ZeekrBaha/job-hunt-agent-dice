"""LinkedIn Jobs scraper with persisted auth session (storage_state.json)."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote_plus

from playwright.async_api import async_playwright, BrowserContext

from agents.storage import Job, job_fingerprint
from config import settings

AUTH_FILE = settings.data_dir / "linkedin_auth.json"
SEARCH_URL = (
    "https://www.linkedin.com/jobs/search/?keywords={q}&location={loc}"
    "&f_TPR=r86400&f_WT=2&sortBy=DD"
)


async def _login(ctx: BrowserContext) -> None:
    page = await ctx.new_page()
    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    await page.fill("input#username", settings.linkedin_email)
    await page.fill("input#password", settings.linkedin_password)
    await page.click("button[type='submit']")
    await page.wait_for_url("**/feed/**", timeout=60_000)
    await ctx.storage_state(path=AUTH_FILE.as_posix())
    await page.close()


async def scrape_linkedin() -> list[Job]:
    jobs: list[Job] = []
    if not settings.linkedin_email and not AUTH_FILE.exists():
        return jobs
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            storage_state=AUTH_FILE.as_posix() if AUTH_FILE.exists() else None
        )
        if not AUTH_FILE.exists():
            await _login(ctx)

        page = await ctx.new_page()
        for keyword in settings.keywords_list:
            for location in settings.locations_list:
                url = SEARCH_URL.format(q=quote_plus(keyword), loc=quote_plus(location))
                await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                await page.wait_for_selector("div.job-card-container", timeout=30_000)

                cards = await page.query_selector_all("div.job-card-container")
                for card in cards[:25]:
                    title_el = await card.query_selector("a.job-card-list__title")
                    company_el = await card.query_selector(".job-card-container__primary-description")
                    loc_el = await card.query_selector(".job-card-container__metadata-item")
                    if not title_el:
                        continue

                    title = (await title_el.inner_text()).strip()
                    href = await title_el.get_attribute("href") or ""
                    if href.startswith("/"):
                        href = "https://www.linkedin.com" + href
                    external_id = href.split("/view/")[-1].split("?")[0] or href
                    company = (await company_el.inner_text()).strip() if company_el else ""
                    loc = (await loc_el.inner_text()).strip() if loc_el else location

                    await card.click()
                    await page.wait_for_selector("div.jobs-description__content", timeout=20_000)
                    desc_el = await page.query_selector("div.jobs-description__content")
                    description = (await desc_el.inner_text()).strip() if desc_el else ""

                    jobs.append(
                        Job(
                            id=job_fingerprint("linkedin", external_id),
                            source="linkedin",
                            external_id=external_id,
                            title=title,
                            company=company,
                            location=loc,
                            url=href,
                            description=description,
                        )
                    )

        await browser.close()
    return jobs
