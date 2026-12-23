
import json

import pytest

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_checkpoint_validator import (
    CheckpointValidator,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)


RID = "a" * 32


@pytest.fixture
def validator(tmp_path):

    return CheckpointValidator(
        inspector=CheckpointInspector(
            storage_dir=tmp_path
        )
    )


@pytest.fixture
def research():

    return {
        "schema_version": "1.0",
        "research_id": RID,
        "created_at": "2026-12-22T00:00:00+00:00",
        "topic": "Ocean",
        "language": "vi-VN",
        "target_duration": 600,
        "provider": "test",
        "model": "test-model",
        "research_text": "Ocean covers Earth.",
        "search_queries": ["Ocean coverage"],
        "sources": [
            {
                "id": 0,
                "title": "Source",
                "url": "https://example.com/ocean",
            }
        ],
        "supports": [
            {
                "text": "Ocean covers Earth.",
                "source_ids": [0],
                "start_index": 0,
                "end_index": 19,
            }
        ],
        "usage": {
            "input_tokens": 100,
            "output_tokens": 50,
            "thinking_tokens": 0,
            "total_tokens": 150,
        },
        "statistics": {
            "source_count": 1,
            "support_count": 1,
            "query_count": 1,
        },
        "verification_status": "pending",
    }


@pytest.fixture
def normalized():

    return {
        "schema_version": "1.0",
        "research_id": RID,
        "topic": "Ocean",
        "created_at": "2026-12-22T00:00:00+00:00",
        "research_path": f"storage/research/{RID}.json",
        "candidate_count": 1,
        "normalized_count": 1,
        "discarded_count": 0,
        "discarded_candidate_ids": [],
        "categories": {"fact": 1},
        "priorities": {"high": 1},
        "claims": [
            {
                "id": 1,
                "text": "Ocean covers Earth.",
                "candidate_ids": [1],
                "source_ids": [0],
                "category": "fact",
                "priority": "high",
                "search_query": "Ocean coverage",
                "status": "unverified",
            }
        ],
        "verification_status": "pending",
    }


def write_checkpoint(
    validator,
    stage,
    payload,
):

    path = validator.inspector.get_checkpoint_path(
        RID,
        stage,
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


def test_valid_research(
    validator,
    research,
):

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    result = validator.validate_research(RID)

    assert result.status == CheckpointStatus.VALID
    assert result.sha256 is not None


def test_missing_research(validator):

    result = validator.validate_research(RID)

    assert result.status == CheckpointStatus.MISSING


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("topic", ""),
        ("research_text", ""),
        ("target_duration", True),
        ("target_duration", -1),
        ("sources", []),
        ("supports", []),
        ("search_queries", "invalid"),
        ("usage", {}),
        ("statistics", {}),
        ("verification_status", "approved"),
    ],
)
def test_invalid_research_fields(
    validator,
    research,
    field,
    value,
):

    research[field] = value

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    result = validator.validate_research(RID)

    assert result.status == CheckpointStatus.INVALID


def test_duplicate_source_ids(
    validator,
    research,
):

    research["sources"].append(
        research["sources"][0].copy()
    )

    research["statistics"]["source_count"] = 2

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    assert (
        validator.validate_research(RID).status
        == CheckpointStatus.INVALID
    )


def test_unknown_source_reference(
    validator,
    research,
):

    research["supports"][0]["source_ids"] = [999]

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    assert (
        validator.validate_research(RID).status
        == CheckpointStatus.INVALID
    )


def test_invalid_source_url(
    validator,
    research,
):

    research["sources"][0]["url"] = "invalid"

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    assert (
        validator.validate_research(RID).status
        == CheckpointStatus.INVALID
    )


def test_no_usable_candidates(
    validator,
    research,
):

    research["supports"][0]["text"] = ""

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    assert (
        validator.validate_research(RID).status
        == CheckpointStatus.INVALID
    )


def test_valid_normalization(
    validator,
    research,
    normalized,
):

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.VALID


def test_missing_normalization(validator):

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.MISSING


def test_missing_research_dependency(
    validator,
    normalized,
):

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.PRESENT


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("normalized_count", 2),
        ("normalized_count", True),
        ("discarded_count", 1),
        ("categories", {}),
        ("priorities", {}),
        ("claims", []),
        ("verification_status", "approved"),
        ("discarded_candidate_ids", [2, 2]),
    ],
)
def test_invalid_normalization_fields(
    validator,
    research,
    normalized,
    field,
    value,
):

    normalized[field] = value

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.INVALID


@pytest.mark.parametrize(
    "field,value",
    [
        ("topic", "Different topic"),
        ("candidate_count", 2),
    ],
)
def test_stale_normalization(
    validator,
    research,
    normalized,
    field,
    value,
):

    normalized[field] = value

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.STALE


def test_candidate_coverage_mismatch(
    validator,
    research,
    normalized,
):

    normalized["claims"][0]["candidate_ids"] = [999]

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.STALE


def test_source_inheritance_mismatch(
    validator,
    research,
    normalized,
):

    normalized["claims"][0]["source_ids"] = [999]

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.STALE


def test_duplicate_claim_ids(
    validator,
    research,
    normalized,
):

    normalized["claims"].append(
        normalized["claims"][0].copy()
    )

    normalized["normalized_count"] = 2

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.INVALID


def test_invalid_claim_status(
    validator,
    research,
    normalized,
):

    normalized["claims"][0]["status"] = "supported"

    write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    write_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        normalized,
    )

    result = validator.validate_normalization(RID)

    assert result.status == CheckpointStatus.INVALID


def test_snapshot_change(
    validator,
    research,
):

    path = write_checkpoint(
        validator,
        PipelineStage.RESEARCH,
        research,
    )

    checkpoint = (
        validator.inspector.inspect_checkpoint(
            RID,
            PipelineStage.RESEARCH,
        )
    )

    research["topic"] = "Changed"

    path.write_text(
        json.dumps(research),
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="changed during validation",
    ):

        validator.read_snapshot(checkpoint)


def test_validation_immutability(
    validator,
    research,
    normalized,
):

    paths = [
        write_checkpoint(
            validator,
            PipelineStage.RESEARCH,
            research,
        ),
        write_checkpoint(
            validator,
            PipelineStage.NORMALIZATION,
            normalized,
        ),
    ]

    before = [
        (
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in paths
    ]

    first = validator.validate_normalization(RID)
    second = validator.validate_normalization(RID)

    assert first == second

    after = [
        (
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in paths
    ]

    assert before == after
