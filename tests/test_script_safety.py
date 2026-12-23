
from copy import deepcopy

import pytest

from engines.script_safety import ScriptSafetyPolicy

from engines.verification_report_models import (
    VerificationClaim,
    VerificationSource,
)


@pytest.fixture
def policy():

    return ScriptSafetyPolicy()


@pytest.fixture
def source_data():

    return {
        "source_id": "B001-S000",
        "batch_id": 1,
        "local_source_id": 0,
        "title": "noaa.gov",
        "url": "https://example.com/source",
        "domain": "noaa.gov",
        "domain_origin": "grounding_title",
        "category": "government",
        "review_priority": "high",
        "flags": [
            "destination_domain_unverified",
        ],
        "content_verified": False,
        "destination_verified": False,
        "peer_review_verified": False,
    }


@pytest.fixture
def claim_data():

    return {
        "claim_id": 1,
        "batch_id": 1,
        "original_text": "Test scientific claim",
        "category": "scientific",
        "priority": "medium",
        "status": "supported",
        "confidence": "high",
        "explanation": "Test assessment",
        "corrected_text": None,
        "supporting_source_ids": [
            "B001-S000"
        ],
        "contradicting_source_ids": [],
        "limitations": [
            "Original source not verified"
        ],
        "script_action": "include",
        "effective_script_action": "review",
        "policy_flags": ["policy_pending"],
        "policy_reasons": [
            "Policy has not been applied"
        ],
    }


@pytest.fixture
def sources(source_data):

    source = VerificationSource.model_validate(
        source_data
    )

    return {
        source.source_id: source
    }


def evaluate(policy, claim_data, sources):

    claim = VerificationClaim.model_validate(
        claim_data
    )

    return policy.evaluate_claim(
        claim,
        sources,
    )


def test_supported_claim_requires_review(
    policy, claim_data, sources
):

    result = evaluate(
        policy, claim_data, sources
    )

    assert result.script_action == "include"

    assert result.effective_script_action == "review"

    assert result.manual_review_required is True

    assert result.publication_approved is False


@pytest.mark.parametrize(
    "flag",
    [
        "independent_verification_pending",
        "source_content_unverified",
        "source_destination_unverified",
        "evidence_limitations_present",
        "manual_review_required",
    ],
)
def test_default_policy_flags(
    policy, claim_data, sources, flag
):

    result = evaluate(
        policy, claim_data, sources
    )

    assert flag in result.policy_flags

    assert "policy_pending" not in result.policy_flags


def test_hypothesis_flag(
    policy, claim_data, sources
):

    claim_data["category"] = "hypothesis"

    result = evaluate(
        policy, claim_data, sources
    )

    assert "hypothesis_claim" in result.policy_flags

    assert result.effective_script_action == "review"


def test_disputed_category(
    policy, claim_data, sources
):

    claim_data["category"] = "disputed"

    result = evaluate(
        policy, claim_data, sources
    )

    assert "disputed_category" in result.policy_flags


def test_high_priority(
    policy, claim_data, sources
):

    claim_data["priority"] = "high"

    result = evaluate(
        policy, claim_data, sources
    )

    assert "high_priority_claim" in result.policy_flags


def test_low_confidence(
    policy, claim_data, sources
):

    claim_data["confidence"] = "low"
    claim_data["script_action"] = "review"

    result = evaluate(
        policy, claim_data, sources
    )

    assert "low_confidence" in result.policy_flags

    assert result.effective_script_action == "review"


def test_partial_support(
    policy, claim_data, sources
):

    claim_data["status"] = "partially_supported"

    claim_data["script_action"] = "qualify"

    claim_data["corrected_text"] = (
        "Qualified scientific statement"
    )

    result = evaluate(
        policy, claim_data, sources
    )

    assert "partial_support" in result.policy_flags

    assert (
        "qualified_wording_required"
        in result.policy_flags
    )

    assert result.effective_script_action == "review"


def test_disputed_claim(
    policy, claim_data, sources
):

    claim_data["status"] = "disputed"
    claim_data["script_action"] = "qualify"

    claim_data["corrected_text"] = (
        "Disputed scientific statement"
    )

    claim_data["contradicting_source_ids"] = [
        "B001-S000"
    ]

    result = evaluate(
        policy, claim_data, sources
    )

    assert "disputed_claim" in result.policy_flags

    assert result.effective_script_action == "review"


def test_contradicting_evidence(
    policy, claim_data, sources
):

    claim_data["contradicting_source_ids"] = [
        "B001-S000"
    ]

    result = evaluate(
        policy, claim_data, sources
    )

    assert (
        "contradicting_evidence"
        in result.policy_flags
    )

    assert (
        "mixed_source_stance"
        in result.policy_flags
    )


@pytest.mark.parametrize(
    "status,expected_flag",
    [
        ("unsupported", "unsupported_claim"),
        ("contradicted", "contradicted_claim"),
    ],
)
def test_unsafe_status_excluded(
    policy,
    claim_data,
    sources,
    status,
    expected_flag,
):

    claim_data["status"] = status
    claim_data["script_action"] = "review"

    claim_data["contradicting_source_ids"] = [
        "B001-S000"
    ]

    result = evaluate(
        policy, claim_data, sources
    )

    assert result.effective_script_action == "exclude"

    assert expected_flag in result.policy_flags

    assert "policy_excluded" in result.policy_flags


def test_original_exclude_preserved(
    policy, claim_data, sources
):

    claim_data["script_action"] = "exclude"

    claim_data["effective_script_action"] = "exclude"

    result = evaluate(
        policy, claim_data, sources
    )

    assert result.effective_script_action == "exclude"

    assert "assessment_excluded" in result.policy_flags


def test_effective_exclude_preserved(
    policy, claim_data, sources
):

    claim_data["effective_script_action"] = "exclude"

    result = evaluate(
        policy, claim_data, sources
    )

    assert result.effective_script_action == "exclude"


def test_unverified_claim(
    policy, claim_data, sources
):

    claim_data["status"] = "unverified"
    claim_data["script_action"] = "review"
    claim_data["supporting_source_ids"] = []

    result = evaluate(
        policy, claim_data, sources
    )

    assert "unverified_claim" in result.policy_flags

    assert (
        "no_supporting_sources"
        in result.policy_flags
    )

    assert result.effective_script_action == "review"


def test_unknown_source_rejected(
    policy, claim_data
):

    with pytest.raises(
        ValueError,
        match="Unknown policy source",
    ):

        evaluate(
            policy, claim_data, {}
        )


def test_cross_batch_source_rejected(
    policy, claim_data, source_data
):

    source_data["source_id"] = "B002-S000"
    source_data["batch_id"] = 2

    source = VerificationSource.model_validate(
        source_data
    )

    with pytest.raises(
        ValueError,
        match="Cross-batch",
    ):

        evaluate(
            policy,
            claim_data,
            {"B001-S000": source},
        )


def test_source_review_required(
    policy, claim_data, source_data
):

    source_data["review_priority"] = "review"

    source = VerificationSource.model_validate(
        source_data
    )

    result = evaluate(
        policy,
        claim_data,
        {source.source_id: source},
    )

    assert (
        "source_review_required"
        in result.policy_flags
    )


@pytest.mark.parametrize(
    "source_flag",
    [
        "potential_conflict_of_interest",
        "peer_review_not_confirmed",
        "original_source_required",
    ],
)
def test_source_quality_flags(
    policy,
    claim_data,
    source_data,
    source_flag,
):

    source_data["flags"].append(source_flag)

    source = VerificationSource.model_validate(
        source_data
    )

    result = evaluate(
        policy,
        claim_data,
        {source.source_id: source},
    )

    assert source_flag in result.policy_flags


def test_unknown_source_type(
    policy, claim_data, source_data
):

    source_data["category"] = "unknown"

    source = VerificationSource.model_validate(
        source_data
    )

    result = evaluate(
        policy,
        claim_data,
        {source.source_id: source},
    )

    assert "unknown_source_type" in result.policy_flags


def test_original_claim_unchanged(
    policy, claim_data, sources
):

    claim = VerificationClaim.model_validate(
        claim_data
    )

    original = deepcopy(claim.model_dump())

    result = policy.evaluate_claim(
        claim,
        sources,
    )

    assert claim.model_dump() == original

    assert result.original_text == claim.original_text
    assert result.corrected_text == claim.corrected_text
    assert result.status == claim.status
    assert result.confidence == claim.confidence
    assert result.explanation == claim.explanation
    assert result.limitations == claim.limitations
    assert result.script_action == claim.script_action

    assert (
        result.supporting_source_ids
        == claim.supporting_source_ids
    )


def test_policy_flags_unique(
    policy, claim_data, sources
):

    result = evaluate(
        policy, claim_data, sources
    )

    assert len(result.policy_flags) == len(
        set(result.policy_flags)
    )

    assert len(result.policy_flags) == len(
        result.policy_reasons
    )


def test_policy_idempotent(
    policy, claim_data, sources
):

    first = evaluate(
        policy, claim_data, sources
    )

    second = policy.evaluate_claim(
        first,
        sources,
    )

    assert first == second


def test_publication_protection(
    policy, claim_data, sources
):

    result = evaluate(
        policy, claim_data, sources
    )

    assert result.manual_review_required is True
    assert result.independent_verification is False
    assert result.publication_approved is False

    assert result.effective_script_action in {
        "review",
        "exclude",
    }
