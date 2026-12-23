from enum import StrEnum

from pydantic import Field, model_validator

from engines.verification_pipeline_models import (
    PipelineBaseModel,
    StageCheckpoint,
    CheckpointStatus,
    ExecutionAction,
    PipelineStage,
)


class StageExecutionStatus(StrEnum):

    COMPLETED = "completed"
    REUSED = "reused"
    BLOCKED = "blocked"
    FAILED = "failed"


class StageExecutionResult(PipelineBaseModel):

    research_id: str = Field(
        pattern=r"^[a-f0-9]{32}$",
        strict=True,
    )

    checkpoint: StageCheckpoint

    action: ExecutionAction

    status: StageExecutionStatus

    message: str = Field(min_length=1)

    elapsed_seconds: float = Field(
        default=0.0,
        ge=0,
        allow_inf_nan=False,
    )

    error_type: str | None = None

    @model_validator(mode="after")
    def validate_result(self):

        if self.status == StageExecutionStatus.COMPLETED:

            if self.action != ExecutionAction.EXECUTE:
                raise ValueError(
                    "Completed result requires EXECUTE"
                )

            if self.checkpoint.status != CheckpointStatus.VALID:
                raise ValueError(
                    "Completed result requires valid checkpoint"
                )

            if self.checkpoint.stage == PipelineStage.RESEARCH:
                raise ValueError(
                    "Research cannot be executed"
                )

        elif self.status == StageExecutionStatus.REUSED:

            if self.action != ExecutionAction.REUSE:
                raise ValueError(
                    "Reused result requires REUSE"
                )

            if self.checkpoint.status != CheckpointStatus.VALID:
                raise ValueError(
                    "Reused result requires valid checkpoint"
                )

        elif self.status == StageExecutionStatus.FAILED:

            if self.action == ExecutionAction.BLOCKED:
                raise ValueError(
                    "Blocked action cannot fail execution"
                )

            if not self.error_type:
                raise ValueError(
                    "Failed result requires error type"
                )

        if self.status != StageExecutionStatus.FAILED:

            if self.error_type is not None:
                raise ValueError(
                    "Only failed results may contain error type"
                )

        return self

    @property
    def key(self) -> str:

        return self.checkpoint.key

    @property
    def successful(self) -> bool:

        return self.status in {
            StageExecutionStatus.COMPLETED,
            StageExecutionStatus.REUSED,
        }

    @property
    def executed(self) -> bool:

        return (
            self.status
            == StageExecutionStatus.COMPLETED
        )

    @property
    def reused(self) -> bool:

        return (
            self.status
            == StageExecutionStatus.REUSED
        )

    @property
    def blocked(self) -> bool:

        return (
            self.status
            == StageExecutionStatus.BLOCKED
        )

    @property
    def failed(self) -> bool:

        return (
            self.status
            == StageExecutionStatus.FAILED
        )
