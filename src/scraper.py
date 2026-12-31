"""Async crawler: Playwright Chromium first, plain HTTP as fallback.

The homepage is fetched with a headless browser so JavaScript-rendered
content is visible. Relevant same-domain subpages such as about, team,
leadership, company, contact, and pricing are discovered from homepage
links, up to MAX_SUBPAGES. Every failure, 404, bot blocker, CAPTCHA hint,
SSL error, DNS error, or timeout, is recorded as a warning and never
crashes the pipeline. If the browser cannot fetch a page at all, for
example behind a proxy it cannot tunnel through, an HTTP fetch is tried
before giving up on that page.
"""

import asyncio
import logging
import os
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAX_SUBPAGES = 4
PAGE_TIMEOUT_MS = 20000
NETWORKIDLE_TIMEOUT_MS = 5000
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SUBPAGE_PRIORITY = (
    "about", "team", "leadership", "company", "contact", "pricing",
    "people", "founders", "management", "executives", "who-we-are",
    "customers", "press", "support",
)
PROBE_PATHS = ("/about", "/company", "/team", "/contact", "/pricing")
SKIP_EXTENSIONS = (
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".zip", ".css",
    ".js", ".ico", ".mp4", ".woff", ".woff2",
)
BOT_HINTS = (
    "captcha", "verify you are human", "are you a robot",
    "access denied", "bot detection", "cloudflare ray id",
)


def normalise_domain(raw: str) -> str:
    """Strip scheme, path, and www prefix from a user supplied domain."""
    domain = raw.strip().lower()
    domain = domain.removeprefix("https://").removeprefix("http://")
    domain = domain.split("/")[0].split("?")[0].removeprefix("www.")
    return domain


def _same_domain(url: str, domain: str) -> bool:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def discover_subpages(homepage_url: str, domain: str, homepage_html: str,
                      limit: int = MAX_SUBPAGES) -> list[str]:
    """Pick the most relevant same-domain subpages from homepage links."""
    soup = BeautifulSoup(homepage_html or "", "html.parser")
    scored: list[tuple[int, str]] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        absolute = urljoin(homepage_url, anchor["href"].strip()).split("?")[0]
        absolute = absolute.split(chr(35))[0]
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        if not _same_domain(absolute, domain):
            continue
        path = parsed.path.rstrip("/") or "/"
        if path == "/" or path.lower().endswith(SKIP_EXTENSIONS):
            continue
        if absolute in seen:
            continue
        anchor_text = " ".join(anchor.get_text(" ", strip=True).split()).lower()
        haystack = path.lower() + " " + anchor_text
        score = 0
        for index, keyword in enumerate(SUBPAGE_PRIORITY):
            if keyword in haystack:
                score += (len(SUBPAGE_PRIORITY) - index) * 2
        if score == 0:
            continue
        score -= max(0, path.count("/") - 1) * 3
        seen.add(absolute)
        scored.append((-score, absolute))
    scored.sort()
    return [url for _, url in scored[:limit]]


def _proxy_from_env() -> str | None:
    return os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None


def _ca_bundle() -> str | bool:
    bundle = os.getenv("SSL_CERT_FILE", "").strip()
    return bundle if bundle and os.path.exists(bundle) else True


def _playwright_proxy() -> dict | None:
    proxy = _proxy_from_env()
    if not proxy:
        return None
    parsed = urlparse(proxy)
    config: dict = {
        "server": parsed.scheme + "://" + str(parsed.hostname) + ":" + str(parsed.port)
    }
    if parsed.username:
        config["username"] = parsed.username
    if parsed.password:
        config["password"] = parsed.password
    return config


def _bot_hint(html: str) -> str | None:
    lowered = (html or "")[:20000].lower()
    for hint in BOT_HINTS:
        if hint in lowered and len(html) < 30000:
            return hint
    return None


class Scraper:
    """Reusable async scraper holding one browser for the whole run."""

    def __init__(self) -> None:
        self._playwright = None
        self._browser = None
        self._browser_failures = 0

    async def __aenter__(self) -> "Scraper":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the browser and Playwright driver if they were started."""
        try:
            if self._browser is not None:
                await self._browser.close()
            if self._playwright is not None:
                await self._playwright.stop()
        except Exception:
            pass
        self._browser = None
        self._playwright = None

    async def _get_browser(self):
        if self._browser is not None:
            return self._browser
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        launch_kwargs: dict = {"headless": True}
        proxy = _playwright_proxy()
        if proxy:
            launch_kwargs["proxy"] = proxy
        self._browser = await self._playwright.chromium.launch(**launch_kwargs)
        return self._browser

    async def _fetch_playwright(self, url: str) -> tuple[str | None, str | None]:
        try:
            browser = await self._get_browser()
        except Exception as exc:
            return None, "playwright unavailable: " + str(exc)[:200]
        context = None
        try:
            context = await browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1280, "height": 800},
                ignore_https_errors=bool(os.getenv("SSL_CERT_FILE")),
            )
            page = await context.new_page()

            async def block_heavy(route) -> None:
                if route.request.resource_type in {"image", "media", "font"}:
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/*", block_heavy)
            response = await page.goto(
                url, timeout=PAGE_TIMEOUT_MS, wait_until="domcontentloaded"
            )
            try:
                await page.wait_for_load_state(
                    "networkidle", timeout=NETWORKIDLE_TIMEOUT_MS
                )
            except Exception:
                pass
            status = response.status if response else None
            if status is not None and status >= 400:
                return None, "HTTP " + str(status)
            html = await page.content()
            hint = _bot_hint(html)
            if hint:
                return None, "possible bot blocker or CAPTCHA: " + hint
            return html, None
        except Exception as exc:
            message = type(exc).__name__ + ": " + str(exc)
            return None, " ".join(message.split())[:300]
        finally:
            if context is not None:
                try:
                    await context.close()
                except Exception:
                    pass

    async def _fetch_http(self, url: str) -> tuple[str | None, str | None, str]:
        try:
            async with httpx.AsyncClient(
                timeout=20.0,
                follow_redirects=True,
                proxy=_proxy_from_env(),
                trust_env=False,
                verify=_ca_bundle(),
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"},
            ) as client:
                response = await client.get(url)
            if response.status_code >= 400:
                return None, "HTTP " + str(response.status_code), url
            content_type = response.headers.get("content-type", "")
            if "html" not in content_type and "text" not in content_type:
                return None, "non-HTML content: " + content_type, url
            hint = _bot_hint(response.text)
            if hint:
                return None, "possible bot blocker or CAPTCHA: " + hint, url
            return response.text, None, str(response.url)
        except Exception as exc:
            message = type(exc).__name__ + ": " + str(exc)
            return None, " ".join(message.split())[:300], url

    async def fetch_page(self, url: str) -> tuple[str, str | None, str | None]:
        """Fetch one page. Returns final URL, HTML or None, error or None."""
        if self._browser_failures < 2:
            html, error = await self._fetch_playwright(url)
            if html is not None:
                self._browser_failures = 0
                return url, html, None
            if error and error.startswith("HTTP 4"):
                return url, None, error
            self._browser_failures += 1
            logger.warning(
                "Playwright failed for %s (%s); HTTP fallback, failure %d/2",
                url, error, self._browser_failures,
            )
        html, error, final_url = await self._fetch_http(url)
        return final_url, html, error

    async def scrape_domain(self, raw_domain: str) -> tuple[dict[str, str], list[str]]:
        """Crawl homepage plus discovered subpages. Never raises."""
        domain = normalise_domain(raw_domain)
        pages_html: dict[str, str] = {}
        errors: list[str] = []
        homepage_url = "https://" + domain + "/"
        try:
            final_url, html, error = await self.fetch_page(homepage_url)
        except Exception as exc:
            return pages_html, [homepage_url + ": " + str(exc)[:300]]
        if html is None:
            errors.append(homepage_url + ": " + str(error))
            return pages_html, errors
        pages_html[final_url] = html

        subpages = discover_subpages(final_url, domain, html)
        if len(subpages) < min(3, MAX_SUBPAGES):
            for path in PROBE_PATHS:
                candidate = "https://" + domain + path
                if candidate not in subpages and len(subpages) < MAX_SUBPAGES:
                    subpages.append(candidate)

        for url in subpages[:MAX_SUBPAGES]:
            await asyncio.sleep(0.5)
            try:
                final_sub, sub_html, sub_error = await self.fetch_page(url)
            except Exception as exc:
                errors.append(url + ": " + str(exc)[:300])
                continue
            if sub_html is None:
                errors.append(url + ": " + str(sub_error))
            else:
                pages_html[final_sub] = sub_html
        return pages_html, errors


async def scrape_domain(raw_domain: str) -> tuple[dict[str, str], list[str]]:
    """Convenience wrapper crawling one domain with a fresh browser."""
    async with Scraper() as scraper:
        return await scraper.scrape_domain(raw_domain)
