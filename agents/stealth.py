"""Anti-detection helpers: random delays, human-like mouse/keyboard, jitter."""
from __future__ import annotations

import asyncio
import random

from playwright.async_api import Page


async def human_delay(lo: float = 0.8, hi: float = 2.5) -> None:
    await asyncio.sleep(random.uniform(lo, hi))


async def human_typing_delay() -> float:
    return random.uniform(0.03, 0.12)


async def human_type(page: Page, selector: str, text: str) -> None:
    await page.click(selector)
    await asyncio.sleep(random.uniform(0.2, 0.6))
    for ch in text:
        await page.keyboard.type(ch, delay=int(random.uniform(50, 150)))
        if random.random() < 0.08:
            await asyncio.sleep(random.uniform(0.1, 0.35))


async def random_mouse_jitter(page: Page) -> None:
    vp = page.viewport_size
    if not vp:
        return
    w, h = vp["width"], vp["height"]
    x = random.randint(100, w - 100)
    y = random.randint(100, h - 100)
    await page.mouse.move(x, y, steps=random.randint(5, 15))
    await asyncio.sleep(random.uniform(0.1, 0.4))


async def human_scroll(page: Page, total_pixels: int = 2000) -> None:
    remaining = total_pixels
    while remaining > 0:
        chunk = random.randint(200, 600)
        await page.mouse.wheel(0, chunk)
        remaining -= chunk
        await asyncio.sleep(random.uniform(0.15, 0.5))


async def human_click(page: Page, selector: str) -> None:
    el = await page.wait_for_selector(selector, state="visible", timeout=10_000)
    if el:
        box = await el.bounding_box()
        if box:
            x = box["x"] + box["width"] * random.uniform(0.2, 0.8)
            y = box["y"] + box["height"] * random.uniform(0.2, 0.8)
            await page.mouse.move(x, y, steps=random.randint(3, 8))
            await asyncio.sleep(random.uniform(0.1, 0.3))
            await page.mouse.click(x, y)
            return
    await el.click()


USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
]

VIEWPORTS = [
    {"width": 1440, "height": 900},
    {"width": 1536, "height": 864},
    {"width": 1280, "height": 800},
    {"width": 1920, "height": 1080},
    {"width": 1366, "height": 768},
]


def random_ua() -> str:
    return random.choice(USER_AGENTS)


def random_viewport() -> dict:
    return random.choice(VIEWPORTS)
