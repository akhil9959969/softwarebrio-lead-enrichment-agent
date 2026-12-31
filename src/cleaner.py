"""HTML cleaning: raw pages become compact markdown for the LLM.

Scripts, styles, SVGs, forms, and hidden nodes are decomposed, the main
content region is preferred, and markdownify converts what remains.
Raw HTML is never sent to the LLM.
"""

import re

from bs4 import BeautifulSoup
from markdownify import markdownify

STRIP_TAGS = [
    "script", "style", "svg", "noscript", "iframe", "canvas", "video",
    "audio", "picture", "form", "button", "nav", "footer", "header",
    "aside", "select", "input", "textarea",
]

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
LINKEDIN_PATTERN = re.compile(
    r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:in|company)/[A-Za-z0-9\-_%]+"
)
BLOCKED_EMAIL_DOMAINS = ("example.com", "example.org", "sentry.io", "wixpress.com")
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico")
BLOCKED_LOCAL_PARTS = ("noreply", "no-reply", "donotreply")


def html_to_clean_markdown(html: str, max_chars: int = 8000) -> str:
    """Convert one HTML page to clean, token-optimised markdown text."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")

    title = ""
    if soup.title:
        title = " ".join(soup.title.get_text(" ", strip=True).split())
    meta = soup.find("meta", attrs={"name": "description"}) or soup.find(
        "meta", attrs={"property": "og:description"}
    )
    meta_description = ""
    if meta:
        meta_description = " ".join((meta.get("content") or "").split())

    for tag in soup(STRIP_TAGS):
        tag.decompose()
    for tag in soup.find_all(attrs={"hidden": True}):
        tag.decompose()
    for tag in soup.find_all(style=re.compile(r"display\s*:\s*none", re.I)):
        tag.decompose()

    main = soup.find("main") or soup.find("article") or soup.body or soup
    markdown = markdownify(str(main), heading_style="ATX", strip=["img", "a"])

    lines: list[str] = []
    seen: set[str] = set()
    for raw_line in markdown.splitlines():
        line = " ".join(raw_line.split())
        if len(line) < 3:
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        lines.append(line)

    header_parts = [part for part in (title, meta_description) if part]
    body = "\n".join(lines)
    text = "\n".join(header_parts + [body]) if header_parts else body
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if len(text) > max_chars:
        truncated = text[:max_chars]
        cut = truncated.rfind("\n")
        if cut > max_chars // 2:
            truncated = truncated[:cut]
        text = truncated.rstrip()
    return text


def extract_emails_regex(text: str) -> list[str]:
    """Sorted, de-duplicated public emails found in text or raw HTML."""
    found: set[str] = set()
    for match in EMAIL_PATTERN.findall(text or ""):
        email = match.lower().strip(".,;:()<>[]\"'")
        local, _, domain = email.partition("@")
        if domain in BLOCKED_EMAIL_DOMAINS or domain.endswith(IMAGE_EXTENSIONS):
            continue
        if email.endswith(IMAGE_EXTENSIONS):
            continue
        if any(part in local for part in BLOCKED_LOCAL_PARTS):
            continue
        found.add(email)
    return sorted(found)


def extract_linkedin_links(html: str) -> list[str]:
    """Sorted, de-duplicated LinkedIn URLs present in the raw HTML."""
    found = {url.rstrip("/") for url in LINKEDIN_PATTERN.findall(html or "")}
    return sorted(found)


def generic_emails(emails: list[str]) -> list[str]:
    """Keep only generic inboxes such as hello, support, sales, contact."""
    generic_prefixes = {
        "info", "contact", "hello", "hi", "support", "help", "sales",
        "press", "media", "team", "office", "admin", "careers", "jobs",
        "partners", "partnerships", "business", "marketing", "privacy",
        "security", "legal", "feedback", "community", "events", "general",
        "enquiries", "inquiries", "connect", "demo", "success",
    }
    kept: list[str] = []
    for email in emails:
        local = email.split("@", 1)[0]
        first = re.split(r"[._\-+]", local)[0]
        if first in generic_prefixes or local in generic_prefixes:
            kept.append(email)
    return kept
