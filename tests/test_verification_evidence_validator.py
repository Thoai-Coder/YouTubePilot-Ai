
import json

import pytest

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_evidence_validator import (
    EvidenceCheckpointValidator,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)


RID = "a" * 32


@pytest.fixture
def validator(tmp_path):

    return EvidenceCheckpointValidator(
        inspector=CheckpointInspector(
            storage_dir=tmp_path
        ),
        batch_size=5,
    )


@pytest.fixture
def claim():

    return {
        "id": 1,
        "text": "Ocean covers Earth.",
        "candidate_ids": [1],
        "source_ids": [0],
        "category": "fact",
        "priority": "high",
        "search_query": "Ocean coverage",
        "status": "unverified",
    }


@pytest.fixture
def normalized(claim):

    return {
        "research_id": RID,
        "topic": "Ocean",
        "claims": [claim],
    }


@pytest.fixture
def evidence(claim):

    return {
        "schema_version": "1.0",
        "research_id": RID,
        "batch_id": 1,
        "topic": "Ocean",
        "created_at": "2026-12-22T00:00:00+00:00",
        "provider": "test",
        "model": "test-model",
        "claim_ids": [1],
        "claims": [claim],
        "evidence_text": (
            "## CLAIM_ID: 1\n\n"
            "Ocean covers Earth."
        ),
        "search_queries": ["Ocean coverage"],
        "sources": [
            {
                "id": 0,
                "title": "Example source",
                "url": "https://example.com/ocean",
            }
        ],
        "supports": [
            {
                "text": "Ocean covers Earth.",
                "source_ids": [0],
                "start_index": None,
                "end_index": None,
            }
        ],
        "usage": {
            "input_tokens": 100,
            "output_tokens": 50,
            "thinking_tokens": 0,
            "total_tokens": 150,
        },
        "statistics": {
            "claim_count": 1,
            "source_count": 1,
            "support_count": 1,
            "query_count": 1,
        },
        "finish_reason": "FinishReason.STOP",
        "verification_status": "pending",
    }


def write_checkpoint(
    validator,
    stage,
    payload,
    batch_id=None,
):

    path = validator.inspector.get_checkpoint_path(
        RID,
        stage,
        batch_id,
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    return path


def mock_valid_normalization(
    validator,
    monkeypatch,
    normalized,
):

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    checkpoint = (
        validator.inspector.inspect_checkpoint(
            RID,
            PipelineStage.NORMALIZATION,
        )
    )

    checkpoint = validator.update_status(
        checkpoint,
        CheckpointStatus.VALID,
        "Mock dependency",
    )

    monkeypatch.setattr(
        validator,
        "validate_normalization",
        lambda research_id: checkpoint,
    )


def test_valid_payload(
    validator,
    evidence,
):

    claims = validator.validate_evidence_payload(
        evidence
    )

    assert len(claims) == 1
    assert claims[0].id == 1


@pytest.mark.parametrize(
    "batch_size",
    [0, -1, 11, True, "5"],
)
def test_invalid_batch_size(batch_size):

    with pytest.raises(ValueError):

        EvidenceCheckpointValidator(
            batch_size=batch_size
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("batch_id", True),
        ("topic", ""),
        ("provider", ""),
        ("model", ""),
        ("claim_ids", []),
        ("claim_ids", [1, 1]),
        ("claim_ids", [True]),
        ("claim_ids", [2]),
        ("claims", []),
        ("evidence_text", ""),
        ("sources", []),
        ("supports", []),
        ("search_queries", "invalid"),
        ("statistics", {}),
        ("usage", {}),
        ("finish_reason", "MAX_TOKENS"),
        ("verification_status", "approved"),
    ],
)
def test_invalid_payload(
    validator,
    evidence,
    field,
    value,
):

    evidence[field] = value

    with pytest.raises(ValueError):

        validator.validate_evidence_payload(
            evidence
        )


@pytest.mark.parametrize(
    "text",
    [
        "No claim headings",
        "## CLAIM_ID: 2\nEvidence",
        (
            "## CLAIM_ID: 1\nEvidence\n"
            "## CLAIM_ID: 1\nDuplicate"
        ),
        (
            "## CLAIM_ID: 1\nEvidence\n"
            "## CLAIM_ID: 2\nUnknown"
        ),
    ],
)
def test_invalid_heading_coverage(
    validator,
    evidence,
    text,
):

    evidence["evidence_text"] = text

    with pytest.raises(ValueError):

        validator.validate_evidence_payload(
            evidence
        )


def test_unknown_source_reference(
    validator,
    evidence,
):

    evidence["supports"][0]["source_ids"] = [999]

    with pytest.raises(ValueError):

        validator.validate_evidence_payload(
            evidence
        )


def test_duplicate_source_ids(
    validator,
    evidence,
):

    evidence["sources"].append(
        evidence["sources"][0].copy()
    )

    evidence["statistics"]["source_count"] = 2

    with pytest.raises(ValueError):

        validator.validate_evidence_payload(
            evidence
        )


def test_valid_batch_dependency(
    validator,
    evidence,
    normalized,
):

    batch = validator.build_expected_batches(
        normalized
    )[0]

    validator.validate_batch_dependency(
        evidence,
        normalized,
        batch,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("research_id", "b" * 32),
        ("topic", "Different topic"),
        ("batch_id", 2),
        ("claim_ids", [2]),
    ],
)
def test_stale_dependency(
    validator,
    evidence,
    normalized,
    field,
    value,
):

    batch = validator.build_expected_batches(
        normalized
    )[0]

    evidence[field] = value

    with pytest.raises(StaleCheckpointError):

        validator.validate_batch_dependency(
            evidence,
            normalized,
            batch,
        )


def test_stale_claim_content(
    validator,
    evidence,
    normalized,
):

    batch = validator.build_expected_batches(
        normalized
    )[0]

    evidence["claims"][0]["text"] = "Changed claim"

    with pytest.raises(
        StaleCheckpointError,
        match="claim content mismatch",
    ):

        validator.validate_batch_dependency(
            evidence,
            normalized,
            batch,
        )


def test_missing_checkpoint(validator):

    result = validator.validate_evidence(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.MISSING


def test_missing_dependency(
    validator,
    evidence,
):

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
        batch_id=1,
    )

    result = validator.validate_evidence(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


def test_invalid_checkpoint(
    validator,
    evidence,
):

    evidence["finish_reason"] = "MAX_TOKENS"

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
        batch_id=1,
    )

    result = validator.validate_evidence(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.INVALID


def test_valid_checkpoint(
    validator,
    monkeypatch,
    evidence,
    normalized,
):

    mock_valid_normalization(
        validator,
        monkeypatch,
        normalized,
    )

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
        batch_id=1,
    )

    result = validator.validate_evidence(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.VALID


def test_stale_checkpoint(
    validator,
    monkeypatch,
    evidence,
    normalized,
):

    mock_valid_normalization(
        validator,
        monkeypatch,
        normalized,
    )

    evidence["claims"][0]["text"] = "Changed claim"

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
        batch_id=1,
    )

    result = validator.validate_evidence(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.STALE


def test_unexpected_batch(
    validator,
    monkeypatch,
    evidence,
    normalized,
):

    mock_valid_normalization(
        validator,
        monkeypatch,
        normalized,
    )

    evidence["batch_id"] = 2

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
        batch_id=2,
    )

    result = validator.validate_evidence(
        RID,
        2,
    )

    assert result.status == CheckpointStatus.STALE


def test_checkpoint_immutability(
    validator,
    monkeypatch,
    evidence,
    normalized,
):

    mock_valid_normalization(
        validator,
        monkeypatch,
        normalized,
    )

    path = write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
        batch_id=1,
    )

    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns

    first = validator.validate_evidence(RID, 1)
    second = validator.validate_evidence(RID, 1)

    assert first.status == CheckpointStatus.VALID
    assert first == second

    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime

