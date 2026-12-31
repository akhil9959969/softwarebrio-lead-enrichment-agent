"""Offline tests for HTML cleaning and regex extraction. No network."""

from src.cleaner import (
    extract_emails_regex,
    extract_linkedin_links,
    generic_emails,
    html_to_clean_markdown,
)
from src.scraper import discover_subpages

SAMPLE_HTML = """
<html><head><title>Acme - Widgets for Teams</title>
<meta name="description" content="Acme builds widget software for product teams.">
<style>.x { color: red; }</style><script>alert(1)</script></head>
<body>
<nav><a href="/about">About</a><a href="/pricing">Pricing</a></nav>
<main>
<h1>Widgets for product teams</h1>
<p>Acme helps product teams plan and ship widgets in one place.</p>
<p>Contact hello@acme.com or jane.doe@acme.com for details.</p>
<svg><path d="M0 0"/></svg>
<img src="logo.png" alt="logo">
</main>
<footer>Copyright Acme</footer>
</body></html>
"""


def test_cleaner_strips_scripts_styles_svg_and_footer() -> None:
    """Boilerplate and code must never reach the LLM text."""
    text = html_to_clean_markdown(SAMPLE_HTML)
    assert "alert(1)" not in text
    assert "color: red" not in text
    assert "Copyright Acme" not in text
    assert "Widgets for product teams" in text
    assert "Acme builds widget software" in text


def test_cleaner_truncates_to_max_chars() -> None:
    """Cleaned markdown respects the character budget."""
    html = "<html><body><main>" + "".join(
        "<p>Paragraph number " + str(i) + " with useful company text.</p>"
        for i in range(200)
    ) + "</main></body></html>"
    assert len(html_to_clean_markdown(html, max_chars=1000)) <= 1000


def test_extract_emails_regex_filters_blocked() -> None:
    """Image files, example domains, and noreply inboxes are filtered."""
    text = (
        "hello@acme.com sales@acme.com logo@acme.png test@example.com "
        "errors@sentry.io noreply@acme.com hello@acme.com"
    )
    assert extract_emails_regex(text) == ["hello@acme.com", "sales@acme.com"]


def test_generic_emails_keeps_only_generic_inboxes() -> None:
    """Personal inboxes are dropped, generic ones kept."""
    emails = ["hello@acme.com", "jane.doe@acme.com", "support-team@acme.com"]
    assert generic_emails(emails) == ["hello@acme.com", "support-team@acme.com"]


def test_extract_linkedin_links() -> None:
    """LinkedIn profile and company URLs are captured and de-duplicated."""
    html = (
        '<a href="https://www.linkedin.com/in/janedoe">Jane</a>'
        '<a href="https://www.linkedin.com/company/acme">Acme</a>'
        '<a href="https://www.linkedin.com/in/janedoe">Jane again</a>'
    )
    assert extract_linkedin_links(html) == [
        "https://www.linkedin.com/company/acme",
        "https://www.linkedin.com/in/janedoe",
    ]


def test_discover_subpages_prioritises_relevant_same_domain() -> None:
    """About, team, and pricing beat blog posts and external links."""
    html = """
    <a href="/blog/post-1">Blog</a>
    <a href="https://other.com/about">External about</a>
    <a href="/pricing">Pricing</a>
    <a href="/team">Team</a>
    <a href="/about">About</a>
    <a href="/logo.png">Logo</a>
    """
    found = discover_subpages("https://acme.com/", "acme.com", html, limit=4)
    assert set(found) == {
        "https://acme.com/about",
        "https://acme.com/team",
        "https://acme.com/pricing",
    }
