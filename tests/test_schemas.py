"""Offline tests for the Pydantic schemas. No network."""

import pytest
from pydantic import ValidationError

from src.schemas import DomainResult, LeadIntelligence, LeadershipMember


def test_confidence_score_range_enforced() -> None:
    """Confidence outside 0.0 to 1.0 must be rejected."""
    with pytest.raises(ValidationError):
        LeadIntelligence(
            company_overview="Acme does widgets. It is great.",
            target_audience_icp="Product teams.",
            confidence_score=1.5,
        )


def test_contact_points_normalised_and_deduped() -> None:
    """Emails are lowercased, trimmed, and de-duplicated."""
    data = LeadIntelligence(
        company_overview="Acme does widgets. It is great.",
        target_audience_icp="Product teams.",
        contact_points=[" Hello@Acme.com ", "hello@acme.com", "not-an-email"],
        confidence_score=0.8,
    )
    assert data.contact_points == ["hello@acme.com"]


def test_leadership_linkedin_url_validated() -> None:
    """Only real LinkedIn URLs survive; guesses become None."""
    member = LeadershipMember(
        name="Jane Doe", role="CEO",
        linkedin_url="https://www.linkedin.com/in/janedoe",
    )
    assert member.linkedin_url == "https://www.linkedin.com/in/janedoe"
    guessed = LeadershipMember(
        name="Jane Doe", role="CEO", linkedin_url="https://example.com/janedoe"
    )
    assert guessed.linkedin_url is None


def test_leadership_defaults_are_none() -> None:
    """Role and LinkedIn URL are optional."""
    member = LeadershipMember(name="Jane Doe")
    assert member.role is None
    assert member.linkedin_url is None


def test_domain_result_status_literal() -> None:
    """Status must be success, partial, or failed."""
    result = DomainResult(domain="acme.com", status="partial", error="no key")
    assert result.status == "partial"
    with pytest.raises(ValidationError):
        DomainResult(domain="acme.com", status="done")


def test_lead_intelligence_json_round_trip() -> None:
    """Model JSON validates back, which the JSON-mode fallback relies on."""
    data = LeadIntelligence(
        company_overview="Acme does widgets. It helps teams ship.",
        target_audience_icp="Product teams.",
        contact_points=["hello@acme.com"],
        key_leadership=[LeadershipMember(name="Jane Doe", role="CEO")],
        confidence_score=0.9,
    )
    restored = LeadIntelligence.model_validate_json(data.model_dump_json())
    assert restored == data
