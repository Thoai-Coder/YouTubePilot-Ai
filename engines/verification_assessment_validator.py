import math
import re

from collections import Counter

from engines.assessment import AssessmentEngine

from engines.assessment_models import (
    ClaimAssessment,
    BatchAssessmentResult,
)

from engines.verification_assessment_input_validator import (
    AssessmentInputCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)

from prompts.assessment import (
    ASSESSMENT_PROMPT_VERSION,
)


class AssessmentCheckpointValidator(
    AssessmentInputCheckpointValidator
):

    REPORT_FIELDS = {
        "schema_version",
        "prompt_version",
        "research_id",
        "batch_id",
        "topic",
        "created_at",
        "provider",
        "model",
        "input_sha256",
        "source_id_scope",
        "evidence_origin",
        "independent_verification",
        "assessment_status",
        "verification_status",
        "publication_approved",
        "claim_ids",
        "assessments",
        "sources",
        "generation_config",
        "usage",
        "finish_reason",
        "statistics",
    }

    METADATA_FIELDS = {
        "original_text",
        "category",
        "priority",
    }

    USAGE_FIELDS = {
        "input_tokens",
        "output_tokens",
        "thinking_tokens",
        "total_tokens",
    }

    GENERATION_FIELDS = {
        "temperature",
        "max_tokens",
        "thinking_level",
    }

    STATISTICS_FIELDS = {
        "claim_count",
        "statuses",
        "confidence",
        "script_actions",
    }

    def __init__(
        self,
        inspector=None,
        batch_size: int | None = None,
    ):

        super().__init__(
            inspector=inspector,
            batch_size=batch_size,
        )

        self.assessment_engine = AssessmentEngine()

    def validate_generation_config(
        self,
        config: dict,
    ):

        self.require_exact_fields(
            config,
            self.GENERATION_FIELDS,
            "generation_config",
        )

        temperature = config["temperature"]

        if (
            type(temperature) not in {int, float}
            or not math.isfinite(temperature)
            or not 0 <= temperature <= 2
        ):

            raise ValueError(
                "Invalid assessment temperature"
            )

        self.require_integer(
            config["max_tokens"],
            "generation_config.max_tokens",
            minimum=1,
        )

        thinking_level = config["thinking_level"]

        if thinking_level not in {
            "MINIMAL",
            "LOW",
            "MEDIUM",
            "HIGH",
            "XHIGH",
        }:

            raise ValueError(
                "Invalid assessment thinking level"
            )

    def validate_assessment_usage(
        self,
        usage: dict,
    ):

        self.require_exact_fields(
            usage,
            self.USAGE_FIELDS,
            "assessment usage",
        )

        for field in self.USAGE_FIELDS:

            self.require_integer(
                usage[field],
                f"usage.{field}",
            )

    def validate_assessment_statistics(
        self,
        statistics: dict,
        result: BatchAssessmentResult,
    ):

        self.require_exact_fields(
            statistics,
            self.STATISTICS_FIELDS,
            "assessment statistics",
        )

        self.require_integer(
            statistics["claim_count"],
            "statistics.claim_count",
            minimum=1,
        )

        if statistics["claim_count"] != len(
            result.assessments
        ):

            raise ValueError(
                "Assessment claim count mismatch"
            )

        expected = {
            "statuses": dict(Counter(
                item.status
                for item in result.assessments
            )),
            "confidence": dict(Counter(
                item.confidence
                for item in result.assessments
            )),
            "script_actions": dict(Counter(
                item.script_action
                for item in result.assessments
            )),
        }

        for field, counts in expected.items():

            self.validate_counts(
                statistics[field],
                counts,
                f"assessment.statistics.{field}",
            )

    def validate_assessment_payload(
        self,
        payload: dict,
    ) -> BatchAssessmentResult:

        self.require_exact_fields(
            payload,
            self.REPORT_FIELDS,
            "assessment report",
        )

        self.validate_common(payload)

        self.assessment_engine.validate_identity(
            payload["research_id"],
            payload["batch_id"],
        )

        for field in [
            "prompt_version",
            "topic",
            "created_at",
            "provider",
            "model",
            "input_sha256",
            "finish_reason",
        ]:

            self.require_text(
                payload[field],
                field,
            )

        if not re.fullmatch(
            r"[a-f0-9]{64}",
            payload["input_sha256"],
        ):

            raise ValueError(
                "Invalid assessment input SHA256"
            )

        if payload["source_id_scope"] != "batch":

            raise ValueError(
                "Invalid assessment source scope"
            )

        if (
            payload["evidence_origin"]
            != "llm_grounded_summary"
        ):

            raise ValueError(
                "Invalid assessment evidence origin"
            )

        if payload["assessment_status"] != "completed":

            raise ValueError(
                "Assessment is incomplete"
            )

        for field in [
            "independent_verification",
            "publication_approved",
        ]:

            if payload[field] is not False:

                raise ValueError(
                    f"Unsafe assessment flag: {field}"
                )

        finish_reason = (
            payload["finish_reason"]
            .split(".")[-1]
            .upper()
        )

        if finish_reason != "STOP":

            raise ValueError(
                "Incomplete assessment response"
            )

        self.validate_ids(
            payload["claim_ids"],
            "assessment.claim_ids",
            minimum=1,
            nonempty=True,
        )

        source_ids = self.validate_input_sources(
            payload["sources"]
        )

        self.require_list(
            payload["assessments"],
            "assessments",
            nonempty=True,
        )

        expected_fields = (
            set(ClaimAssessment.model_fields)
            | self.METADATA_FIELDS
        )

        assessments = []

        for item in payload["assessments"]:

            self.require_exact_fields(
                item,
                expected_fields,
                "claim assessment",
            )

            self.require_text(
                item["original_text"],
                "assessment.original_text",
            )

            if item["category"] not in (
                self.CLAIM_CATEGORIES
            ):

                raise ValueError(
                    "Invalid assessment category"
                )

            if item["priority"] not in {
                "high",
                "medium",
                "low",
            }:

                raise ValueError(
                    "Invalid assessment priority"
                )

            data = {
                key: value
                for key, value in item.items()
                if key not in self.METADATA_FIELDS
            }

            assessments.append(data)

        result = BatchAssessmentResult.model_validate(
            {"assessments": assessments}
        )

        result.validate_coverage(
            set(payload["claim_ids"])
        )

        for item in result.assessments:

            referenced_ids = (
                set(item.supporting_source_ids)
                | set(item.contradicting_source_ids)
            )

            if not referenced_ids <= source_ids:

                raise ValueError(
                    "Unknown assessment source ID"
                )

            if not item.limitations:

                raise ValueError(
                    "Missing assessment limitations"
                )

            if any(
                not value.strip()
                for value in item.limitations
            ):

                raise ValueError(
                    "Empty assessment limitation"
                )

        self.validate_generation_config(
            payload["generation_config"]
        )

        self.validate_assessment_usage(
            payload["usage"]
        )

        self.validate_assessment_statistics(
            payload["statistics"],
            result,
        )

        return result

    def validate_assessment_dependency(
        self,
        payload: dict,
        assessment_input: dict,
        result: BatchAssessmentResult,
    ):

        for field in [
            "research_id",
            "batch_id",
            "topic",
        ]:

            if payload[field] != assessment_input[field]:

                raise StaleCheckpointError(
                    "Assessment dependency mismatch: "
                    f"{field}"
                )

        if (
            payload["prompt_version"]
            != ASSESSMENT_PROMPT_VERSION
        ):

            raise StaleCheckpointError(
                "Assessment prompt version mismatch"
            )

        expected_hash = (
            self.assessment_engine.calculate_hash(
                assessment_input
            )
        )

        if payload["input_sha256"] != expected_hash:

            raise StaleCheckpointError(
                "Assessment input SHA256 mismatch"
            )

        expected_ids = [
            claim["claim_id"]
            for claim in assessment_input["claims"]
        ]

        if payload["claim_ids"] != expected_ids:

            raise StaleCheckpointError(
                "Assessment claim IDs mismatch"
            )

        if self.canonical_json(
            payload["sources"]
        ) != self.canonical_json(
            assessment_input["sources"]
        ):

            raise StaleCheckpointError(
                "Assessment source records mismatch"
            )

        original_claims = {
            claim["claim_id"]: claim
            for claim in assessment_input["claims"]
        }

        for item in payload["assessments"]:

            original = original_claims.get(
                item["claim_id"]
            )

            if original is None:

                raise StaleCheckpointError(
                    "Unknown assessment claim"
                )

            for report_key, input_key in [
                ("original_text", "text"),
                ("category", "category"),
                ("priority", "priority"),
            ]:

                if item[report_key] != original[input_key]:

                    raise StaleCheckpointError(
                        "Assessment claim metadata "
                        f"mismatch: {report_key}"
                    )

        self.assessment_engine.validate_result(
            assessment_input,
            result,
        )

    def validate_assessment(
        self,
        research_id: str,
        batch_id: int,
    ) -> StageCheckpoint:

        checkpoint = self.inspector.inspect_checkpoint(
            research_id,
            PipelineStage.ASSESSMENT,
            batch_id,
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        try:

            payload = self.read_snapshot(
                checkpoint
            )

            result = self.validate_assessment_payload(
                payload
            )

            input_checkpoint = (
                self.validate_assessment_input(
                    research_id,
                    batch_id,
                )
            )

            if (
                input_checkpoint.status
                != CheckpointStatus.VALID
            ):

                return self.update_status(
                    checkpoint,
                    CheckpointStatus.PRESENT,
                    "Assessment input dependency "
                    "is not valid",
                )

            assessment_input = self.read_snapshot(
                input_checkpoint
            )

            self.validate_assessment_dependency(
                payload,
                assessment_input,
                result,
            )

            self.read_snapshot(
                input_checkpoint
            )

            self.read_snapshot(
                checkpoint
            )

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Assessment content, input SHA256, "
                "claim coverage, source references, "
                "statistics and safety checks passed",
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
