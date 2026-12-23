
import pytest

from pydantic import ValidationError

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    ExecutionAction,
    PipelineOptions,
    StageCheckpoint,
    PlannedStage,
    PipelinePlan,
)


RESEARCH_ID = "a" * 32
SHA256 = "b" * 64


def checkpoint(
    stage=PipelineStage.NORMALIZATION,
    status=CheckpointStatus.VALID,
    batch_id=None,
):

    return StageCheckpoint(
        stage=stage,
        batch_id=batch_id,
        path="storage/checkpoint.json",
        status=status,
        sha256=(
            SHA256
            if status == CheckpointStatus.VALID
            else None
        ),
    )


def planned(
    stage=PipelineStage.NORMALIZATION,
    status=CheckpointStatus.VALID,
    action=ExecutionAction.REUSE,
    batch_id=None,
):

    return PlannedStage(
        checkpoint=checkpoint(
            stage=stage,
            status=status,
            batch_id=batch_id,
        ),
        action=action,
        reason="Test stage",
    )


def test_default_options():

    options = PipelineOptions(
        research_id=RESEARCH_ID,
    )

    assert options.dry_run is False
    assert options.allow_api is False


@pytest.mark.parametrize(
    "research_id",
    [
        "",
        "../invalid",
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        None,
        123,
    ],
)
def test_invalid_research_id(research_id):

    with pytest.raises(ValidationError):

        PipelineOptions(
            research_id=research_id,
        )


@pytest.mark.parametrize(
    "value",
    [1, "true", "false", None],
)
def test_strict_api_permission(value):

    with pytest.raises(ValidationError):

        PipelineOptions(
            research_id=RESEARCH_ID,
            allow_api=value,
        )


def test_research_stage_key():

    item = checkpoint(
        stage=PipelineStage.RESEARCH,
    )

    assert item.key == "research"


def test_batch_stage_key():

    item = checkpoint(
        stage=PipelineStage.EVIDENCE,
        batch_id=1,
    )

    assert item.key == "evidence:001"


@pytest.mark.parametrize(
    "stage",
    [
        PipelineStage.EVIDENCE,
        PipelineStage.MAPPING,
        PipelineStage.SOURCE_QUALITY,
        PipelineStage.ASSESSMENT_INPUT,
        PipelineStage.ASSESSMENT,
    ],
)
def test_batch_id_required(stage):

    with pytest.raises(ValidationError):

        checkpoint(stage=stage)


@pytest.mark.parametrize(
    "batch_id",
    [0, -1, True, "1"],
)
def test_invalid_batch_id(batch_id):

    with pytest.raises(ValidationError):

        checkpoint(
            stage=PipelineStage.EVIDENCE,
            batch_id=batch_id,
        )


@pytest.mark.parametrize(
    "stage",
    [
        PipelineStage.RESEARCH,
        PipelineStage.NORMALIZATION,
        PipelineStage.REPORT,
    ],
)
def test_research_stage_rejects_batch(stage):

    with pytest.raises(ValidationError):

        checkpoint(
            stage=stage,
            batch_id=1,
        )


def test_valid_checkpoint_requires_hash():

    with pytest.raises(
        ValidationError,
        match="requires SHA256",
    ):

        StageCheckpoint(
            stage=PipelineStage.REPORT,
            path="report.json",
            status=CheckpointStatus.VALID,
        )


def test_missing_checkpoint_rejects_hash():

    with pytest.raises(ValidationError):

        StageCheckpoint(
            stage=PipelineStage.REPORT,
            path="report.json",
            status=CheckpointStatus.MISSING,
            sha256=SHA256,
        )


@pytest.mark.parametrize(
    "stage,batch_id",
    [
        (PipelineStage.NORMALIZATION, None),
        (PipelineStage.EVIDENCE, 1),
        (PipelineStage.ASSESSMENT, 1),
    ],
)
def test_api_stages(stage, batch_id):

    item = checkpoint(
        stage=stage,
        batch_id=batch_id,
    )

    assert item.requires_api is True


@pytest.mark.parametrize(
    "stage,batch_id",
    [
        (PipelineStage.RESEARCH, None),
        (PipelineStage.MAPPING, 1),
        (PipelineStage.SOURCE_QUALITY, 1),
        (PipelineStage.ASSESSMENT_INPUT, 1),
        (PipelineStage.REPORT, None),
    ],
)
def test_offline_stages(stage, batch_id):

    item = checkpoint(
        stage=stage,
        batch_id=batch_id,
    )

    assert item.requires_api is False


def test_reuse_valid_checkpoint():

    item = planned()

    assert item.action == ExecutionAction.REUSE
    assert item.requires_api is False


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.MISSING,
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_reuse_requires_valid_checkpoint(status):

    with pytest.raises(ValidationError):

        planned(status=status)


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.VALID,
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_execute_requires_missing_checkpoint(status):

    with pytest.raises(ValidationError):

        planned(
            status=status,
            action=ExecutionAction.EXECUTE,
        )


def test_missing_research_cannot_execute():

    with pytest.raises(ValidationError):

        planned(
            stage=PipelineStage.RESEARCH,
            status=CheckpointStatus.MISSING,
            action=ExecutionAction.EXECUTE,
        )


def test_missing_normalization_requires_api():

    item = planned(
        status=CheckpointStatus.MISSING,
        action=ExecutionAction.EXECUTE,
    )

    assert item.requires_api is True


def test_missing_report_is_offline():

    item = planned(
        stage=PipelineStage.REPORT,
        status=CheckpointStatus.MISSING,
        action=ExecutionAction.EXECUTE,
    )

    assert item.requires_api is False


def test_api_permission_required():

    item = planned(
        status=CheckpointStatus.MISSING,
        action=ExecutionAction.EXECUTE,
    )

    with pytest.raises(
        ValidationError,
        match="API execution is not allowed",
    ):

        PipelinePlan(
            options=PipelineOptions(
                research_id=RESEARCH_ID,
            ),
            stages=[item],
        )


def test_api_permission_granted():

    item = planned(
        status=CheckpointStatus.MISSING,
        action=ExecutionAction.EXECUTE,
    )

    plan = PipelinePlan(
        options=PipelineOptions(
            research_id=RESEARCH_ID,
            allow_api=True,
        ),
        stages=[item],
    )

    assert plan.api_stage_count == 1
    assert plan.executable is True


def test_dry_run_not_executable():

    plan = PipelinePlan(
        options=PipelineOptions(
            research_id=RESEARCH_ID,
            dry_run=True,
        ),
        stages=[planned()],
    )

    assert plan.executable is False
    assert plan.blocked is False


def test_blocked_plan_not_executable():

    item = planned(
        status=CheckpointStatus.INVALID,
        action=ExecutionAction.BLOCKED,
    )

    plan = PipelinePlan(
        options=PipelineOptions(
            research_id=RESEARCH_ID,
        ),
        stages=[item],
    )

    assert plan.blocked is True
    assert plan.executable is False


def test_duplicate_stage_rejected():

    with pytest.raises(
        ValidationError,
        match="Duplicate pipeline stage",
    ):

        PipelinePlan(
            options=PipelineOptions(
                research_id=RESEARCH_ID,
            ),
            stages=[
                planned(),
                planned(),
            ],
        )


def test_empty_plan_rejected():

    with pytest.raises(ValidationError):

        PipelinePlan(
            options=PipelineOptions(
                research_id=RESEARCH_ID,
            ),
            stages=[],
        )


def test_pipeline_statistics():

    plan = PipelinePlan(
        options=PipelineOptions(
            research_id=RESEARCH_ID,
        ),
        stages=[
            planned(),
            planned(
                stage=PipelineStage.REPORT,
                status=CheckpointStatus.MISSING,
                action=ExecutionAction.EXECUTE,
            ),
        ],
    )

    assert plan.statistics == {
        "total": 2,
        "reuse": 1,
        "execute": 1,
        "blocked": 0,
        "api_stages": 0,
        "dry_run": False,
        "allow_api": False,
        "executable": True,
    }


def test_json_roundtrip():

    plan = PipelinePlan(
        options=PipelineOptions(
            research_id=RESEARCH_ID,
        ),
        stages=[planned()],
    )

    restored = PipelinePlan.model_validate_json(
        plan.model_dump_json()
    )

    assert restored == plan


def test_extra_field_rejected():

    with pytest.raises(ValidationError):

        PipelineOptions(
            research_id=RESEARCH_ID,
            unexpected=True,
        )
