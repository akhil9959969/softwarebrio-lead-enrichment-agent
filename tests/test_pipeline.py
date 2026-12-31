"""Offline pipeline resilience tests with a fake scraper. No network."""

import asyncio
import os

from src.pipeline import is_valid_domain, process_domain, write_outputs
from src.schemas import DomainResult

GOOD_HTML = """
<html><head><title>Acme</title>
<meta name="description" content="Acme builds widget software for product teams. It helps teams ship faster.">
</head><body><main>
<h1>Widgets for product teams</h1>
<p>Acme is a platform that helps product teams plan and ship widgets.</p>
<p>Email hello@acme.com for a demo.</p>
</main></body></html>
"""

TEAM_HTML = """
<html><body><main><h1>Our Team</h1>
<p>Jane Doe, CEO</p>
<p>Acme helps developers and enterprise teams build widgets faster.</p>
</main></body></html>
"""


class FakeScraper:
    """Returns canned pages, or raises for domains containing bad."""

    async def scrape_domain(self, domain: str):
        """Mimic Scraper.scrape_domain without any network access."""
        if "bad" in domain:
            raise RuntimeError("dns exploded")
        if "blocked" in domain:
            return {}, ["https://" + domain + "/: HTTP 403"]
        return {
            "https://" + domain + "/": GOOD_HTML,
            "https://" + domain + "/team": TEAM_HTML,
        }, []


def _run(domain: str) -> DomainResult:
    os.environ.pop("LLM_API_KEY", None)
    os.environ.pop("TAVILY_API_KEY", None)
    return asyncio.run(process_domain(domain, FakeScraper()))


def test_invalid_domain_is_failed_entry_not_crash() -> None:
    """Garbage input becomes a failed record."""
    result = _run("not a domain!!")
    assert result.status == "failed"
    assert result.error and "invalid domain" in result.error
    assert is_valid_domain("postman.com")
    assert not is_valid_domain("localhost")
    assert not is_valid_domain("")


def test_blocked_domain_is_failed_entry_not_crash() -> None:
    """A bot-blocked site becomes a failed record with the reason."""
    result = _run("blocked.com")
    assert result.status == "failed"
    assert result.error and "403" in result.error


def test_scraper_crash_is_isolated() -> None:
    """Even an exploding scraper cannot crash the pipeline."""
    result = _run("bad.com")
    assert result.status == "failed"
    assert result.error


def test_partial_mode_without_llm_key() -> None:
    """No API key still yields real partial data from the crawled pages."""
    result = _run("acme.com")
    assert result.status == "partial"
    assert result.error and "LLM_API_KEY" in result.error
    assert result.pages_crawled == 2
    assert result.cleaned_char_count > 0
    assert result.data is not None
    assert result.data.contact_points == ["hello@acme.com"]
    assert result.data.key_leadership[0].name == "Jane Doe"
    assert result.data.key_leadership[0].linkedin_url is None
    assert 0.0 < result.data.confidence_score <= 0.85


def test_write_outputs_json_and_csv(tmp_path) -> None:
    """Both output files are written with one record per domain."""
    results = [_run("acme.com"), _run("blocked.com")]
    json_path = tmp_path / "output.json"
    csv_path = tmp_path / "output.csv"
    write_outputs(results, str(json_path), str(csv_path))
    assert '"domain": "acme.com"' in json_path.read_text()
    csv_text = csv_path.read_text()
    assert "acme.com,partial" in csv_text
    assert "blocked.com,failed" in csv_text
