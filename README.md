# Autonomous Lead Enrichment Agent

A Python agent that takes a list of company domains, crawls each company's
own website (homepage plus relevant subpages such as about, team, company,
contact, and pricing), cleans the pages into compact markdown, and uses an
LLM with strict structured output to extract lead intelligence as JSON and
CSV:

- `company_overview` — exactly 2 sentences
- `target_audience_icp` — who the product is for
- `contact_points` — public generic emails found on the site
- `key_leadership` — name, role, and LinkedIn URL only when discovered
- `confidence_score` — 0.0 to 1.0

Nothing is invented. Emails, people, and LinkedIn URLs that are not on the
crawled pages stay empty, and LLM output is cross-checked against what was
actually seen on the site.

## Sample result

![Sample run result](docs/sample-result.svg)

## Architecture

![How it works](docs/architecture.svg)

```mermaid
flowchart LR
    CLI[main.py CLI] --> Pipeline[src/pipeline.py]
    Pipeline --> Scraper[src/scraper.py<br/>Playwright Chromium<br/>HTTP fallback]
    Scraper --> Cleaner[src/cleaner.py<br/>HTML to clean markdown<br/>regex emails + LinkedIn]
    Cleaner --> Extractor[src/extractor.py<br/>OpenAI SDK structured output<br/>Pydantic validation]
    Extractor --> Schemas[src/schemas.py]
    Pipeline --> Search[src/search.py<br/>optional Tavily LinkedIn lookup]
    Pipeline --> JSON[output.json]
    Pipeline --> CSV[output.csv]
```

| Module | Responsibility |
| --- | --- |
| `src/schemas.py` | Pydantic v2 models: `LeadershipMember`, `LeadIntelligence`, `DomainResult` |
| `src/scraper.py` | Async Playwright crawling, subpage discovery, HTTP fallback, bot/404/timeout handling |
| `src/cleaner.py` | HTML to clean markdown, email regex, LinkedIn link capture |
| `src/extractor.py` | LLM structured extraction, JSON-mode fallback, retries, token/cost logging |
| `src/search.py` | Optional Tavily search for missing leadership LinkedIn URLs |
| `src/pipeline.py` | Per-domain isolation, partial mode, JSON/CSV output, summary table |
| `main.py` | CLI entry point |

## Setup

Requires Python 3.11+.

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
copy .env.example .env
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
```

## Configuration (.env)

```env
LLM_API_KEY=your-key-here
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
LLM_INPUT_PRICE_PER_1M=0.15
LLM_OUTPUT_PRICE_PER_1M=0.60
TAVILY_API_KEY=
```

Any OpenAI-compatible provider works through `LLM_BASE_URL`, for example
Groq (`https://api.groq.com/openai/v1`), OpenAI
(`https://api.openai.com/v1`, model `gpt-4o-mini`), Together, or a local
Ollama server (`http://localhost:11434/v1`). `TAVILY_API_KEY` is optional
and only used to look up a missing leadership LinkedIn URL.

**No API key?** The agent does not crash. It still crawls live, cleans the
pages, captures regex emails and LinkedIn links, and returns each domain
with `status: "partial"` and a clear note, so the full pipeline can be
verified end to end before adding a key.

## Usage

```bash
# Default test domains: postman.com, supabase.com, vapi.ai
python main.py

# Custom domains
python main.py postman.com supabase.com vapi.ai
python main.py --domains postman.com,vapi.ai

# Custom output files and verbose logs
python main.py stripe.com --output-json output.json --output-csv output.csv -v
```

Output: pretty `output.json`, flattened `output.csv`, and a summary table
on stdout with status, pages crawled, cleaned characters, tokens, estimated
cost, confidence, and duration per domain.

## Tests

```bash
pytest -v
```

Tests are fully offline (no network): schema validation, HTML cleaning,
email/LinkedIn regex rules, subpage discovery, partial mode, and pipeline
resilience with a fake scraper.

## Error handling

- One domain failing never crashes the run; it becomes a `failed` record
  with the reason, and the remaining domains continue.
- Invalid domains, DNS failures, SSL errors, timeouts, 404s, and
  bot-blocker/CAPTCHA hints are caught per page and logged as warnings.
- Playwright failures fall back to a plain HTTP fetch; after two browser
  failures a circuit breaker stops retrying the browser for the run.
- LLM calls retry three times with exponential backoff on rate limits,
  timeouts, and connection errors. Structured parsing falls back to JSON
  mode plus Pydantic validation for providers without parse support.
- LLM emails and LinkedIn URLs are cross-checked against the crawled
  pages; anything not actually seen on the site is dropped.

## Bonus features

- Token and estimated-cost logging per domain (prices configurable in `.env`)
- Optional Tavily LinkedIn enrichment for leadership members
- CSV output alongside JSON
- Partial mode with honest confidence scoring when no LLM key is set
- Corporate proxy and custom CA bundle support via standard environment
  variables (`HTTPS_PROXY`, `SSL_CERT_FILE`)

## Design decisions

- **Clean before the LLM:** raw HTML is never sent to the model. Scripts,
  styles, SVGs, forms, navigation, and hidden nodes are stripped, the main
  content region is preferred, and text is capped per page and per domain
  to control token cost.
- **Structured output or nothing:** the model must return data validating
  against `LeadIntelligence`; invalid output is rejected, not passed on.
- **Leadership only from leadership pages** in partial mode, so customer
  testimonial names are never mistaken for company leaders.
- **Polite crawling:** desktop user agent, image/media/font requests
  blocked for speed, a short delay between subpage fetches, and a small
  page budget per domain.

## Limitations

- Sites behind strong bot protection may return `failed` or `partial`
  records; the reason is recorded per domain.
- Leadership and contact data depend on what the company publishes on its
  own site; many companies list neither, and the agent reports that
  honestly instead of guessing.
- Partial mode (no LLM key) uses deterministic heuristics, so overviews
  are less fluent than full LLM extraction.
