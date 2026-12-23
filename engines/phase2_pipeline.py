"""Reusable verification orchestration; no implicit permission for API calls."""

from collections.abc import Callable

from core.operation_lock import storage_operation_lock
from engines.phase2_stages import disabled, registry
from engines.verification_checkpoint_writer import AtomicCheckpointWriter
from engines.verification_execution_planner import ExecutionPlanner
from engines.verification_pipeline_models import (
    ExecutionAction,
    PipelineOptions,
    PipelinePlan,
    PipelineStage,
)
from engines.verification_report_validator import ReportCheckpointValidator


class Phase2PipelineError(RuntimeError):
    """A blocked or failed stage stopped the pipeline without overwriting data."""


class Phase2Pipeline:
    def __init__(
        self,
        validator: ReportCheckpointValidator | None = None,
        *,
        writer=AtomicCheckpointWriter,
        paid: Callable = disabled,
    ) -> None:
        self.validator = validator if validator is not None else ReportCheckpointValidator()
        self.planner = ExecutionPlanner(self.validator)
        self.executors = registry(writer, paid)

    def run(self, options: PipelineOptions) -> PipelinePlan:
        with storage_operation_lock(self.validator.inspector.storage_dir):
            return self._run(options)

    def _run(self, options: PipelineOptions) -> PipelinePlan:
        options = PipelineOptions.model_validate(options.model_dump())
        completed: dict[str, str] = {}
        # Before normalization exists the planner cannot know the batch count.
        for _ in range(2):
            plan = self.planner.build_plan(options)
            if options.dry_run:
                return plan
            if plan.blocked:
                blocked = [item.checkpoint.key for item in plan.stages
                           if item.action == ExecutionAction.BLOCKED]
                raise Phase2PipelineError("Blocked stages: " + ", ".join(blocked))
            for item in plan.stages:
                checkpoint = item.checkpoint
                if checkpoint.key in completed:
                    if (item.action != ExecutionAction.REUSE
                            or checkpoint.sha256 != completed[checkpoint.key]):
                        raise Phase2PipelineError("Checkpoint changed after execution")
                    continue
                result = self.executors[checkpoint.stage](self.validator).run(options, item)
                if not result.successful:
                    raise Phase2PipelineError(
                        f"{checkpoint.key}: {result.status.value}; "
                        f"{result.message}; {result.error_type or ''}"
                    )
                completed[checkpoint.key] = result.checkpoint.sha256
            if plan.stages[-1].checkpoint.stage == PipelineStage.REPORT:
                break
        final = self.planner.build_plan(options)
        if (final.stages[-1].checkpoint.stage != PipelineStage.REPORT
                or any(item.action != ExecutionAction.REUSE for item in final.stages)
                or {item.checkpoint.key: item.checkpoint.sha256 for item in final.stages}
                != completed):
            raise Phase2PipelineError("Incomplete pipeline or checkpoints changed")
        return final