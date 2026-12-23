
from copy import deepcopy

import pytest

from pydantic import ValidationError

from engines.verification_report_models import (
    VerificationSource,
    VerificationClaim,
    VerificationReport,
    VerificationUsage,
)


@pytest.fixture
def source_data():

    return {
        "source_id": "B001-S000",
        "batch_id": 1,
        "local_source_id": 0,
        "title": "noaa.gov",
        "url": "https://example.com/redirect",
        "domain": "noaa.gov",
        "domain_origin": "grounding_title",
        "category": "government",
        "review_priority": "high",
        "flags": [
            "destination_domain_unverified"
        ],
    }


@pytest.fixture
def claim_data():

    return {
        "claim_id": 1,
        "batch_id": 1,
        "original_text": (
            "Đại dương bao phủ hơn 70% "
            "bề mặt Trái Đất."
        ),
        "category": "statistic",
        "priority": "medium",
        "status": "supported",
        "confidence": "high",
        "explanation": "Evidence supports claim.",
        "corrected_text": None,
        "supporting_source_ids": [
            "B001-S000"
        ],
        "contradicting_source_ids": [],
        "limitations": [
            "Original source not verified."
        ],
        "script_action": "include",
        "effective_script_action": "review",
    }


@pytest.fixture
def report_data(source_data, claim_data):

    usage = {
        "input_tokens": 100,
        "output_tokens": 20,
        "thinking_tokens": 0,
        "total_tokens": 120,
    }

    return {
        "research_id": "a" * 32,
        "topic": "Test topic",
        "created_at": "2026-12-22T10:00:00+00:00",
        "policy_version": "1.0",
        "normalized_sha256": "b" * 64,
        "normalized_claim_ids": [1],
        "batches": [
            {
                "batch_id": 1,
                "claim_ids": [1],
                "source_count": 1,
                "support_count": 2,
                "provider": "gemini",
                "model": "test-model",
                "prompt_version": "1.0",
                "input_sha256": "c" * 64,
                "assessment_sha256": "d" * 64,
                "quality_sha256": "e" * 64,
                "assessment_path": (
                    "assessment/batch_001.json"
                ),
                "quality_path": (
                    "quality/batch_001.json"
                ),
                "usage": deepcopy(usage),
            }
        ],
        "sources": [source_data],
        "claims": [claim_data],
        "usage": deepcopy(usage),
    }


def test_valid_source(source_data):

    source = VerificationSource.model_validate(
        source_data
    )

    assert source.source_id == "B001-S000"
    assert source.content_verified is False


def test_invalid_source_namespace(source_data):

    source_data["source_id"] = "B002-S000"

    with pytest.raises(ValidationError):
        VerificationSource.model_validate(
            source_data
        )


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://",
        "invalid-url",
    ],
)
def test_invalid_source_url(source_data, url):

    source_data["url"] = url

    with pytest.raises(ValidationError):
        VerificationSource.model_validate(
            source_data
        )


@pytest.mark.parametrize(
    "field",
    [
        "content_verified",
        "destination_verified",
        "peer_review_verified",
    ],
)
def test_source_false_verification(
    source_data,
    field,
):

    source_data[field] = True

    with pytest.raises(ValidationError):
        VerificationSource.model_validate(
            source_data
        )


def test_valid_claim(claim_data):

    claim = VerificationClaim.model_validate(
        claim_data
    )

    assert claim.status == "supported"
    assert claim.script_action == "include"
    assert claim.effective_script_action == "review"


def test_duplicate_source_references(claim_data):

    claim_data["supporting_source_ids"] = [
        "B001-S000",
        "B001-S000",
    ]

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_cross_batch_reference(claim_data):

    claim_data["supporting_source_ids"] = [
        "B002-S000"
    ]

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_missing_supporting_sources(claim_data):

    claim_data["supporting_source_ids"] = []

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_unsafe_include(claim_data):

    claim_data["status"] = "partially_supported"

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_low_confidence_include(claim_data):

    claim_data["confidence"] = "low"

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_qualify_requires_corrected_text(claim_data):

    claim_data["effective_script_action"] = (
        "qualify"
    )

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_valid_qualify(claim_data):

    claim_data["effective_script_action"] = (
        "qualify"
    )

    claim_data["corrected_text"] = (
        "According to available evidence..."
    )

    claim = VerificationClaim.model_validate(
        claim_data
    )

    assert claim.effective_script_action == (
        "qualify"
    )


def test_unsafe_action_upgrade(claim_data):

    claim_data["script_action"] = "review"

    claim_data["effective_script_action"] = (
        "include"
    )

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_excluded_claim_cannot_be_restored(
    claim_data,
):

    claim_data["script_action"] = "exclude"

    claim_data["effective_script_action"] = (
        "review"
    )

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_source_can_have_both_stances(claim_data):

    claim_data["contradicting_source_ids"] = [
        "B001-S000"
    ]

    claim = VerificationClaim.model_validate(
        claim_data
    )

    assert claim.supporting_source_ids == (
        claim.contradicting_source_ids
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("manual_review_required", False),
        ("independent_verification", True),
        ("publication_approved", True),
    ],
)
def test_claim_publication_protection(
    claim_data,
    field,
    value,
):

    claim_data[field] = value

    with pytest.raises(ValidationError):
        VerificationClaim.model_validate(
            claim_data
        )


def test_valid_report(report_data):

    report = VerificationReport.model_validate(
        report_data
    )

    assert len(report.claims) == 1
    assert len(report.sources) == 1
    assert report.verification_status == "pending"
    assert report.publication_approved is False


def test_report_statistics(report_data):

    report = VerificationReport.model_validate(
        report_data
    )

    stats = report.statistics

    assert stats["claim_count"] == 1
    assert stats["source_count"] == 1
    assert stats["support_count"] == 2

    assert stats["statuses"] == {
        "supported": 1
    }

    assert stats["effective_script_actions"] == {
        "review": 1
    }

    assert stats["independently_verified_count"] == 0


def test_duplicate_batch(report_data):

    report_data["batches"].append(
        deepcopy(report_data["batches"][0])
    )

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_duplicate_global_source(report_data):

    report_data["sources"].append(
        deepcopy(report_data["sources"][0])
    )

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_duplicate_claim(report_data):

    report_data["claims"].append(
        deepcopy(report_data["claims"][0])
    )

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_missing_normalized_claim(report_data):

    report_data["normalized_claim_ids"] = [
        1,
        2,
    ]

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_duplicate_normalized_claim(report_data):

    report_data["normalized_claim_ids"] = [
        1,
        1,
    ]

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_unknown_source_reference(report_data):

    report_data["claims"][0][
        "supporting_source_ids"
    ] = ["B001-S999"]

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_unknown_source_batch(report_data):

    source = report_data["sources"][0]

    source["batch_id"] = 2
    source["source_id"] = "B002-S000"

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_batch_claim_coverage(report_data):

    report_data["batches"][0]["claim_ids"] = [
        1,
        2,
    ]

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_batch_source_count(report_data):

    report_data["batches"][0][
        "source_count"
    ] = 2

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_usage_aggregation_mismatch(report_data):

    report_data["usage"]["total_tokens"] = 999

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_negative_usage():

    with pytest.raises(ValidationError):

        VerificationUsage(
            input_tokens=-1,
            output_tokens=20,
            thinking_tokens=0,
            total_tokens=19,
        )


def test_invalid_checkpoint_hash(report_data):

    report_data["batches"][0][
        "assessment_sha256"
    ] = "invalid-hash"

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("manual_review_required", False),
        ("independent_verification", True),
        ("publication_approved", True),
        ("verification_status", "verified"),
    ],
)
def test_report_publication_protection(
    report_data,
    field,
    value,
):

    report_data[field] = value

    with pytest.raises(ValidationError):
        VerificationReport.model_validate(
            report_data
        )


def test_json_roundtrip(report_data):

    original = VerificationReport.model_validate(
        report_data
    )

    restored = VerificationReport.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
    assert restored.statistics == original.statistics
