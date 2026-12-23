from abc import ABC, abstractmethod
from pathlib import Path
from time import perf_counter

from engines.verification_pipeline_models import (
    PipelineStage,
    PipelineOptions,
    PlannedStage,
    StageCheckpoint,
    ExecutionAction,
    CheckpointStatus,
    API_STAGES,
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

    def validate_permissions(
        self,
        options: PipelineOptions,
        planned: PlannedStage,
    ) -> None:

        # Revalidate mutable model inputs.

        options = PipelineOptions.model_validate(
            options.model_dump()
        )

        planned = PlannedStage.model_validate(
            planned.model_dump()
        )

        checkpoint = planned.checkpoint

        if checkpoint.stage != self.stage:

            raise StageExecutionBlockedError(
                "Executor stage mismatch"
            )

        if options.dry_run:

            raise StageExecutionBlockedError(
                "Execution is disabled in dry-run mode"
            )

        if planned.action == ExecutionAction.BLOCKED:

            raise StageExecutionBlockedError(
                "Planned stage is blocked"
            )

        if planned.action == ExecutionAction.EXECUTE:

            if checkpoint.stage == PipelineStage.RESEARCH:

                raise StageExecutionBlockedError(
                    "Research execution is not supported"
                )

            if (
                checkpoint.stage in API_STAGES
                and not options.allow_api
            ):

                raise StageExecutionBlockedError(
                    "API execution is not allowed"
                )

        expected_path = self.inspector.get_checkpoint_path(
            research_id=options.research_id,
            stage=checkpoint.stage,
            batch_id=checkpoint.batch_id,
        )

        actual_path = Path(checkpoint.path)

        if actual_path.absolute() != expected_path.absolute():

            raise StageExecutionBlockedError(
                "Checkpoint path mismatch"
            )

    def require_valid_dependency(
        self,
        options: PipelineOptions,
        stage: PipelineStage,
        batch_id: int | None = None,
    ) -> StageCheckpoint:

        checkpoint = self.planner.validate_checkpoint(
            research_id=options.research_id,
            stage=stage,
            batch_id=batch_id,
        )

        if checkpoint.status != CheckpointStatus.VALID:

            raise StageExecutionBlockedError(
                f"Dependency {checkpoint.key} "
                f"is not valid: "
                f"{checkpoint.status.value}"
            )

        expected_path = self.inspector.get_checkpoint_path(
            research_id=options.research_id,
            stage=stage,
            batch_id=batch_id,
        )

        if (
            Path(checkpoint.path).absolute()
            != expected_path.absolute()
        ):

            raise StageExecutionBlockedError(
                f"Dependency {checkpoint.key} "
                "path mismatch"
            )

        return checkpoint

    def validate_dependencies(
        self,
        options: PipelineOptions,
        checkpoint: StageCheckpoint,
    ) -> list[StageCheckpoint]:

        stage = checkpoint.stage
        batch_id = checkpoint.batch_id

        if stage != self.stage:

            raise StageExecutionBlockedError(
                "Executor stage mismatch"
            )

        if stage == PipelineStage.RESEARCH:

            return []

        if stage == PipelineStage.NORMALIZATION:

            return [
                self.require_valid_dependency(
                    options,
                    PipelineStage.RESEARCH,
                )
            ]

        normalization = self.require_valid_dependency(
            options,
            PipelineStage.NORMALIZATION,
        )

        expected_batch_ids = (
            self.planner.get_expected_batch_ids(
                normalization
            )
        )

        discovered_batch_ids = (
            self.inspector.discover_all_batch_ids(
                options.research_id
            )
        )

        unexpected = (
            set(discovered_batch_ids)
            - set(expected_batch_ids)
        )

        if unexpected:

            raise StageExecutionBlockedError(
                "Unexpected batch checkpoints: "
                f"{sorted(unexpected)}"
            )

        if stage == PipelineStage.REPORT:

            dependencies = [normalization]

            for expected_id in expected_batch_ids:

                dependencies.append(
                    self.require_valid_dependency(
                        options,
                        PipelineStage.ASSESSMENT,
                        expected_id,
                    )
                )

            return dependencies

        if batch_id not in expected_batch_ids:

            raise StageExecutionBlockedError(
                f"Unexpected batch ID: {batch_id}"
            )

        if stage == PipelineStage.EVIDENCE:

            return [normalization]

        dependency_map = {
            PipelineStage.MAPPING:
                PipelineStage.EVIDENCE,

            PipelineStage.SOURCE_QUALITY:
                PipelineStage.MAPPING,

            PipelineStage.ASSESSMENT_INPUT:
                PipelineStage.SOURCE_QUALITY,

            PipelineStage.ASSESSMENT:
                PipelineStage.ASSESSMENT_INPUT,
        }

        dependency_stage = dependency_map.get(stage)

        if dependency_stage is None:

            raise StageExecutionBlockedError(
                f"Unsupported stage: {stage}"
            )

        return [
            normalization,
            self.require_valid_dependency(
                options,
                dependency_stage,
                batch_id,
            ),
        ]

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

    def refresh_checkpoint(
        self,
        options: PipelineOptions,
        checkpoint: StageCheckpoint,
    ) -> StageCheckpoint:

        current = self.validate_checkpoint(
            options,
            checkpoint,
        )

        if (
            current.stage != checkpoint.stage
            or current.batch_id != checkpoint.batch_id
        ):

            raise StageExecutionError(
                "Refreshed checkpoint identity mismatch"
            )

        expected_path = self.inspector.get_checkpoint_path(
            research_id=options.research_id,
            stage=checkpoint.stage,
            batch_id=checkpoint.batch_id,
        )

        if (
            Path(current.path).absolute()
            != expected_path.absolute()
        ):

            raise StageExecutionError(
                "Refreshed checkpoint path mismatch"
            )

        return current

    @staticmethod
    def dependency_fingerprint(
        dependencies: list[StageCheckpoint],
    ) -> dict[str, str]:

        fingerprints = {}

        for dependency in dependencies:

            if (
                dependency.status
                != CheckpointStatus.VALID
                or not dependency.sha256
            ):

                raise StageExecutionError(
                    "Invalid dependency fingerprint"
                )

            if dependency.key in fingerprints:

                raise StageExecutionError(
                    "Duplicate dependency fingerprint"
                )

            fingerprints[dependency.key] = (
                dependency.sha256
            )

        return fingerprints

    def run(
        self,
        options: PipelineOptions,
        planned: PlannedStage,
    ) -> StageExecutionResult:

        started_at = perf_counter()

        # Invalid input contracts are rejected before
        # attempting to construct an execution result.

        options = PipelineOptions.model_validate(
            options.model_dump()
        )

        planned = PlannedStage.model_validate(
            planned.model_dump()
        )

        current = planned.checkpoint.model_copy(
            deep=True
        )

        engine_started = False

        def finish(
            status: StageExecutionStatus,
            message: str,
            error_type: str | None = None,
        ) -> StageExecutionResult:

            return self.build_result(
                options=options,
                planned=planned,
                checkpoint=current,
                status=status,
                message=message,
                elapsed_seconds=(
                    perf_counter() - started_at
                ),
                error_type=error_type,
            )

        try:

            self.validate_permissions(
                options,
                planned,
            )

            dependencies = self.validate_dependencies(
                options,
                current,
            )

            before = self.dependency_fingerprint(
                dependencies
            )

            current = self.refresh_checkpoint(
                options,
                current,
            )

            if planned.action == ExecutionAction.REUSE:

                if current.status != CheckpointStatus.VALID:

                    raise StageExecutionBlockedError(
                        "Reusable checkpoint is no longer valid"
                    )

                if (
                    current.sha256
                    != planned.checkpoint.sha256
                ):

                    raise StageExecutionBlockedError(
                        "Reusable checkpoint hash changed"
                    )

                return finish(
                    StageExecutionStatus.REUSED,
                    "Existing checkpoint reused",
                )

            if planned.action != ExecutionAction.EXECUTE:

                raise StageExecutionBlockedError(
                    "Unsupported execution action"
                )

            if current.status != CheckpointStatus.MISSING:

                raise StageExecutionBlockedError(
                    "Execution target is not missing"
                )

            # Recheck permission before calling the engine.

            self.validate_permissions(
                options,
                planned,
            )

            engine_started = True

            self.execute_stage(
                options.model_copy(deep=True),
                current.model_copy(deep=True),
            )

            current = self.refresh_checkpoint(
                options,
                current,
            )

            if current.status != CheckpointStatus.VALID:

                raise StageExecutionError(
                    "Post-execution checkpoint is not valid: "
                    f"{current.status.value}"
                )

            after_dependencies = (
                self.validate_dependencies(
                    options,
                    current,
                )
            )

            after = self.dependency_fingerprint(
                after_dependencies
            )

            if before != after:

                raise StageExecutionError(
                    "Dependencies changed during execution"
                )

            self.validator.read_snapshot(current)

            return finish(
                StageExecutionStatus.COMPLETED,
                "Stage executed successfully",
            )

        except StageExecutionBlockedError as exc:

            if not engine_started:

                return finish(
                    StageExecutionStatus.BLOCKED,
                    str(exc) or type(exc).__name__,
                )

            return finish(
                StageExecutionStatus.FAILED,
                "Stage failed after execution started",
                error_type=type(exc).__name__,
            )

        except Exception as exc:

            if planned.action == ExecutionAction.BLOCKED:

                return finish(
                    StageExecutionStatus.BLOCKED,
                    "Blocked plan could not be processed",
                )

            return finish(
                StageExecutionStatus.FAILED,
                "Stage execution or validation failed",
                error_type=type(exc).__name__,
            )
