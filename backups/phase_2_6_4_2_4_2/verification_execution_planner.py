from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    ExecutionAction,
    PipelineOptions,
    StageCheckpoint,
    PlannedStage,
    PipelinePlan,
)

from engines.verification_report_validator import (
    ReportCheckpointValidator,
)


class ExecutionPlanner:

    BATCH_ORDER = (
        PipelineStage.EVIDENCE,
        PipelineStage.MAPPING,
        PipelineStage.SOURCE_QUALITY,
        PipelineStage.ASSESSMENT_INPUT,
        PipelineStage.ASSESSMENT,
    )

    VALIDATOR_METHODS = {
        PipelineStage.RESEARCH:
            "validate_research",

        PipelineStage.NORMALIZATION:
            "validate_normalization",

        PipelineStage.EVIDENCE:
            "validate_evidence",

        PipelineStage.MAPPING:
            "validate_mapping",

        PipelineStage.SOURCE_QUALITY:
            "validate_source_quality",

        PipelineStage.ASSESSMENT_INPUT:
            "validate_assessment_input",

        PipelineStage.ASSESSMENT:
            "validate_assessment",

        PipelineStage.REPORT:
            "validate_report",
    }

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

    def validate_checkpoint(
        self,
        research_id: str,
        stage: PipelineStage,
        batch_id: int | None = None,
    ) -> StageCheckpoint:

        method_name = self.VALIDATOR_METHODS[stage]

        method = getattr(
            self.validator,
            method_name,
        )

        if batch_id is None:

            checkpoint = method(research_id)

        else:

            checkpoint = method(
                research_id,
                batch_id,
            )

        if checkpoint.stage != stage:

            raise ValueError(
                "Validator returned unexpected stage"
            )

        if checkpoint.batch_id != batch_id:

            raise ValueError(
                "Validator returned unexpected batch ID"
            )

        return checkpoint

    @staticmethod
    def decide_action(
        checkpoint: StageCheckpoint,
        options: PipelineOptions,
        dependencies: list[PlannedStage] | None = None,
    ) -> PlannedStage:

        dependencies = dependencies or []

        blocked_dependencies = [
            item.checkpoint.key
            for item in dependencies
            if item.action == ExecutionAction.BLOCKED
        ]

        if blocked_dependencies:

            return PlannedStage(
                checkpoint=checkpoint,
                action=ExecutionAction.BLOCKED,
                reason=(
                    "Blocked dependencies: "
                    + ", ".join(blocked_dependencies)
                ),
            )

        if checkpoint.status == CheckpointStatus.VALID:

            if any(
                item.action != ExecutionAction.REUSE
                for item in dependencies
            ):

                return PlannedStage(
                    checkpoint=checkpoint,
                    action=ExecutionAction.BLOCKED,
                    reason=(
                        "Valid checkpoint requires "
                        "reusable dependencies"
                    ),
                )

            return PlannedStage(
                checkpoint=checkpoint,
                action=ExecutionAction.REUSE,
                reason="Validated checkpoint can be reused",
            )

        if checkpoint.status != CheckpointStatus.MISSING:

            return PlannedStage(
                checkpoint=checkpoint,
                action=ExecutionAction.BLOCKED,
                reason=(
                    f"Checkpoint status: "
                    f"{checkpoint.status.value}. "
                    f"{checkpoint.reason}"
                ).strip(),
            )

        if checkpoint.stage == PipelineStage.RESEARCH:

            return PlannedStage(
                checkpoint=checkpoint,
                action=ExecutionAction.BLOCKED,
                reason="Research checkpoint must exist",
            )

        if (
            checkpoint.requires_api
            and not options.allow_api
        ):

            return PlannedStage(
                checkpoint=checkpoint,
                action=ExecutionAction.BLOCKED,
                reason="API execution is not allowed",
            )

        return PlannedStage(
            checkpoint=checkpoint,
            action=ExecutionAction.EXECUTE,
            reason=(
                "Missing checkpoint; "
                "dependencies can be satisfied"
            ),
        )

    def plan_stage(
        self,
        options: PipelineOptions,
        stage: PipelineStage,
        batch_id: int | None = None,
        dependencies: list[PlannedStage] | None = None,
    ) -> PlannedStage:

        checkpoint = self.validate_checkpoint(
            research_id=options.research_id,
            stage=stage,
            batch_id=batch_id,
        )

        return self.decide_action(
            checkpoint=checkpoint,
            options=options,
            dependencies=dependencies,
        )

    def get_expected_batch_ids(
        self,
        normalization: StageCheckpoint,
    ) -> list[int]:

        if (
            normalization.stage
            != PipelineStage.NORMALIZATION
        ):

            raise ValueError(
                "Expected normalization checkpoint"
            )

        if (
            normalization.status
            != CheckpointStatus.VALID
        ):

            raise ValueError(
                "Normalization must be valid"
            )

        payload = self.validator.read_snapshot(
            normalization
        )

        batches = (
            self.validator.build_expected_batches(
                payload
            )
        )

        batch_ids = [
            batch.batch_id
            for batch in batches
        ]

        if not batch_ids:

            raise ValueError(
                "Expected at least one batch"
            )

        if batch_ids != list(
            range(1, len(batch_ids) + 1)
        ):

            raise ValueError(
                "Unexpected batch sequence"
            )

        return batch_ids

    def build_plan(
        self,
        options: PipelineOptions,
    ) -> PipelinePlan:

        options = PipelineOptions.model_validate(
            options.model_dump()
        )

        stages: list[PlannedStage] = []

        research = self.plan_stage(
            options,
            PipelineStage.RESEARCH,
        )

        stages.append(research)

        normalization = self.plan_stage(
            options,
            PipelineStage.NORMALIZATION,
            dependencies=[research],
        )

        stages.append(normalization)

        discovered_ids = set(
            self.inspector.discover_all_batch_ids(
                options.research_id
            )
        )

        if normalization.action != ExecutionAction.REUSE:

            report = self.inspector.inspect_checkpoint(
                options.research_id,
                PipelineStage.REPORT,
            )

            if (
                discovered_ids
                or report.status
                != CheckpointStatus.MISSING
            ):

                raise ValueError(
                    "Downstream checkpoints exist "
                    "without reusable normalization"
                )

            # Batch count is not available yet.
            # The orchestrator must replan after
            # successful normalization.

            return PipelinePlan(
                options=options,
                stages=stages,
            )

        expected_ids = self.get_expected_batch_ids(
            normalization.checkpoint
        )

        unexpected_ids = (
            discovered_ids - set(expected_ids)
        )

        if unexpected_ids:

            raise ValueError(
                "Unexpected batch checkpoints: "
                f"{sorted(unexpected_ids)}"
            )

        assessments: list[PlannedStage] = []

        for batch_id in expected_ids:

            previous = normalization

            for stage in self.BATCH_ORDER:

                planned = self.plan_stage(
                    options=options,
                    stage=stage,
                    batch_id=batch_id,
                    dependencies=[previous],
                )

                stages.append(planned)

                previous = planned

            assessments.append(previous)

        report = self.plan_stage(
            options=options,
            stage=PipelineStage.REPORT,
            dependencies=assessments,
        )

        stages.append(report)

        return PipelinePlan(
            options=options,
            stages=stages,
        )
