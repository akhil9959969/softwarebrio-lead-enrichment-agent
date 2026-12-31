"""LLM extraction with strict structured output via the OpenAI SDK.

Works with any OpenAI-compatible provider through LLM_BASE_URL: Groq,
OpenAI, Together, or a local Ollama server. The primary path uses
beta.chat.completions.parse with response_format=LeadIntelligence.
Providers that do not support structured parsing fall back to JSON mode
plus Pydantic validation. Transient failures retry three times with
exponential backoff. Token usage and estimated cost are always logged.
"""

import asyncio
import logging
import os

from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, RateLimitError

from src.schemas import LeadIntelligence

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "llama-3.3-70b-versatile"
MAX_RETRIES = 3

SYSTEM_PROMPT = """You are a precise B2B lead-enrichment analyst.
You receive cleaned markdown crawled from a company's own website.
Extract ONLY facts present in that text. Never invent or guess emails,
people, roles, or LinkedIn URLs. If something is not in the text, use an
empty list, or state clearly that it is not stated on the site.

Fields:
- company_overview: exactly 2 sentences describing what the company does.
- target_audience_icp: who the product is for, based only on the text.
- contact_points: public GENERIC email addresses found verbatim in the
  text, such as hello, support, or sales inboxes. No personal emails.
- key_leadership: leaders named in the text, each with name, role, and
  linkedin_url only when the exact URL appears in the text, else null.
- confidence_score: 0.0 to 1.0, how complete and explicit the source
  text was for the fields above.
"""


class MissingAPIKeyError(RuntimeError):
    """Raised when no LLM API key is configured."""


class ExtractionError(RuntimeError):
    """Raised when the LLM cannot produce valid structured output."""


def estimate_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate cost from configurable per-million-token prices."""
    input_price = float(os.getenv("LLM_INPUT_PRICE_PER_1M", "0.15"))
    output_price = float(os.getenv("LLM_OUTPUT_PRICE_PER_1M", "0.60"))
    cost = prompt_tokens / 1_000_000 * input_price
    cost += completion_tokens / 1_000_000 * output_price
    return round(cost, 6)


class LLMExtractor:
    """Structured extractor bound to one OpenAI-compatible provider."""

    def __init__(self) -> None:
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.base_url = os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL).strip()
        self.model = os.getenv("LLM_MODEL", DEFAULT_MODEL).strip()
        if not self.api_key or self.api_key in {"your-key-here", "placeholder"}:
            raise MissingAPIKeyError(
                "LLM_API_KEY is not set. Add a real Groq or OpenAI key to "
                ".env for full LLM extraction; running in partial mode."
            )
        self.client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)

    async def _parse_structured(self, messages: list[dict]):
        return await self.client.beta.chat.completions.parse(
            model=self.model,
            messages=messages,
            temperature=0.1,
            response_format=LeadIntelligence,
        )

    async def _parse_json_mode(self, messages: list[dict]):
        schema_hint = (
            "Reply with ONLY one JSON object with keys company_overview, "
            "target_audience_icp, contact_points, key_leadership (list of "
            "objects with name, role, linkedin_url), confidence_score."
        )
        return await self.client.chat.completions.create(
            model=self.model,
            messages=messages + [{"role": "user", "content": schema_hint}],
            temperature=0.1,
            response_format={"type": "json_object"},
        )

    async def extract(
        self, domain: str, cleaned_markdown: str
    ) -> tuple[LeadIntelligence, int, int, float]:
        """Extract LeadIntelligence plus prompt tokens, completion tokens, cost."""
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Domain: " + domain + "\n\nCleaned website markdown:\n"
                + cleaned_markdown,
            },
        ]
        last_error: Exception | None = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                try:
                    completion = await self._parse_structured(messages)
                    parsed = completion.choices[0].message.parsed
                    if parsed is None:
                        raise ExtractionError("Structured parse returned no object")
                    data = parsed
                except (RateLimitError, APITimeoutError, APIConnectionError):
                    raise
                except Exception as structured_error:
                    logger.warning(
                        "Structured parse unsupported or invalid for %s (%s); "
                        "falling back to JSON mode",
                        domain, structured_error,
                    )
                    completion = await self._parse_json_mode(messages)
                    content = completion.choices[0].message.content or ""
                    data = LeadIntelligence.model_validate_json(content)
                usage = completion.usage
                prompt_tokens = usage.prompt_tokens if usage else 0
                completion_tokens = usage.completion_tokens if usage else 0
                cost = estimate_cost_usd(prompt_tokens, completion_tokens)
                logger.info(
                    "%s: model=%s prompt_tokens=%d completion_tokens=%d "
                    "estimated_cost_usd=%.6f",
                    domain, self.model, prompt_tokens, completion_tokens, cost,
                )
                return data, prompt_tokens, completion_tokens, cost
            except (RateLimitError, APITimeoutError, APIConnectionError) as exc:
                last_error = exc
                if attempt == MAX_RETRIES:
                    break
                delay = 2 ** attempt
                logger.warning(
                    "Transient LLM error for %s (attempt %d/%d): %s; "
                    "retrying in %ds",
                    domain, attempt, MAX_RETRIES, exc, delay,
                )
                await asyncio.sleep(delay)
            except Exception as exc:
                raise ExtractionError(str(exc)[:400]) from exc
        raise ExtractionError(
            "LLM failed after " + str(MAX_RETRIES) + " attempts: " + str(last_error)
        )
