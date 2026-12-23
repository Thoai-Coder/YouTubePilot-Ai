import pytest

from pydantic import ValidationError

from engines.verification_execution_models import (
    StageExecutionStatus,
    StageExecutionResult,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    ExecutionAction,
    StageCheckpoint,
)


RID = "a" * 32

COMPLETED = StageExecutionStatus.COMPLETED
REUSED = StageExecutionStatus.REUSED
BLOCKED = StageExecutionStatus.BLOCKED
FAILED = StageExecutionStatus.FAILED

EXECUTE = ExecutionAction.EXECUTE
REUSE = ExecutionAction.REUSE
BLOCK = ExecutionAction.BLOCKED

VALID = CheckpointStatus.VALID
MISSING = CheckpointStatus.MISSING
INVALID = CheckpointStatus.INVALID


def make_checkpoint(
    stage=PipelineStage.MAPPING,
    status=VALID,
    batch_id=1,
):

    return StageCheckpoint(
        stage=stage,
        batch_id=batch_id,
        path="mock/checkpoint.json",
        status=status,
        reason="Test checkpoint",
        sha256=(
            "a" * 64
            if status == VALID
            else None
        ),
    )


def make_result(**overrides):

    data = {
        "research_id": RID,
        "checkpoint": make_checkpoint(),
        "action": EXECUTE,
        "status": COMPLETED,
        "message": "Test execution result",
        "elapsed_seconds": 0.25,
    }

    data.update(overrides)

    return StageExecutionResult(**data)


def test_completed_result():

    result = make_result()

    assert result.successful is True
    assert result.executed is True
    assert result.reused is False
    assert result.blocked is False
    assert result.failed is False

    assert result.key == "mapping:001"


def test_reused_result():

    result = make_result(
        action=REUSE,
        status=REUSED,
    )

    assert result.successful is True
    assert result.executed is False
    assert result.reused is True
    assert result.blocked is False
    assert result.failed is False


@pytest.mark.parametrize(
    "action",
    list(ExecutionAction),
)
def test_blocked_result(action):

    result = make_result(
        action=action,
        status=BLOCKED,
        checkpoint=make_checkpoint(
            status=MISSING
        ),
    )

    assert result.successful is False
    assert result.executed is False
    assert result.reused is False
    assert result.blocked is True
    assert result.failed is False


@pytest.mark.parametrize(
    "action",
    [EXECUTE, REUSE],
)
def test_failed_result(action):

    result = make_result(
        action=action,
        status=FAILED,
        error_type="RuntimeError",
        checkpoint=make_checkpoint(
            status=INVALID
        ),
    )

    assert result.successful is False
    assert result.executed is False
    assert result.reused is False
    assert result.blocked is False
    assert result.failed is True

    assert result.error_type == "RuntimeError"


@pytest.mark.parametrize(
    "action",
    [REUSE, BLOCK],
)
def test_completed_requires_execute(action):

    with pytest.raises(
        ValidationError,
        match="Completed result requires EXECUTE",
    ):

        make_result(action=action)


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.MISSING,
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_completed_requires_valid_checkpoint(
    status,
):

    with pytest.raises(
        ValidationError,
        match="Completed result requires valid checkpoint",
    ):

        make_result(
            checkpoint=make_checkpoint(
                status=status
            )
        )


def test_research_cannot_be_executed():

    with pytest.raises(
        ValidationError,
        match="Research cannot be executed",
    ):

        make_result(
            checkpoint=make_checkpoint(
                stage=PipelineStage.RESEARCH,
                batch_id=None,
            )
        )


def test_research_can_be_reused():

    result = make_result(
        action=REUSE,
        status=REUSED,
        checkpoint=make_checkpoint(
            stage=PipelineStage.RESEARCH,
            batch_id=None,
        ),
    )

    assert result.key == "research"
    assert result.successful is True
    assert result.reused is True


@pytest.mark.parametrize(
    "action",
    [EXECUTE, BLOCK],
)
def test_reused_requires_reuse(action):

    with pytest.raises(
        ValidationError,
        match="Reused result requires REUSE",
    ):

        make_result(
            action=action,
            status=REUSED,
        )


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.MISSING,
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_reused_requires_valid_checkpoint(
    status,
):

    with pytest.raises(
        ValidationError,
        match="Reused result requires valid checkpoint",
    ):

        make_result(
            action=REUSE,
            status=REUSED,
            checkpoint=make_checkpoint(
                status=status
            ),
        )


def test_blocked_action_cannot_fail():

    with pytest.raises(
        ValidationError,
        match="Blocked action cannot fail execution",
    ):

        make_result(
            action=BLOCK,
            status=FAILED,
            error_type="RuntimeError",
        )


@pytest.mark.parametrize(
    "error_type",
    [None, "", "   "],
)
def test_failed_requires_error_type(
    error_type,
):

    with pytest.raises(
        ValidationError,
        match="Failed result requires error type",
    ):

        make_result(
            status=FAILED,
            error_type=error_type,
        )


@pytest.mark.parametrize(
    "status,action",
    [
        (COMPLETED, EXECUTE),
        (REUSED, REUSE),
        (BLOCKED, BLOCK),
    ],
)
def test_nonfailed_rejects_error_type(
    status,
    action,
):

    with pytest.raises(
        ValidationError,
        match="Only failed results may contain error type",
    ):

        make_result(
            status=status,
            action=action,
            error_type="RuntimeError",
        )


@pytest.mark.parametrize(
    "research_id",
    [
        "",
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        123,
        None,
    ],
)
def test_invalid_research_id(research_id):

    with pytest.raises(ValidationError):

        make_result(
            research_id=research_id
        )


@pytest.mark.parametrize(
    "elapsed_seconds",
    [
        -1,
        -0.001,
        float("inf"),
        float("-inf"),
        float("nan"),
    ],
)
def test_invalid_elapsed_seconds(
    elapsed_seconds,
):

    with pytest.raises(ValidationError):

        make_result(
            elapsed_seconds=elapsed_seconds
        )


@pytest.mark.parametrize(
    "elapsed_seconds",
    [0, 0.001, 1.5, 100],
)
def test_valid_elapsed_seconds(
    elapsed_seconds,
):

    result = make_result(
        elapsed_seconds=elapsed_seconds
    )

    assert (
        result.elapsed_seconds
        == elapsed_seconds
    )


@pytest.mark.parametrize(
    "message",
    ["", "   "],
)
def test_empty_message(message):

    with pytest.raises(ValidationError):

        make_result(message=message)


def test_unknown_status():

    with pytest.raises(ValidationError):

        make_result(
            status="unknown"
        )


def test_unknown_action():

    with pytest.raises(ValidationError):

        make_result(
            action="unknown"
        )


def test_extra_field_rejected():

    with pytest.raises(ValidationError):

        make_result(
            unexpected_field=True
        )


def test_default_elapsed_seconds():

    result = StageExecutionResult(
        research_id=RID,
        checkpoint=make_checkpoint(),
        action=EXECUTE,
        status=COMPLETED,
        message="Completed",
    )

    assert result.elapsed_seconds == 0.0
    assert result.error_type is None


@pytest.mark.parametrize(
    "status,action,error_type",
    [
        (COMPLETED, EXECUTE, None),
        (REUSED, REUSE, None),
        (BLOCKED, BLOCK, None),
        (FAILED, EXECUTE, "RuntimeError"),
    ],
)
def test_json_roundtrip(
    status,
    action,
    error_type,
):

    original = make_result(
        status=status,
        action=action,
        error_type=error_type,
    )

    serialized = original.model_dump_json()

    restored = (
        StageExecutionResult.model_validate_json(
            serialized
        )
    )

    assert restored == original

    assert (
        restored.successful
        == original.successful
    )

    assert restored.key == original.key


def test_invalid_assignment_rejected():

    result = make_result()

    with pytest.raises(ValidationError):

        result.elapsed_seconds = -1


def test_message_whitespace_stripped():

    result = make_result(
        message="  Completed successfully  "
    )

    assert (
        result.message
        == "Completed successfully"
    )
