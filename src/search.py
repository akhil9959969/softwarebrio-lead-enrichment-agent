"""Optional Tavily enrichment for missing leadership LinkedIn URLs.

Runs only when TAVILY_API_KEY is set and a leadership member has no
LinkedIn URL yet. Without the key this module skips cleanly and the
pipeline continues with whatever the site itself provided.
"""

import logging
import os
import re

import httpx

logger = logging.getLogger(__name__)

TAVILY_ENDPOINT = "https://api.tavily.com/search"
LINKEDIN_IN_PATTERN = re.compile(
    r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+"
)


async def find_linkedin_url(name: str, domain: str) -> str | None:
    """Search Tavily for one person's LinkedIn profile. None if not found."""
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        logger.debug("TAVILY_API_KEY not set; skipping LinkedIn search")
        return None
    query = name + " " + domain + " site:linkedin.com/in"
    proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
    bundle = os.getenv("SSL_CERT_FILE", "").strip()
    verify = bundle if bundle and os.path.exists(bundle) else True
    try:
        async with httpx.AsyncClient(
            timeout=20.0, proxy=proxy, trust_env=False, verify=verify
        ) as client:
            response = await client.post(
                TAVILY_ENDPOINT,
                json={
                    "api_key": api_key,
                    "query": query,
                    "search_depth": "basic",
                    "max_results": 5,
                },
            )
        if response.status_code >= 400:
            logger.warning("Tavily HTTP %d for %s", response.status_code, name)
            return None
        payload = response.json()
    except Exception as exc:
        logger.warning("Tavily search failed for %s: %s", name, exc)
        return None

    for result in payload.get("results", []):
        url = str(result.get("url", ""))
        match = LINKEDIN_IN_PATTERN.search(url)
        if match:
            return match.group(0).rstrip("/")
    return None
