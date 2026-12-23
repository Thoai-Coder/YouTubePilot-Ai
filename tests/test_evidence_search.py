
import pytest

from engines.evidence import EvidenceEngine

from engines.evidence_models import (
    EvidenceClaim,
    EvidenceBatch,
)

from providers.llm_providers.grounding import (
    GroundedResponse,
    GroundingSource,
    GroundingSupport,
)


def make_batch():

    claims = [
        EvidenceClaim(
            id=i,
            text=f"Test claim {i}",
            candidate_ids=[i],
            source_ids=[0],
            category="scientific",
            priority="high",
            search_query="ocean research",
            status="unverified",
        )
        for i in [6, 7]
    ]

    return EvidenceBatch(
        batch_id=1,
        claims=claims,
    )


def make_response():

    return GroundedResponse(
        text=(
            "## CLAIM_ID: 6\n"
            "Evidence for claim 6.\n\n"
            "## CLAIM_ID: 7\n"
            "Evidence for claim 7."
        ),
        provider="gemini",
        model="test-model",
        finish_reason="STOP",
        sources=[
            GroundingSource(
                id=0,
                title="Test source",
                url="https://example.com",
            )
        ],
        supports=[
            GroundingSupport(
                text="Evidence for claim 6.",
                source_ids=[0],
            ),
            GroundingSupport(
                text="Evidence for claim 7.",
                source_ids=[0],
            ),
        ],
    )


def test_valid_evidence():

    EvidenceEngine().validate_evidence(
        make_batch(),
        make_response(),
    )


def test_incomplete_response():

    response = make_response()

    response.finish_reason = "MAX_TOKENS"

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_empty_evidence():

    response = make_response()

    response.text = ""

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_missing_sources():

    response = make_response()

    response.sources = []

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_missing_supports():

    response = make_response()

    response.supports = []

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_invalid_source_reference():

    response = make_response()

    for support in response.supports:

        support.source_ids = [999]

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_missing_claim_id():

    response = make_response()

    response.text = (
        "## CLAIM_ID: 6\nEvidence"
    )

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_unknown_claim_id():

    response = make_response()

    response.text += (
        "\n## CLAIM_ID: 999\nEvidence"
    )

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_duplicate_claim_id():

    response = make_response()

    response.text += (
        "\n## CLAIM_ID: 6\nEvidence"
    )

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_duplicate_source_id():

    response = make_response()

    response.sources.append(
        response.sources[0]
    )

    with pytest.raises(ValueError):

        EvidenceEngine().validate_evidence(
            make_batch(),
            response,
        )


def test_build_evidence_report():

    engine = EvidenceEngine()

    report = engine.build_evidence_report(
        research_id="a" * 32,
        topic="Ocean",
        batch=make_batch(),
        result=make_response(),
    )

    assert report["batch_id"] == 1

    assert report["claim_ids"] == [6, 7]

    assert report["statistics"][
        "source_count"
    ] == 1

    assert report["verification_status"] == (
        "pending"
    )


def test_save_evidence_report(
    tmp_path,
    monkeypatch,
):

    import engines.evidence as module

    class TestSettings:

        storage_dir = tmp_path

    monkeypatch.setattr(
        module,
        "settings",
        TestSettings(),
    )

    engine = EvidenceEngine()

    report = engine.build_evidence_report(
        research_id="a" * 32,
        topic="Ocean",
        batch=make_batch(),
        result=make_response(),
    )

    path = engine.save_evidence_report(
        report
    )

    assert path.is_file()

    assert path.name == "batch_001.json"

    with pytest.raises(FileExistsError):

        engine.save_evidence_report(report)
