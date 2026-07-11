"""Dice.com search scraper. Returns normalized Job rows (not yet scored).

Current markup (2026):
  div[data-testid='job-card']           — card container, has data-id
  a[data-testid='job-search-job-card-link']
      aria-label = "View Details for <title> (<id>)"
      href       = absolute URL to job-detail page
"""
from __future__ import annotations

import re
from urllib.parse import quote_plus

from playwright.async_api import async_playwright

from agents.stealth import (
    human_delay,
    human_scroll,
    random_mouse_jitter,
    random_ua,
    random_viewport,
)
from agents.storage import Job, job_fingerprint
from config import settings

SEARCH_URL = (
    "https://www.dice.com/jobs?q={q}&location={loc}&page={page}&pageSize=100"
    "&filters.postedDate=FOURTEEN&filters.easyApply=true"
)
MAX_PAGES = 5
_TITLE_RE = re.compile(r"^View Details for (.+) \([a-f0-9]+\)$")


async def scrape_dice() -> list[Job]:
    jobs: list[Job] = []
    seen: set[str] = set()
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        ctx = await browser.new_context(
            user_agent=random_ua(),
            viewport=random_viewport(),
            locale="en-US",
            timezone_id="America/Chicago",
        )
        await ctx.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        page = await ctx.new_page()

        for keyword in settings.keywords_list:
            for location in settings.locations_list:
                for page_num in range(1, MAX_PAGES + 1):
                    url = SEARCH_URL.format(
                        q=quote_plus(keyword), loc=quote_plus(location), page=page_num
                    )
                    await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                    await human_delay(1.5, 3.5)
                    try:
                        await page.wait_for_selector(
                            "div[data-testid='job-card']", timeout=30_000
                        )
                    except Exception:
                        break

                    await random_mouse_jitter(page)
                    await human_scroll(page, total_pixels=3000)
                    await human_delay(1.0, 2.5)

                    cards = await page.query_selector_all("div[data-testid='job-card']")
                    if not cards:
                        break
                    print(f"[scrape dice] page {page_num}: {len(cards)} cards")
                    page_added = 0
                    for card in cards:
                        external_id = await card.get_attribute("data-id") or ""
                        if not external_id or external_id in seen:
                            continue

                        link_el = await card.query_selector(
                            "a[data-testid='job-search-job-card-link']"
                        )
                        if not link_el:
                            continue
                        _raw_href = await link_el.get_attribute("href") or ""
                        href = _raw_href if _raw_href.startswith("http") else f"https://www.dice.com{_raw_href}"
                        aria = await link_el.get_attribute("aria-label") or ""
                        m = _TITLE_RE.match(aria)
                        title = m.group(1) if m else aria or "(unknown)"

                        text = (await card.inner_text()).strip()
                        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
                        company = lines[0] if lines else ""
                        loc = location
                        for line in lines:
                            if "," in line and len(line) < 80 and line != title:
                                loc = line
                                break

                        detail = await ctx.new_page()
                        description = ""
                        try:
                            await detail.goto(href, wait_until="domcontentloaded", timeout=45_000)
                            await human_delay(0.8, 2.0)
                            await random_mouse_jitter(detail)
                            desc_el = await detail.query_selector(
                                "div[data-testid='jobDescriptionHtml'], "
                                "[data-testid='job-description'], #jobdescSec"
                            )
                            if desc_el:
                                description = (await desc_el.inner_text()).strip()
                            else:
                                description = text
                        except Exception:
                            description = text
                        finally:
                            await detail.close()

                        seen.add(external_id)
                        page_added += 1
                        jobs.append(
                            Job(
                                id=job_fingerprint("dice", external_id),
                                source="dice",
                                external_id=external_id,
                                title=title,
                                company=company,
                                location=loc,
                                url=href,
                                description=description,
                            )
                        )
                        await human_delay(0.5, 1.5)

                    if page_added == 0:
                        break

                    await human_delay(2.0, 5.0)

        await browser.close()
    return jobs
