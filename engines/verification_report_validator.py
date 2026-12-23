from pathlib import Path

from config.settings import settings

from engines.verification_assessment_validator import (
    AssessmentCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)

from engines.verification_report import (
    VerificationReportBuilder,
)

from engines.verification_report_models import (
    VerificationReport,
)

from engines.verification_report_store import (
    VerificationReportStore,
)

from engines.verification_report_engine import (
    VerificationReportEngine,
)


class ReportCheckpointValidator(
    AssessmentCheckpointValidator
):

    def __init__(
        self,
        inspector=None,
        batch_size=None,
    ):

        super().__init__(
            inspector=inspector,
            batch_size=batch_size,
        )

        self.report_store = VerificationReportStore(
            root=(
                self.inspector.storage_dir
                / "verification"
                / "reports"
            )
        )

        self.report_builder = (
            VerificationReportBuilder()
        )

        self.report_engine = (
            VerificationReportEngine(
                builder=self.report_builder,
                store=self.report_store,
            )
        )

    def validate_report_payload(
        self,
        payload: dict,
        research_id: str,
    ) -> VerificationReport:

        return self.report_store.validate_envelope(
            payload,
            research_id,
        )

    def validate_report_dependency(
        self,
        saved: VerificationReport,
        current: VerificationReport,
    ):

        try:

            self.report_engine.validate_consistency(
                saved,
                current,
            )

        except ValueError as exc:

            raise StaleCheckpointError(
                str(exc)
            ) from exc

    def validate_report(
        self,
        research_id: str,
    ) -> StageCheckpoint:

        checkpoint = (
            self.inspector.inspect_checkpoint(
                research_id,
                PipelineStage.REPORT,
            )
        )

        if checkpoint.status != (
            CheckpointStatus.PRESENT
        ):

            return checkpoint

        try:

            envelope = self.read_snapshot(
                checkpoint
            )

            saved = self.validate_report_payload(
                envelope,
                research_id,
            )

            normalization = (
                self.validate_normalization(
                    research_id
                )
            )

            if normalization.status != (
                CheckpointStatus.VALID
            ):

                return self.update_status(
                    checkpoint,
                    CheckpointStatus.PRESENT,
                    "Normalization dependency "
                    "is not valid",
                )

            normalized = self.read_snapshot(
                normalization
            )

            expected_batches = (
                self.build_expected_batches(
                    normalized
                )
            )

            expected_ids = {
                batch.batch_id
                for batch in expected_batches
            }

            saved_ids = {
                batch.batch_id
                for batch in saved.batches
            }

            if saved_ids != expected_ids:

                raise StaleCheckpointError(
                    "Report batch coverage mismatch"
                )

            discovered_ids = set(
                self.inspector.discover_all_batch_ids(
                    research_id
                )
            )

            unexpected_ids = (
                discovered_ids - expected_ids
            )

            if unexpected_ids:

                raise StaleCheckpointError(
                    "Unexpected batch checkpoints: "
                    f"{sorted(unexpected_ids)}"
                )

            dependencies = [normalization]

            for batch_id in sorted(expected_ids):

                assessment = (
                    self.validate_assessment(
                        research_id,
                        batch_id,
                    )
                )

                if assessment.status != (
                    CheckpointStatus.VALID
                ):

                    return self.update_status(
                        checkpoint,
                        CheckpointStatus.PRESENT,
                        f"Assessment dependency "
                        f"{batch_id} is not valid: "
                        f"{assessment.status.value}",
                    )

                dependencies.append(assessment)

            # The existing builder uses settings.storage_dir.
            # Reject a different inspector root rather than
            # silently rebuilding from another storage tree.

            if (
                Path(self.inspector.storage_dir).resolve()
                != Path(settings.storage_dir).resolve()
            ):

                raise ValueError(
                    "Report builder storage root "
                    "does not match inspector root"
                )

            current = (
                self.report_builder.build_report(
                    research_id
                )
            )

            self.validate_report_dependency(
                saved,
                current,
            )

            # Recheck direct dependency snapshots.

            for dependency in dependencies:

                self.read_snapshot(dependency)

            self.read_snapshot(checkpoint)

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Report envelope, SHA256, schema, "
                "safety policy, batch coverage and "
                "checkpoint consistency checks passed",
            )

        except StaleCheckpointError as exc:

            return self.update_status(
                checkpoint,
                CheckpointStatus.STALE,
                str(exc),
            )

        except (
            ValueError,
            OSError,
            TypeError,
            KeyError,
        ) as exc:

            return self.update_status(
                checkpoint,
                CheckpointStatus.INVALID,
                str(exc),
            )
