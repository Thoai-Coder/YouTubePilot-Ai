import json

from copy import deepcopy

import pytest

import engines.assessment as assessment_module

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_assessment_validator import (
    AssessmentCheckpointValidator,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from tests.test_assessment import (
    make_payload,
    make_result,
    make_response,
)


RID = "a" * 32


@pytest.fixture(autouse=True)
def block_api(monkeypatch):

    def forbidden(*args, **kwargs):
        pytest.fail("API calls are forbidden")

    monkeypatch.setattr(
        assessment_module,
        "get_llm_provider",
        forbidden,
    )


@pytest.fixture
def validator(tmp_path):

    return AssessmentCheckpointValidator(
        inspector=CheckpointInspector(
            storage_dir=tmp_path,
        ),
        batch_size=5,
    )


@pytest.fixture
def payload():

    data = make_payload()

    for claim in data["claims"]:

        claim["status"] = "unverified"
        claim["evidence_status"] = "grounded"

    for source in data["sources"]:

        source.update({
            "title": source["domain"],
            "domain_origin": "grounding_title",
            "category": "unknown",
            "review_priority": "review",
            "flags": [],
            "destination_verified": False,
            "peer_review_verified": False,
        })

    return data


@pytest.fixture
def report(validator, payload):

    return validator.assessment_engine.build_report(
        payload,
        make_result(),
        make_response(),
    )


def write_checkpoint(
    validator,
    stage,
    data,
):

    path = validator.inspector.get_checkpoint_path(
        RID,
        stage,
        1,
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    return path


def mock_input_dependency(
    validator,
    monkeypatch,
    payload,
    status=CheckpointStatus.VALID,
):

    path = write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    checkpoint = validator.inspector.inspect_checkpoint(
        RID,
        PipelineStage.ASSESSMENT_INPUT,
        1,
    )

    checkpoint = validator.update_status(
        checkpoint,
        status,
        "Mock assessment input dependency",
    )

    monkeypatch.setattr(
        validator,
        "validate_assessment_input",
        lambda research_id, batch_id: checkpoint,
    )

    return path


def test_valid_payload(validator, report):

    result = validator.validate_assessment_payload(
        report
    )

    assert len(result.assessments) == 2


def test_valid_dependency(
    validator,
    payload,
    report,
):

    result = validator.validate_assessment_payload(
        report
    )

    validator.validate_assessment_dependency(
        report,
        payload,
        result,
    )


def test_no_mutation(
    validator,
    payload,
    report,
):

    before_report = deepcopy(report)
    before_payload = deepcopy(payload)

    result = validator.validate_assessment_payload(
        report
    )

    validator.validate_assessment_dependency(
        report,
        payload,
        result,
    )

    assert report == before_report
    assert payload == before_payload


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("research_id", "invalid"),
        ("batch_id", True),
        ("batch_id", 0),
        ("topic", ""),
        ("created_at", ""),
        ("provider", ""),
        ("model", ""),
        ("prompt_version", ""),
        ("input_sha256", "invalid"),
        ("source_id_scope", "global"),
        ("evidence_origin", "verified_documents"),
        ("assessment_status", "pending"),
        ("verification_status", "completed"),
        ("independent_verification", True),
        ("independent_verification", 0),
        ("publication_approved", True),
        ("publication_approved", 0),
        ("finish_reason", "MAX_TOKENS"),
        ("claim_ids", []),
        ("claim_ids", [6, 6]),
        ("claim_ids", [True, 7]),
        ("assessments", []),
        ("sources", []),
    ],
)
def test_invalid_report_fields(
    validator,
    report,
    field,
    value,
):

    report[field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field",
    [
        "input_sha256",
        "statistics",
        "generation_config",
        "publication_approved",
        "assessments",
    ],
)
def test_missing_report_fields(
    validator,
    report,
    field,
):

    del report[field]

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


def test_unexpected_report_field(
    validator,
    report,
):

    report["unexpected"] = True

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_id", 999),
        ("claim_id", True),
        ("claim_id", 0),
        ("original_text", ""),
        ("category", "invalid"),
        ("priority", "invalid"),
        ("status", "invalid"),
        ("confidence", "invalid"),
        ("confidence", "low"),
        ("explanation", ""),
        ("supporting_source_ids", []),
        ("supporting_source_ids", [999]),
        ("supporting_source_ids", [0, 0]),
        ("supporting_source_ids", [True]),
        ("limitations", []),
        ("limitations", ["   "]),
        ("script_action", "invalid"),
        ("script_action", "qualify"),
    ],
)
def test_invalid_assessment_fields(
    validator,
    report,
    field,
    value,
):

    report["assessments"][0][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


def test_missing_assessment(
    validator,
    report,
):

    report["assessments"].pop()

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


def test_duplicate_assessment(
    validator,
    report,
):

    report["assessments"].append(
        deepcopy(report["assessments"][0])
    )

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


def test_unexpected_assessment_field(
    validator,
    report,
):

    report["assessments"][0]["unexpected"] = True

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


def test_missing_assessment_field(
    validator,
    report,
):

    del report["assessments"][0]["corrected_text"]

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("content_verified", True),
        ("destination_verified", True),
        ("peer_review_verified", True),
        ("content_verified", 0),
        ("id", -1),
        ("id", True),
        ("domain_origin", "invalid"),
        ("review_priority", "invalid"),
    ],
)
def test_invalid_source(
    validator,
    report,
    field,
    value,
):

    report["sources"][0][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


def test_duplicate_source(
    validator,
    report,
):

    report["sources"].append(
        deepcopy(report["sources"][0])
    )

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("temperature", -0.1),
        ("temperature", 2.1),
        ("temperature", True),
        ("temperature", "0.1"),
        ("temperature", float("nan")),
        ("temperature", float("inf")),
        ("max_tokens", 0),
        ("max_tokens", -1),
        ("max_tokens", True),
        ("max_tokens", "32768"),
        ("thinking_level", "invalid"),
    ],
)
def test_invalid_generation_config(
    validator,
    report,
    field,
    value,
):

    report["generation_config"][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("input_tokens", -1),
        ("output_tokens", -1),
        ("thinking_tokens", -1),
        ("total_tokens", -1),
        ("input_tokens", True),
        ("output_tokens", 1.5),
        ("total_tokens", "160"),
    ],
)
def test_invalid_usage(
    validator,
    report,
    field,
    value,
):

    report["usage"][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_count", 1),
        ("claim_count", True),
        ("statuses", {"supported": 99}),
        ("confidence", {"high": 2}),
        ("script_actions", {"exclude": 2}),
    ],
)
def test_invalid_statistics(
    validator,
    report,
    field,
    value,
):

    report["statistics"][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_payload(
            report
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("research_id", "b" * 32),
        ("batch_id", 2),
        ("topic", "Changed topic"),
        ("prompt_version", "999.0"),
        ("input_sha256", "f" * 64),
        ("claim_ids", [7, 6]),
    ],
)
def test_stale_dependency(
    validator,
    report,
    payload,
    field,
    value,
):

    report[field] = value

    result = validator.validate_assessment_payload(
        report
    )

    with pytest.raises(StaleCheckpointError):

        validator.validate_assessment_dependency(
            report,
            payload,
            result,
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("original_text", "Changed claim"),
        ("category", "historical"),
        ("priority", "low"),
    ],
)
def test_stale_claim_metadata(
    validator,
    report,
    payload,
    field,
    value,
):

    report["assessments"][0][field] = value

    result = validator.validate_assessment_payload(
        report
    )

    with pytest.raises(StaleCheckpointError):

        validator.validate_assessment_dependency(
            report,
            payload,
            result,
        )


def test_stale_source_metadata(
    validator,
    report,
    payload,
):

    report["sources"][0]["title"] = "Changed title"

    result = validator.validate_assessment_payload(
        report
    )

    with pytest.raises(StaleCheckpointError):

        validator.validate_assessment_dependency(
            report,
            payload,
            result,
        )


def test_cross_claim_source(
    validator,
    report,
    payload,
):

    report["assessments"][0][
        "supporting_source_ids"
    ] = [1]

    result = validator.validate_assessment_payload(
        report
    )

    with pytest.raises(ValueError):

        validator.validate_assessment_dependency(
            report,
            payload,
            result,
        )


def test_missing_checkpoint(validator):

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.MISSING


def test_missing_dependency(
    validator,
    report,
):

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_dependency_blocking(
    validator,
    monkeypatch,
    report,
    payload,
    status,
):

    mock_input_dependency(
        validator,
        monkeypatch,
        payload,
        status,
    )

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


def test_invalid_checkpoint(
    validator,
    report,
):

    report["publication_approved"] = True

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.INVALID


def test_stale_checkpoint(
    validator,
    monkeypatch,
    report,
    payload,
):

    mock_input_dependency(
        validator,
        monkeypatch,
        payload,
    )

    report["input_sha256"] = "f" * 64

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.STALE


def test_valid_checkpoint(
    validator,
    monkeypatch,
    report,
    payload,
):

    mock_input_dependency(
        validator,
        monkeypatch,
        payload,
    )

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.VALID


def test_cross_claim_checkpoint_invalid(
    validator,
    monkeypatch,
    report,
    payload,
):

    mock_input_dependency(
        validator,
        monkeypatch,
        payload,
    )

    report["assessments"][0][
        "supporting_source_ids"
    ] = [1]

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.INVALID


def test_checkpoint_immutability(
    validator,
    monkeypatch,
    report,
    payload,
):

    input_path = mock_input_dependency(
        validator,
        monkeypatch,
        payload,
    )

    report_path = write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    snapshots = {
        path: (
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in [input_path, report_path]
    }

    first = validator.validate_assessment(
        RID,
        1,
    )

    second = validator.validate_assessment(
        RID,
        1,
    )

    assert first.status == CheckpointStatus.VALID
    assert first == second

    for path, (content, mtime) in snapshots.items():

        assert path.read_bytes() == content
        assert path.stat().st_mtime_ns == mtime


def test_changed_snapshot(
    validator,
    monkeypatch,
    report,
    payload,
):

    mock_input_dependency(
        validator,
        monkeypatch,
        payload,
    )

    path = write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT,
        report,
    )

    original = validator.validate_assessment_dependency

    def change_snapshot(*args):

        original(*args)

        path.write_bytes(
            path.read_bytes() + b"\n"
        )

    monkeypatch.setattr(
        validator,
        "validate_assessment_dependency",
        change_snapshot,
    )

    result = validator.validate_assessment(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.STALE
