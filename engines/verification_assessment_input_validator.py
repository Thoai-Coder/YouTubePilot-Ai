
from copy import deepcopy

from engines.assessment_input import (
    AssessmentInputBuilder,
)

from engines.verification_source_quality_validator import (
    SourceQualityCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)


class AssessmentInputCheckpointValidator(
    SourceQualityCheckpointValidator
):

    INPUT_FIELDS = {
        "schema_version",
        "research_id",
        "batch_id",
        "topic",
        "source_id_scope",
        "independent_verification",
        "evidence_origin",
        "claims",
        "sources",
    }

    CLAIM_FIELDS = {
        "claim_id",
        "text",
        "category",
        "priority",
        "status",
        "evidence_status",
        "evidence_text",
        "source_ids",
        "supports",
    }

    SOURCE_FIELDS = {
        "id",
        "title",
        "domain",
        "domain_origin",
        "category",
        "review_priority",
        "flags",
        "content_verified",
        "destination_verified",
        "peer_review_verified",
    }

    SUPPORT_FIELDS = {
        "text",
        "source_ids",
    }

    CLAIM_CATEGORIES = {
        "fact",
        "statistic",
        "historical",
        "hypothesis",
        "disputed",
        "scientific",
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

        self.assessment_input_builder = (
            AssessmentInputBuilder()
        )

    def validate_input_sources(
        self,
        sources: list,
    ) -> set[int]:

        self.require_list(
            sources,
            "sources",
            nonempty=True,
        )

        source_ids = set()

        for source in sources:

            self.require_exact_fields(
                source,
                self.SOURCE_FIELDS,
                "compact source",
            )

            source_id = source["id"]

            self.require_integer(
                source_id,
                "source.id",
            )

            if source_id in source_ids:

                raise ValueError(
                    "Duplicate compact source ID"
                )

            source_ids.add(source_id)

            for field in ["title", "domain"]:

                if not isinstance(
                    source[field],
                    str,
                ):

                    raise ValueError(
                        f"Invalid source.{field}"
                    )

            if source["domain_origin"] not in {
                "url_hostname",
                "grounding_title",
                "unknown",
            }:

                raise ValueError(
                    "Invalid domain origin"
                )

            self.require_text(
                source["category"],
                "source.category",
            )

            if source["review_priority"] not in {
                "high",
                "medium",
                "review",
            }:

                raise ValueError(
                    "Invalid review priority"
                )

            self.require_list(
                source["flags"],
                "source.flags",
            )

            for flag in source["flags"]:

                self.require_text(
                    flag,
                    "source.flag",
                )

            if len(source["flags"]) != len(
                set(source["flags"])
            ):

                raise ValueError(
                    "Duplicate source flags"
                )

            for field in [
                "content_verified",
                "destination_verified",
                "peer_review_verified",
            ]:

                if source[field] is not False:

                    raise ValueError(
                        f"Unsafe source flag: {field}"
                    )

        return source_ids

    def validate_input_claims(
        self,
        claims: list,
        source_ids: set[int],
    ):

        self.require_list(
            claims,
            "claims",
            nonempty=True,
        )

        claim_ids = set()
        used_sources = set()

        for claim in claims:

            self.require_exact_fields(
                claim,
                self.CLAIM_FIELDS,
                "compact claim",
            )

            claim_id = claim["claim_id"]

            self.require_integer(
                claim_id,
                "claim.claim_id",
                minimum=1,
            )

            if claim_id in claim_ids:

                raise ValueError(
                    "Duplicate compact claim ID"
                )

            claim_ids.add(claim_id)

            for field in [
                "text",
                "evidence_text",
            ]:

                self.require_text(
                    claim[field],
                    f"claim.{field}",
                )

            if claim["category"] not in (
                self.CLAIM_CATEGORIES
            ):

                raise ValueError(
                    "Invalid claim category"
                )

            if claim["priority"] not in {
                "high",
                "medium",
                "low",
            }:

                raise ValueError(
                    "Invalid claim priority"
                )

            if claim["status"] != "unverified":

                raise ValueError(
                    "Invalid claim status"
                )

            if claim["evidence_status"] != "grounded":

                raise ValueError(
                    "Invalid evidence status"
                )

            self.require_list(
                claim["source_ids"],
                "claim.source_ids",
                nonempty=True,
            )

            self.validate_ids(
                claim["source_ids"],
                "claim.source_ids",
                minimum=0,
                nonempty=True,
            )

            claim_sources = set(
                claim["source_ids"]
            )

            if not claim_sources <= source_ids:

                raise ValueError(
                    "Unknown claim source reference"
                )

            self.require_list(
                claim["supports"],
                "claim.supports",
                nonempty=True,
            )

            support_sources = set()

            for support in claim["supports"]:

                self.require_exact_fields(
                    support,
                    self.SUPPORT_FIELDS,
                    "compact support",
                )

                self.require_text(
                    support["text"],
                    "support.text",
                )

                self.require_list(
                    support["source_ids"],
                    "support.source_ids",
                    nonempty=True,
                )

                self.validate_ids(
                    support["source_ids"],
                    "support.source_ids",
                    minimum=0,
                    nonempty=True,
                )

                refs = set(
                    support["source_ids"]
                )

                if not refs <= claim_sources:

                    raise ValueError(
                        "Support source outside claim scope"
                    )

                support_sources.update(refs)

            if support_sources != claim_sources:

                raise ValueError(
                    "Incomplete support source coverage"
                )

            used_sources.update(
                claim_sources
            )

        if used_sources != source_ids:

            raise ValueError(
                "Unused compact source records"
            )

    def validate_assessment_input_payload(
        self,
        payload: dict,
    ):

        self.require_exact_fields(
            payload,
            self.INPUT_FIELDS,
            "assessment input",
        )

        if payload["schema_version"] != "1.0":

            raise ValueError(
                "Invalid assessment input schema version"
            )

        self.inspector.validate_research_id(
            payload["research_id"]
        )

        self.require_integer(
            payload["batch_id"],
            "batch_id",
            minimum=1,
        )

        self.require_text(
            payload["topic"],
            "topic",
        )

        if payload["source_id_scope"] != "batch":

            raise ValueError(
                "Invalid source ID scope"
            )

        if (
            payload["evidence_origin"]
            != "llm_grounded_summary"
        ):

            raise ValueError(
                "Invalid evidence origin"
            )

        if (
            payload["independent_verification"]
            is not False
        ):

            raise ValueError(
                "Unsafe independent verification flag"
            )

        source_ids = self.validate_input_sources(
            payload["sources"]
        )

        self.validate_input_claims(
            payload["claims"],
            source_ids,
        )

    def validate_assessment_input_dependency(
        self,
        payload: dict,
        quality: dict,
    ):

        for field in [
            "research_id",
            "batch_id",
            "topic",
        ]:

            if payload[field] != quality[field]:

                raise StaleCheckpointError(
                    f"Assessment input dependency mismatch: "
                    f"{field}"
                )

        rebuilt = (
            self.assessment_input_builder.build_payload(
                deepcopy(quality)
            )
        )

        different_fields = []

        for field in sorted(
            payload.keys() | rebuilt.keys()
        ):

            if (
                field not in payload
                or field not in rebuilt
                or self.canonical_json(
                    payload[field]
                ) != self.canonical_json(
                    rebuilt[field]
                )
            ):

                different_fields.append(field)

        if different_fields:

            raise StaleCheckpointError(
                "Assessment input rebuild mismatch: "
                + ", ".join(different_fields)
            )

    def validate_assessment_input(
        self,
        research_id: str,
        batch_id: int,
    ) -> StageCheckpoint:

        checkpoint = self.inspector.inspect_checkpoint(
            research_id,
            PipelineStage.ASSESSMENT_INPUT,
            batch_id,
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        try:

            payload = self.read_snapshot(
                checkpoint
            )

            self.validate_assessment_input_payload(
                payload
            )

            quality_checkpoint = (
                self.validate_source_quality(
                    research_id,
                    batch_id,
                )
            )

            if (
                quality_checkpoint.status
                != CheckpointStatus.VALID
            ):

                return self.update_status(
                    checkpoint,
                    CheckpointStatus.PRESENT,
                    "Source quality dependency is not valid",
                )

            quality = self.read_snapshot(
                quality_checkpoint
            )

            self.validate_assessment_input_dependency(
                payload,
                quality,
            )

            self.read_snapshot(
                quality_checkpoint
            )

            self.read_snapshot(
                checkpoint
            )

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Assessment input content, safety flags, "
                "source references and deterministic "
                "rebuild checks passed",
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
