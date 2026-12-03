import hashlib
import json
import random
import re
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.logging_config import get_logger

logger = get_logger(__name__, service="scraper")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

PRICE_SELECTORS = [
    ".a-price .a-offscreen",                 # Amazon
    "[data-testid='price-wrap'] .f1",        # Walmart
    "[data-test='product-price']",           # Target
    ".priceView-customer-price span",        # Best Buy
    "[itemprop='price']",                    # Generic Schema microdata
    ".product-price",
    ".price",
]


def _parse_price_string(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return round(val, 2) if val >= 0.50 else None

    cleaned = re.sub(r"[^\d.]", "", str(raw).replace(",", ""))
    if not cleaned:
        return None
    try:
        val = float(cleaned)
        return round(val, 2) if val >= 0.50 else None
    except ValueError:
        return None


def _extract_from_json_ld(data: Any) -> float | None:
    if isinstance(data, list):
        for item in data:
            found = _extract_from_json_ld(item)
            if found is not None:
                return found
        return None

    if not isinstance(data, dict):
        return None

    # Direct Offer or AggregateOffer price
    if "price" in data:
        parsed = _parse_price_string(data["price"])
        if parsed is not None:
            return parsed

    if "lowPrice" in data:
        parsed = _parse_price_string(data["lowPrice"])
        if parsed is not None:
            return parsed

    # Nested offers block inside Product schema
    if "offers" in data:
        found = _extract_from_json_ld(data["offers"])
        if found is not None:
            return found

    if "@graph" in data:
        found = _extract_from_json_ld(data["@graph"])
        if found is not None:
            return found

    return None


def _extract_price_from_html(html: str) -> float | None:
    soup = BeautifulSoup(html, "html.parser")

    # 1. Schema.org JSON-LD (most reliable structured source)
    for script in soup.find_all("script", type="application/ld+json"):
        if not script.string:
            continue
        try:
            payload = json.loads(script.string.strip())
            price = _extract_from_json_ld(payload)
            if price is not None:
                return price
        except json.JSONDecodeError:
            continue

    # 2. OpenGraph / Meta tags
    meta_selectors = [
        ("meta", {"property": "product:price:amount"}),
        ("meta", {"property": "og:price:amount"}),
        ("meta", {"name": "twitter:data1"}),
        ("meta", {"itemprop": "price"}),
    ]
    for tag_name, attrs in meta_selectors:
        tag = soup.find(tag_name, attrs=attrs)
        if tag and tag.get("content"):
            price = _parse_price_string(tag["content"])
            if price is not None:
                return price

    # 3. Storefront CSS selectors
    for selector in PRICE_SELECTORS:
        for el in soup.select(selector):
            raw_val = el.get("content") or el.get_text(strip=True)
            price = _parse_price_string(raw_val)
            if price is not None:
                return price

    return None


def _fetch_html_httpx(url: str) -> str | None:
    try:
        with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=15.0) as client:
            resp = client.get(url)
            if resp.status_code == 200 and resp.text:
                return resp.text
            logger.warning(f"httpx returned status {resp.status_code} for {url}")
    except httpx.HTTPError as exc:
        logger.warning(f"httpx request failed for {url}: {exc}")
    return None


def _fetch_html_playwright(url: str) -> str | None:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=DEFAULT_HEADERS["User-Agent"],
                locale="en-US",
            )
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(2000)  # allow client-side price hydration
            html = page.content()
            browser.close()
            return html
    except Exception as exc:
        logger.error(f"Playwright scrape failed for {url}: {exc}")
        return None


def _mock_price(url: str) -> float:
    url_hash = int(hashlib.sha256(url.encode("utf-8")).hexdigest()[:8], 16)
    base_price = round(25.0 + (url_hash % 20000) / 100.0, 2)
    fluctuation = random.uniform(-0.12, 0.12)
    return round(max(1.00, base_price * (1.0 + fluctuation)), 2)


class ScrapeBlockedError(Exception):
    """Raised when a site's WAF blocks server-side scraping."""


class PriceNotFoundError(Exception):
    """Raised when a page loads but contains no extractable price."""


def fetch_product_price(url: str, last_price: float | None = None) -> float:
    if settings.use_mock_scraper:
        return _mock_price(url)

    html = _fetch_html_httpx(url)
    if html:
        price = _extract_price_from_html(html)
        if price is not None:
            return price

    rendered_html = _fetch_html_playwright(url)
    if rendered_html:
        if "Access Denied" in rendered_html or "edgesuite.net" in rendered_html:
            raise ScrapeBlockedError(f"WAF blocked server-side scrape for {url}")
        price = _extract_price_from_html(rendered_html)
        if price is not None:
            return price

    raise PriceNotFoundError(f"Unable to extract a valid price from {url}")