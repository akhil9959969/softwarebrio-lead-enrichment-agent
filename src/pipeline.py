"""Pipeline orchestration: scrape, clean, extract, enrich, report."""

import asyncio
import csv
import json
import logging
import re
import time
from pathlib import Path

from src.cleaner import (
    extract_emails_regex,
    extract_linkedin_links,
    generic_emails,
    html_to_clean_markdown,
)
from src.extractor import ExtractionError, LLMExtractor, MissingAPIKeyError
from src.scraper import Scraper, normalise_domain
from src.schemas import DomainResult, LeadIntelligence, LeadershipMember
from src.search import find_linkedin_url

logger = logging.getLogger(__name__)

MAX_CHARS_FOR_LLM = 24000
DOMAIN_PATTERN = re.compile(
    r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$"
)
AUDIENCE_SIGNALS = [
    (("developer", "developers", "api"), "developers and engineering teams"),
    (("enterprise", "enterprises"), "enterprise organisations"),
    (("startup", "startups"), "startups"),
    (("small business", "smb"), "small and medium businesses"),
    (("healthcare", "clinics", "hospitals"), "healthcare providers"),
    (("ecommerce", "e-commerce"), "e-commerce businesses"),
    (("teams of all sizes", "teams"), "business teams"),
]
LEADER_ROLE_PATTERN = re.compile(
    r"\b(Chief Executive Officer|Chief Technology Officer|Co-Founder|"
    r"Founder|CEO|CTO|COO|CFO|CPO|CMO|President|Managing Director)\b"
)
NAME_PATTERN = re.compile(
    r"\b([A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
)
LEADER_PAGE_HINTS = (
    "about", "team", "company", "leadership", "people", "founders",
    "management", "executives", "who-we-are",
)


def is_valid_domain(raw: str) -> bool:
    """True when the normalised input looks like a real domain."""
    return bool(DOMAIN_PATTERN.match(normalise_domain(raw)))


def _sentences(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        parts.extend(re.split(r"(?<=[.!?])\s+", line))
    cleaned = []
    for part in parts:
        part = " ".join(part.split()).strip()
        part = part.lstrip("*- ").strip()
        part = part.replace("**", "").replace(chr(35) * 2, "").replace("`", "")
        part = " ".join(part.split())
        if 40 <= len(part) <= 320 and part and part[0].isupper():
            cleaned.append(part if part.endswith((".", "!", "?")) else part + ".")
    return cleaned


def _partial_overview(domain: str, pages_markdown: dict[str, str]) -> str:
    company_token = domain.split(".")[0].lower()
    first_page = next(iter(pages_markdown.values()), "")
    header_lines = [line for line in first_page.splitlines() if line.strip()][:2]
    meta_line = header_lines[1].lower() if len(header_lines) > 1 else ""
    scored: list[tuple[int, int, str]] = []
    order = 0
    for page_index, markdown in enumerate(pages_markdown.values()):
        for sentence in _sentences(markdown):
            order += 1
            lowered = sentence.lower()
            score = 2 if page_index == 0 else 0
            if meta_line and lowered.rstrip(".") in meta_line:
                score += 5
            if company_token in lowered:
                score += 2
            if any(word in lowered for word in (
                    "platform", "software", "helps", "build", "enables",
                    "provides", "api")):
                score += 1
            if any(bad in lowered for bad in (
                    "cookie", "privacy", "terms", "sign up", "log in",
                    "learn about", "get started", "industry leaders")):
                score -= 5
            if " | " in sentence or '"' in sentence or "*" in sentence:
                score -= 4
            if "entirely" in lowered or "backend" in lowered or "$" in sentence:
                score -= 3
            if lowered.startswith(("about ", "meet ", "how ")):
                score -= 4
            if re.search(r"\b(we|our|i)\b", lowered):
                score -= 3
            scored.append((-score, order, sentence))
    scored.sort()
    picked: list[str] = []
    for _, _, sentence in scored:
        lowered = sentence.lower()
        if any(lowered in chosen.lower() or chosen.lower() in lowered
               for chosen in picked):
            continue
        picked.append(sentence)
        if len(picked) == 2:
            break
    if len(picked) == 2:
        return " ".join(picked)
    if len(picked) == 1:
        return picked[0] + " More detail was not clearly stated on the crawled pages."
    return ("The crawled pages did not contain a clear company description. "
            "Overview could not be determined from the site text alone.")


def _partial_icp(combined_markdown: str) -> str:
    lowered = combined_markdown.lower()
    audiences: list[str] = []
    for keywords, label in AUDIENCE_SIGNALS:
        if any(keyword in lowered for keyword in keywords) and label not in audiences:
            audiences.append(label)
        if len(audiences) == 3:
            break
    if not audiences:
        return "Not clearly stated on the crawled pages."
    return ("Based on the site wording, it appears to target "
            + ", ".join(audiences) + ".")


def _partial_leadership(pages_markdown: dict[str, str]) -> list[LeadershipMember]:
    leaders: list[LeadershipMember] = []
    seen: set[str] = set()
    for url, markdown in pages_markdown.items():
        if not any(hint in url.lower() for hint in LEADER_PAGE_HINTS):
            continue
        for line in markdown.splitlines():
            role_match = LEADER_ROLE_PATTERN.search(line)
            if not role_match or len(line) > 500:
                continue
            before = line[: role_match.start()].rstrip(" ,-|:")
            name_match = NAME_PATTERN.search(before[-60:])
            if not name_match:
                continue
            name = name_match.group(1)
            tail = before.rstrip().lower()
            tail = re.sub(r"[,\s]+[a-z]+['\u2019]s$", "", tail).rstrip(" ,")
            if tail.endswith(name.lower()) and name.lower() not in seen:
                seen.add(name.lower())
                leaders.append(LeadershipMember(
                    name=name, role=role_match.group(1), linkedin_url=None))
            if len(leaders) >= 8:
                return leaders
    return leaders


def _partial_data(domain: str, pages_markdown: dict[str, str],
                  combined_markdown: str,
                  contact_points: list[str]) -> LeadIntelligence:
    overview = _partial_overview(domain, pages_markdown)
    icp = _partial_icp(combined_markdown)
    leadership = _partial_leadership(pages_markdown)
    score = 0.0
    if "could not be determined" not in overview:
        score += 0.30
    if not icp.startswith("Not clearly stated"):
        score += 0.20
    if contact_points:
        score += 0.20
    if leadership:
        score += 0.20
    score += 0.10 * min(1.0, len(pages_markdown) / 4)
    return LeadIntelligence(
        company_overview=overview,
        target_audience_icp=icp,
        contact_points=contact_points,
        key_leadership=leadership,
        confidence_score=round(min(score, 0.85), 2),
    )


async def process_domain(raw_domain: str, scraper: Scraper) -> DomainResult:
    """Run one domain end to end. Never raises."""
    started = time.perf_counter()
    domain = normalise_domain(raw_domain)
    if not is_valid_domain(raw_domain):
        return DomainResult(
            domain=raw_domain.strip(), status="failed",
            duration_seconds=round(time.perf_counter() - started, 3),
            error="invalid domain: " + repr(raw_domain),
        )
    try:
        pages_html, crawl_errors = await scraper.scrape_domain(domain)
        if not pages_html:
            detail = "; ".join(crawl_errors) or "no readable pages"
            return DomainResult(
                domain=domain, status="failed", pages_crawled=0,
                duration_seconds=round(time.perf_counter() - started, 3),
                error=("could not crawl site: " + detail)[:500],
            )

        pages_markdown = {
            url: html_to_clean_markdown(html) for url, html in pages_html.items()
        }
        pages_markdown = {u: m for u, m in pages_markdown.items() if m}
        combined = "\n\n".join(
            "Source: " + url + "\n" + markdown
            for url, markdown in pages_markdown.items()
        )[:MAX_CHARS_FOR_LLM]

        all_html = "\n".join(pages_html.values())
        regex_emails = generic_emails(extract_emails_regex(all_html + "\n" + combined))
        linkedin_links = extract_linkedin_links(all_html)
        logger.info(
            "%s: pages=%d cleaned_chars=%d regex_emails=%s linkedin_links=%s",
            domain, len(pages_html), len(combined), regex_emails, linkedin_links,
        )

        status = "success"
        error_note: str | None = None
        prompt_tokens = 0
        completion_tokens = 0
        cost = 0.0
        try:
            extractor = LLMExtractor()
            data, prompt_tokens, completion_tokens, cost = await extractor.extract(
                domain, combined)
            seen_emails = set(regex_emails)
            kept_emails = [e for e in data.contact_points if e in seen_emails]
            merged = sorted(set(kept_emails) | seen_emails)
            seen_linkedin = {url.rstrip("/") for url in linkedin_links}
            lowered_text = combined.lower()
            leaders = []
            for member in data.key_leadership:
                if member.name.lower() not in lowered_text:
                    logger.warning(
                        "Dropping leader not found on site for %s: %s",
                        domain, member.name)
                    continue
                if member.linkedin_url and member.linkedin_url not in seen_linkedin:
                    member.linkedin_url = None
                leaders.append(member)
            data = data.model_copy(
                update={"contact_points": merged, "key_leadership": leaders})
        except MissingAPIKeyError as exc:
            status = "partial"
            error_note = str(exc)
            data = _partial_data(domain, pages_markdown, combined, regex_emails)
        except ExtractionError as exc:
            status = "partial"
            error_note = "LLM extraction failed, partial data used: " + str(exc)
            data = _partial_data(domain, pages_markdown, combined, regex_emails)

        for member in data.key_leadership:
            if not member.linkedin_url:
                found = await find_linkedin_url(member.name, domain)
                if found:
                    member.linkedin_url = found

        if crawl_errors and status == "success":
            logger.warning("%s: some pages failed: %s", domain, crawl_errors)
        return DomainResult(
            domain=domain, status=status, pages_crawled=len(pages_html),
            cleaned_char_count=len(combined), data=data,
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            estimated_cost_usd=cost,
            duration_seconds=round(time.perf_counter() - started, 3),
            error=error_note,
        )
    except Exception as exc:
        logger.exception("Unexpected failure for %s", domain)
        return DomainResult(
            domain=domain, status="failed",
            duration_seconds=round(time.perf_counter() - started, 3),
            error=("unexpected failure: " + str(exc))[:500],
        )


async def run_pipeline(domains: list[str]) -> list[DomainResult]:
    """Process domains together, each one on its own."""
    limit = asyncio.Semaphore(3)

    async def run_one(domain: str) -> DomainResult:
        async with limit:
            logger.info("Processing %s", domain)
            async with Scraper() as scraper:
                return await process_domain(domain, scraper)

    return list(await asyncio.gather(*(run_one(d) for d in domains)))


def write_outputs(results: list[DomainResult], json_path: str = "output.json",
                  csv_path: str = "output.csv") -> None:
    """Write pretty JSON plus a flattened CSV, one row per domain."""
    payload = [result.model_dump() for result in results]
    Path(json_path).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    fieldnames = [
        "domain", "status", "pages_crawled", "cleaned_char_count",
        "company_overview", "target_audience_icp", "contact_points",
        "key_leadership", "confidence_score", "prompt_tokens",
        "completion_tokens", "estimated_cost_usd", "duration_seconds", "error",
    ]
    with Path(csv_path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            data = result.data
            leadership = ""
            if data:
                leadership = "; ".join(
                    member.name + " (" + str(member.role or "role unknown") + ")"
                    + (" " + member.linkedin_url if member.linkedin_url else "")
                    for member in data.key_leadership
                )
            writer.writerow({
                "domain": result.domain,
                "status": result.status,
                "pages_crawled": result.pages_crawled,
                "cleaned_char_count": result.cleaned_char_count,
                "company_overview": data.company_overview if data else "",
                "target_audience_icp": data.target_audience_icp if data else "",
                "contact_points": "; ".join(data.contact_points) if data else "",
                "key_leadership": leadership,
                "confidence_score": data.confidence_score if data else "",
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "estimated_cost_usd": result.estimated_cost_usd,
                "duration_seconds": result.duration_seconds,
                "error": result.error or "",
            })


def print_summary(results: list[DomainResult]) -> None:
    """Print a small summary table."""
    header = ("domain", "status", "pages", "chars", "tokens", "cost_usd",
              "confidence", "seconds")
    rows = []
    for result in results:
        confidence = result.data.confidence_score if result.data else 0.0
        rows.append((
            result.domain, result.status, str(result.pages_crawled),
            str(result.cleaned_char_count),
            str(result.prompt_tokens + result.completion_tokens),
            format(result.estimated_cost_usd, ".6f"),
            format(confidence, ".2f"),
            format(result.duration_seconds, ".2f"),
        ))
    widths = [max(len(row[i]) for row in [header] + rows) for i in range(len(header))]
    for row in [header] + rows:
        print("  ".join(value.ljust(widths[i]) for i, value in enumerate(row)))


def main(domains: list[str], json_path: str = "output.json",
         csv_path: str = "output.csv") -> list[DomainResult]:
    """Synchronous entry point used by main.py."""
    results = asyncio.run(run_pipeline(domains))
    write_outputs(results, json_path, csv_path)
    print_summary(results)
    print("\nWrote " + json_path + " and " + csv_path)
    return results
