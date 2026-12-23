
import re

from config.settings import settings

from engines.evidence import EvidenceEngine
from engines.evidence_models import EvidenceClaim

from engines.verification_checkpoint_validator import (
    CheckpointValidator,
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)


class EvidenceCheckpointValidator(CheckpointValidator):

    CLAIM_PATTERN = re.compile(
        r"^##[ \t]+CLAIM_ID:[ \t]*(\d+)[ \t]*$",
        re.MULTILINE,
    )

    def __init__(
        self,
        inspector=None,
        batch_size: int | None = None,
    ):

        super().__init__(inspector=inspector)

        self.batch_size = (
            settings.evidence_batch_size
            if batch_size is None
            else batch_size
        )

        if (
            type(self.batch_size) is not int
            or not 1 <= self.batch_size <= 10
        ):

            raise ValueError(
                "Invalid evidence batch size"
            )

        self.evidence_engine = EvidenceEngine()

    def build_expected_batches(
        self,
        normalized: dict,
    ):

        claims = [
            EvidenceClaim.model_validate(item)
            for item in normalized["claims"]
        ]

        return self.evidence_engine.create_batches(
            claims=claims,
            batch_size=self.batch_size,
        )

    def validate_evidence_payload(
        self,
        payload: dict,
    ):

        self.require_fields(
            payload,
            {
                "schema_version",
                "research_id",
                "batch_id",
                "topic",
                "created_at",
                "provider",
                "model",
                "claim_ids",
                "claims",
                "evidence_text",
                "search_queries",
                "sources",
                "supports",
                "usage",
                "statistics",
                "finish_reason",
                "verification_status",
            },
        )

        self.validate_common(payload)

        self.require_integer(
            payload["batch_id"],
            "batch_id",
            minimum=1,
        )

        for field in [
            "research_id",
            "topic",
            "created_at",
            "provider",
            "model",
            "evidence_text",
            "finish_reason",
        ]:

            self.require_text(
                payload[field],
                field,
            )

        finish_reason = (
            payload["finish_reason"]
            .split(".")[-1]
            .upper()
        )

        if finish_reason != "STOP":

            raise ValueError(
                "Evidence generation did not finish normally"
            )

        self.validate_ids(
            payload["claim_ids"],
            "claim_ids",
            minimum=1,
            nonempty=True,
        )

        self.require_list(
            payload["claims"],
            "claims",
            nonempty=True,
        )

        claims = [
            EvidenceClaim.model_validate(item)
            for item in payload["claims"]
        ]

        actual_ids = [
            claim.id for claim in claims
        ]

        self.validate_ids(
            actual_ids,
            "claims.id",
            minimum=1,
            nonempty=True,
        )

        if actual_ids != payload["claim_ids"]:

            raise ValueError(
                "Evidence claim ID mismatch"
            )

        heading_ids = [
            int(value)
            for value in self.CLAIM_PATTERN.findall(
                payload["evidence_text"]
            )
        ]

        self.validate_ids(
            heading_ids,
            "evidence headings",
            minimum=1,
            nonempty=True,
        )

        if set(heading_ids) != set(actual_ids):

            raise ValueError(
                "Evidence heading coverage mismatch"
            )

        # Reuse existing grounding validation.
        # This is an in-memory adapter, not a new
        # research checkpoint.

        grounding_payload = {
            "schema_version": "1.0",
            "research_id": payload["research_id"],
            "created_at": payload["created_at"],
            "topic": payload["topic"],
            "language": "vi-VN",
            "target_duration": 1,
            "provider": payload["provider"],
            "model": payload["model"],
            "research_text": payload["evidence_text"],
            "search_queries": payload["search_queries"],
            "sources": payload["sources"],
            "supports": payload["supports"],
            "usage": payload["usage"],
            "verification_status": "pending",
        }

        for field in [
            "sources",
            "supports",
            "search_queries",
        ]:

            self.require_list(
                payload[field],
                field,
                nonempty=field != "search_queries",
            )

        grounding_payload["statistics"] = {
            "source_count": len(payload["sources"]),
            "support_count": len(payload["supports"]),
            "query_count": len(payload["search_queries"]),
        }

        self.validate_counts(
            payload["statistics"],
            {
                "claim_count": len(claims),
                **grounding_payload["statistics"],
            },
            "evidence.statistics",
        )

        self.validate_research_payload(
            grounding_payload
        )

        return claims

    def validate_batch_dependency(
        self,
        payload: dict,
        normalized: dict,
        expected_batch,
    ):

        if (
            payload["research_id"]
            != normalized["research_id"]
        ):

            raise StaleCheckpointError(
                "Evidence research identity mismatch"
            )

        if payload["topic"] != normalized["topic"]:

            raise StaleCheckpointError(
                "Evidence topic mismatch"
            )

        if (
            payload["batch_id"]
            != expected_batch.batch_id
        ):

            raise StaleCheckpointError(
                "Evidence batch identity mismatch"
            )

        if (
            payload["claim_ids"]
            != expected_batch.claim_ids
        ):

            raise StaleCheckpointError(
                "Evidence batch membership mismatch"
            )

        expected_claims = [
            claim.model_dump(mode="json")
            for claim in expected_batch.claims
        ]

        if payload["claims"] != expected_claims:

            raise StaleCheckpointError(
                "Evidence claim content mismatch"
            )

    def validate_evidence(
        self,
        research_id: str,
        batch_id: int,
    ) -> StageCheckpoint:

        checkpoint = (
            self.inspector.inspect_checkpoint(
                research_id,
                PipelineStage.EVIDENCE,
                batch_id,
            )
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        try:

            payload = self.read_snapshot(
                checkpoint
            )

            self.validate_evidence_payload(
                payload
            )

            normalized_checkpoint = (
                self.validate_normalization(
                    research_id
                )
            )

            if (
                normalized_checkpoint.status
                != CheckpointStatus.VALID
            ):

                return self.update_status(
                    checkpoint,
                    CheckpointStatus.PRESENT,
                    "Normalization dependency is not valid",
                )

            normalized = self.read_snapshot(
                normalized_checkpoint
            )

            batches = self.build_expected_batches(
                normalized
            )

            batch_map = {
                batch.batch_id: batch
                for batch in batches
            }

            if batch_id not in batch_map:

                raise StaleCheckpointError(
                    "Evidence batch is not in current plan"
                )

            self.validate_batch_dependency(
                payload,
                normalized,
                batch_map[batch_id],
            )

            self.read_snapshot(
                normalized_checkpoint
            )

            self.read_snapshot(checkpoint)

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Evidence content and current batch "
                "dependency checks passed",
            )

        except StaleCheckpointError as exc:

            return self.update_status(
                checkpoint,
                CheckpointStatus.STALE,
                str(exc),
            )

        except (ValueError, OSError) as exc:

            return self.update_status(
                checkpoint,
                CheckpointStatus.INVALID,
                str(exc),
            )
