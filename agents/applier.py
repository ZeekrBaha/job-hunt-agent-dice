"""Auto-applier. Gated by settings.auto_apply.

Dice flow (matches working Selenium bot):
  1. Login once at https://www.dice.com/dashboard/login
  2. For each job URL: click Easy Apply → click Next (resume already on profile) → Submit
  3. Skip if button absent (external application).

LinkedIn flow: easy-apply modal → Submit.
"""
from __future__ import annotations

from playwright.async_api import async_playwright, Page, BrowserContext

from agents.stealth import (
    human_click,
    human_delay,
    human_type,
    random_mouse_jitter,
    random_ua,
    random_viewport,
)
from agents.storage import Application, Job
from config import settings

DICE_AUTH_FILE = settings.data_dir / "dice_auth.json"
LI_AUTH_FILE = settings.data_dir / "linkedin_auth.json"

_SUCCESS_PHRASES = (
    "application submitted",
    "you've applied",
    "application sent",
    "thanks for applying",
    "successfully applied",
    "your application",
    "applied successfully",
    "application complete",
    "application received",
)


def resolve_dice_apply_confirmation(
    *,
    banner_found: bool,
    current_url: str,
    url_before_submit: str,
    applied_button_found: bool,
    submit_button_present: bool,
    page_text: str,
) -> tuple[str, str]:
    """Decide the apply outcome from the signals gathered after clicking Submit.

    Pulled out of _apply_dice as a pure function so the confirmation logic
    is testable without mocking a Playwright Page.
    """
    if banner_found:
        return "applied", "dice easy-apply (confirmed)"

    if current_url != url_before_submit or "wizard" not in current_url:
        return "applied", f"submitted (url changed to {current_url.split('?')[0]})"

    if applied_button_found:
        return "applied", "dice easy-apply (button changed to Applied)"

    if not submit_button_present:
        return "applied", "submitted (submit button disappeared)"

    matched = next((p for p in _SUCCESS_PHRASES if p in page_text.lower()), None)
    if matched:
        return "applied", f"submitted (page text: {matched!r})"

    # Submit was clicked but Dice UI shows no detectable confirmation signal.
    # Report this distinctly from a confirmed apply — collapsing it into
    # "applied" made the applied_count metric count submissions we never
    # actually verified went through.
    return "applied_unconfirmed", "submitted (unconfirmed — no banner/redirect/button signal detected)"


async def _dice_login(ctx: BrowserContext) -> bool:
    if DICE_AUTH_FILE.exists():
        page = await ctx.new_page()
        try:
            await page.goto("https://www.dice.com/dashboard", wait_until="domcontentloaded")
            await human_delay(2.0, 4.0)
            try:
                email_input = await page.query_selector("input[type='email']")
            except Exception:
                email_input = None
            if email_input:
                print("[dice login] cached session stale — re-logging in")
                DICE_AUTH_FILE.unlink(missing_ok=True)
            else:
                return True
        finally:
            await page.close()

    if not settings.dice_email or not settings.dice_password:
        return False
    page = await ctx.new_page()
    try:
        await page.goto("https://www.dice.com/dashboard/login", wait_until="domcontentloaded")
        await human_delay(1.0, 2.5)
        await page.wait_for_selector("input[type='email']", timeout=15_000)
        await human_type(page, "input[type='email']", settings.dice_email)
        await human_delay(0.5, 1.2)
        await human_click(page, "button[data-testid='sign-in-button']")
        await human_delay(1.0, 2.5)
        await page.wait_for_selector("input[type='password']", timeout=15_000)
        await human_type(page, "input[type='password']", settings.dice_password.get_secret_value())
        await human_delay(0.5, 1.0)
        submit = await page.query_selector(
            "button[data-testid='submit-password-button'], button[type='submit']"
        )
        if submit:
            await submit.click()
        try:
            await page.wait_for_url(
                lambda u: "/dashboard/login" not in u, timeout=45_000
            )
        except Exception:
            pass
        await human_delay(1.5, 3.0)

        if "/dashboard/login" in page.url:
            print(f"[dice login] failed: still on login page ({page.url})")
            return False

        print(f"[dice login] landed on {page.url}")
        await ctx.storage_state(path=DICE_AUTH_FILE.as_posix())
        return True
    except Exception as e:
        print(f"[dice login] {e!r}")
        return False
    finally:
        await page.close()


async def _click_first(page: Page, selectors: list[str], timeout_ms: int = 10_000) -> bool:
    for sel in selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=timeout_ms, state="visible")
            if el:
                await human_delay(0.2, 0.6)
                await el.click()
                return True
        except Exception:
            continue
    return False


async def _apply_dice(page: Page, job: Job) -> tuple[str, str]:
    job_url = job.url if job.url.startswith("http") else f"https://www.dice.com{job.url}"
    await page.goto(job_url, wait_until="domcontentloaded", timeout=45_000)
    await human_delay(1.5, 3.5)
    await random_mouse_jitter(page)

    apply_el = await page.query_selector("[data-testid='apply-button']")
    if not apply_el:
        return "skipped", "no apply button"
    text = ((await apply_el.inner_text()) or "").strip().lower()
    if "applied" in text and "apply" != text:
        return "skipped", "already applied"
    href = await apply_el.get_attribute("href") or ""
    if not href:
        return "skipped", f"apply button has no href (text={text!r})"
    wizard_url = href if href.startswith("http") else f"https://www.dice.com{href}"
    await human_delay(0.5, 1.5)
    await page.goto(wizard_url, wait_until="domcontentloaded", timeout=45_000)
    await human_delay(2.0, 4.0)
    await random_mouse_jitter(page)

    for step in range(3):
        submit = await page.query_selector("button:has-text('Submit')")
        if submit and await submit.is_visible():
            break
        clicked = await _click_first(
            page,
            ["button[type='submit']:has-text('Next')", "button:has-text('Next')"],
            timeout_ms=8_000,
        )
        if not clicked:
            break
        await human_delay(1.5, 3.0)

    if not await _click_first(
        page,
        ["button:has-text('Submit')", "button[data-testid='submit-application']"],
        timeout_ms=10_000,
    ):
        return "failed", "submit button not found"

    url_before_submit = page.url
    await human_delay(5.0, 8.0)

    # Give the success banner a chance to appear before gathering the rest
    # of the signals — this is also a real wait, not just a detection check.
    banner_found = False
    try:
        await page.wait_for_selector(
            "text=/application submitted|you.?ve applied|application sent|thanks for applying|successfully applied|your application|application complete|applied successfully/i",
            timeout=10_000,
        )
        banner_found = True
    except Exception:
        pass

    current_url = page.url
    applied_button_found = bool(
        await page.query_selector("[data-testid='apply-button']:has-text('Applied')")
    )
    submit_button_present = bool(await page.query_selector("button:has-text('Submit')"))
    try:
        page_text = (await page.inner_text("body")) or ""
    except Exception:
        page_text = ""

    return resolve_dice_apply_confirmation(
        banner_found=banner_found,
        current_url=current_url,
        url_before_submit=url_before_submit,
        applied_button_found=applied_button_found,
        submit_button_present=submit_button_present,
        page_text=page_text,
    )


async def _apply_linkedin(page: Page, job: Job) -> tuple[str, str]:
    job_url = job.url if job.url.startswith("http") else f"https://www.linkedin.com{job.url}"
    await page.goto(job_url, wait_until="domcontentloaded", timeout=45_000)
    await human_delay(1.5, 3.0)
    btn = await page.query_selector("button.jobs-apply-button")
    if not btn:
        return "skipped", "no easy-apply button"
    text = (await btn.inner_text()).strip().lower()
    if "easy apply" not in text:
        return "skipped", "external application"
    await human_delay(0.5, 1.0)
    await btn.click()
    try:
        submit = await page.wait_for_selector(
            "button[aria-label*='Submit application']", timeout=15_000
        )
        await human_delay(0.3, 0.8)
        await submit.click()
        await page.wait_for_selector("text=/application sent/i", timeout=15_000)
        return "applied", "linkedin easy-apply"
    except Exception as e:
        return "failed", str(e)[:200]


async def apply_to(jobs: list[Job]) -> list[Application]:
    results: list[Application] = []
    if not jobs:
        return results

    if not settings.auto_apply:
        for j in jobs:
            results.append(Application(job_id=j.id, status="skipped", message="AUTO_APPLY=false"))
        return results

    max_apps = settings.max_applies_per_run
    cap_text = f"{max_apps}" if max_apps > 0 else "∞"

    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                ],
            )
        except Exception as e:
            message = f"browser launch failed: {type(e).__name__}: {e}"
            for j in jobs:
                results.append(Application(job_id=j.id, status="failed", message=message[:500]))
            return results

        dice_ctx = await browser.new_context(
            storage_state=DICE_AUTH_FILE.as_posix() if DICE_AUTH_FILE.exists() else None,
            user_agent=random_ua(),
            viewport=random_viewport(),
            locale="en-US",
            timezone_id="America/Chicago",
        )
        await dice_ctx.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        print("[apply] logging into Dice…")
        logged_in = await _dice_login(dice_ctx)
        print(f"[apply] dice login: {'ok' if logged_in else 'FAILED'}")
        dice_page = await dice_ctx.new_page()

        li_ctx = await browser.new_context(
            storage_state=LI_AUTH_FILE.as_posix() if LI_AUTH_FILE.exists() else None,
            user_agent=random_ua(),
            viewport=random_viewport(),
        )
        li_page = await li_ctx.new_page()

        applied = 0
        for i, j in enumerate(jobs, 1):
            if max_apps > 0 and applied >= max_apps:
                results.append(
                    Application(job_id=j.id, status="skipped", message="over MAX_APPLIES")
                )
                continue
            print(
                f"[apply {i}/{len(jobs)}] [{j.source}] applied={applied}/{cap_text} "
                f"score={j.match_score:.2f} {j.title[:50]}"
            )
            if j.source == "dice":
                if not logged_in:
                    status, msg = "skipped", "dice login failed"
                else:
                    status, msg = await _apply_dice(dice_page, j)
            else:
                status, msg = await _apply_linkedin(li_page, j)
            print(f"                → {status} — {msg}")
            if status in ("applied", "applied_unconfirmed"):
                # A submit was actually clicked either way; count it against
                # the cap so an unconfirmed run doesn't bypass MAX_APPLIES.
                applied += 1
            results.append(Application(job_id=j.id, status=status, message=msg))
            await human_delay(3.0, 8.0)

        await browser.close()
    return results
