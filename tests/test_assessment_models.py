import pytest

from pydantic import ValidationError

from engines.assessment_models import (
    ClaimAssessment,
    BatchAssessmentResult,
)


def make_assessment(**overrides):

    data = {
        "claim_id": 1,
        "status": "supported",
        "confidence": "high",
        "explanation": "Evidence supports the claim.",
        "supporting_source_ids": [0, 1],
        "script_action": "include",
    }

    data.update(overrides)

    return ClaimAssessment.model_validate(data)


def test_valid_assessment():

    result = make_assessment()

    assert result.claim_id == 1
    assert result.status == "supported"


def test_invalid_status():

    with pytest.raises(ValidationError):
        make_assessment(status="verified")


def test_invalid_confidence():

    with pytest.raises(ValidationError):
        make_assessment(confidence="certain")


def test_invalid_claim_id():

    with pytest.raises(ValidationError):
        make_assessment(claim_id=0)


def test_negative_source_id():

    with pytest.raises(ValidationError):
        make_assessment(
            supporting_source_ids=[-1]
        )


def test_duplicate_source_ids():

    with pytest.raises(ValidationError):
        make_assessment(
            supporting_source_ids=[0, 0]
        )


def test_missing_supporting_sources():

    with pytest.raises(ValidationError):
        make_assessment(
            supporting_source_ids=[]
        )


def test_missing_contradicting_sources():

    with pytest.raises(ValidationError):
        make_assessment(
            status="contradicted",
            script_action="exclude",
        )


def test_valid_disputed_assessment():

    result = make_assessment(
        status="disputed",
        contradicting_source_ids=[2],
        script_action="qualify",
        corrected_text="The claim remains disputed.",
    )

    assert result.status == "disputed"


def test_disputed_without_counterevidence():

    with pytest.raises(ValidationError):
        make_assessment(
            status="disputed",
            script_action="review",
        )


def test_unsafe_include():

    with pytest.raises(ValidationError):
        make_assessment(
            status="unsupported",
            supporting_source_ids=[],
        )


def test_low_confidence_include():

    with pytest.raises(ValidationError):
        make_assessment(
            confidence="low"
        )


def test_missing_corrected_text():

    with pytest.raises(ValidationError):
        make_assessment(
            status="partially_supported",
            script_action="qualify",
        )


def test_valid_qualified_claim():

    result = make_assessment(
        status="partially_supported",
        script_action="qualify",
        corrected_text="Qualified claim.",
    )

    assert result.script_action == "qualify"


def test_valid_coverage():

    result = BatchAssessmentResult(
        assessments=[
            make_assessment(claim_id=1),
            make_assessment(claim_id=2),
        ]
    )

    result.validate_coverage({1, 2})


def test_missing_claim():

    result = BatchAssessmentResult(
        assessments=[make_assessment()]
    )

    with pytest.raises(ValueError):
        result.validate_coverage({1, 2})


def test_unknown_claim():

    result = BatchAssessmentResult(
        assessments=[make_assessment()]
    )

    with pytest.raises(ValueError):
        result.validate_coverage({2})


def test_duplicate_claim():

    result = BatchAssessmentResult(
        assessments=[
            make_assessment(),
            make_assessment(),
        ]
    )

    with pytest.raises(ValueError):
        result.validate_coverage({1})


def test_valid_source_references():

    result = BatchAssessmentResult(
        assessments=[make_assessment()]
    )

    result.validate_source_references(
        {1: {0, 1, 2}}
    )


def test_invalid_source_reference():

    result = BatchAssessmentResult(
        assessments=[make_assessment()]
    )

    with pytest.raises(ValueError):
        result.validate_source_references(
            {1: {0}}
        )


def test_cross_claim_source_reference():

    result = BatchAssessmentResult(
        assessments=[
            make_assessment(claim_id=1),
            make_assessment(
                claim_id=2,
                supporting_source_ids=[0],
            ),
        ]
    )

    with pytest.raises(ValueError):
        result.validate_source_references(
            {
                1: {0, 1},
                2: {2, 3},
            }
        )


def test_empty_assessments():

    with pytest.raises(ValidationError):
        BatchAssessmentResult(
            assessments=[]
        )

