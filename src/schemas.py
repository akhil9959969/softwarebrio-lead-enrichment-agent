"""Strict Pydantic v2 schemas for structured lead-intelligence output.

The LLM must return data validating against LeadIntelligence. DomainResult
wraps one domain's outcome, success, partial, or failed, so a single bad
domain never crashes the whole run.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class LeadershipMember(BaseModel):
    """One key leader. LinkedIn URL only when actually discovered."""

    name: str = Field(min_length=2, max_length=120)
    role: Optional[str] = None
    linkedin_url: Optional[str] = None

    @field_validator("linkedin_url")
    @classmethod
    def validate_linkedin_url(cls, value: Optional[str]) -> Optional[str]:
        """Drop anything that is not a real LinkedIn profile or company URL."""
        if value is None:
            return None
        value = value.strip().rstrip("/")
        lowered = value.lower()
        if "linkedin.com/in/" in lowered or "linkedin.com/company/" in lowered:
            return value
        return None

    @field_validator("name", "role")
    @classmethod
    def strip_whitespace(cls, value: Optional[str]) -> Optional[str]:
        """Collapse repeated whitespace in names and roles."""
        if value is None:
            return None
        return " ".join(value.split()) or None


class LeadIntelligence(BaseModel):
    """The exact structured shape extracted for one company."""

    company_overview: str = Field(
        min_length=1,
        max_length=1200,
        description="Exactly 2 sentences describing what the company does.",
    )
    target_audience_icp: str = Field(
        min_length=1,
        max_length=800,
        description="Ideal customer profile, based only on the crawled text.",
    )
    contact_points: list[str] = Field(
        default_factory=list,
        description="Public generic email addresses found on the site.",
    )
    key_leadership: list[LeadershipMember] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0)

    @field_validator("contact_points")
    @classmethod
    def normalise_contact_points(cls, value: list[str]) -> list[str]:
        """Lowercase, trim, and de-duplicate contact emails."""
        cleaned: list[str] = []
        for email in value:
            email = email.strip().lower()
            if "@" in email and email not in cleaned:
                cleaned.append(email)
        return cleaned


class DomainResult(BaseModel):
    """Full per-domain result including crawl and LLM usage metadata."""

    domain: str
    status: Literal["success", "partial", "failed"]
    pages_crawled: int = 0
    cleaned_char_count: int = 0
    data: Optional[LeadIntelligence] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    duration_seconds: float = 0.0
    error: Optional[str] = None
