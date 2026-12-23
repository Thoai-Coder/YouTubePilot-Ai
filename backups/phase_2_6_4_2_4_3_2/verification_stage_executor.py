from abc import ABC, abstractmethod

from engines.verification_pipeline_models import (
    PipelineStage,
    PipelineOptions,
    PlannedStage,
    StageCheckpoint,
)

from engines.verification_execution_models import (
    StageExecutionStatus,
    StageExecutionResult,
)

from engines.verification_report_validator import (
    ReportCheckpointValidator,
)

from engines.verification_execution_planner import (
    ExecutionPlanner,
)


class StageExecutionError(RuntimeError):
    """Raised when stage execution fails."""


class StageExecutionBlockedError(StageExecutionError):
    """Raised when a safety guard blocks execution."""


class BaseStageExecutor(ABC):

    def __init__(
        self,
        validator: ReportCheckpointValidator | None = None,
    ):

        self.validator = (
            validator
            if validator is not None
            else ReportCheckpointValidator()
        )

        self.inspector = self.validator.inspector

        self.planner = ExecutionPlanner(
            validator=self.validator
        )

    @property
    @abstractmethod
    def stage(self) -> PipelineStage:
        """Return the supported pipeline stage."""
        raise NotImplementedError

    @abstractmethod
    def execute_stage(
        self,
        options: PipelineOptions,
        checkpoint: StageCheckpoint,
    ) -> None:
        """Execute the engine and persist its checkpoint."""
        raise NotImplementedError

    def validate_checkpoint(
        self,
        options: PipelineOptions,
        checkpoint: StageCheckpoint,
    ) -> StageCheckpoint:

        return self.planner.validate_checkpoint(
            research_id=options.research_id,
            stage=checkpoint.stage,
            batch_id=checkpoint.batch_id,
        )

    def build_result(
        self,
        options: PipelineOptions,
        planned: PlannedStage,
        checkpoint: StageCheckpoint,
        status: StageExecutionStatus,
        message: str,
        elapsed_seconds: float = 0.0,
        error_type: str | None = None,
    ) -> StageExecutionResult:

        if checkpoint.stage != planned.checkpoint.stage:

            raise ValueError(
                "Execution result stage mismatch"
            )

        if checkpoint.batch_id != planned.checkpoint.batch_id:

            raise ValueError(
                "Execution result batch ID mismatch"
            )

        return StageExecutionResult(
            research_id=options.research_id,
            checkpoint=checkpoint.model_copy(
                deep=True
            ),
            action=planned.action,
            status=status,
            message=message,
            elapsed_seconds=elapsed_seconds,
            error_type=error_type,
        )

    def run(
        self,
        options: PipelineOptions,
        planned: PlannedStage,
    ) -> StageExecutionResult:

        raise NotImplementedError(
            "Execution lifecycle is not implemented"
        )
