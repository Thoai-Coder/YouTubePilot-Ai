
import pytest

from pydantic import ValidationError

from engines.verification_models import (
    NormalizedClaim,
    ClaimNormalizationResult,
)


def make_claim():

    return {
        "text": "Độ sâu đại dương.",
        "candidate_ids": [1, 2],
        "category": "scientific",
        "priority": "high",
        "search_query": "ocean depth NOAA",
    }


def make_result():

    return ClaimNormalizationResult(
        claims=[
            NormalizedClaim(**make_claim())
        ],
        discarded_candidate_ids=[3],
    )


def test_valid_claim():

    claim = NormalizedClaim(**make_claim())

    assert claim.priority == "high"
    assert claim.candidate_ids == [1, 2]


def test_invalid_priority():

    data = make_claim()
    data["priority"] = "unknown"

    with pytest.raises(ValidationError):
        NormalizedClaim(**data)


def test_empty_text():

    data = make_claim()
    data["text"] = " "

    with pytest.raises(ValidationError):
        NormalizedClaim(**data)


def test_duplicate_candidate_ids():

    data = make_claim()
    data["candidate_ids"] = [1, 1]

    with pytest.raises(ValidationError):
        NormalizedClaim(**data)


def test_valid_coverage():

    result = make_result()

    result.validate_coverage({1, 2, 3})


def test_missing_candidate():

    result = make_result()

    with pytest.raises(ValueError):
        result.validate_coverage({1, 2, 3, 4})


def test_unknown_candidate():

    result = make_result()

    with pytest.raises(ValueError):
        result.validate_coverage({1, 2})


def test_used_and_discarded():

    result = make_result()

    result.discarded_candidate_ids = [2, 3]

    with pytest.raises(ValueError):
        result.validate_coverage({1, 2, 3})


def test_empty_claims():

    with pytest.raises(ValidationError):
        ClaimNormalizationResult(
            claims=[]
        )
