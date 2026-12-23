
from copy import deepcopy

from engines.source_quality import SourceQualityEngine

from engines.verification_mapping_validator import (
    MappingCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)


class SourceQualityCheckpointValidator(
    MappingCheckpointValidator
):

    QUALITY_FIELDS = {
        "domain",
        "domain_origin",
        "category",
        "review_priority",
        "flags",
        "content_verified",
        "destination_verified",
        "peer_review_verified",
    }

    PROFILE_FIELDS = {
        "source_count",
        "categories",
        "priorities",
        "flagged_sources",
        "independent_verification",
    }

    SUMMARY_FIELDS = {
        "method",
        "version",
        "source_count",
        "categories",
        "priorities",
        "unknown_source_count",
        "content_verified_count",
        "destination_verified_count",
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

        self.quality_engine = SourceQualityEngine()

    @staticmethod
    def require_exact_fields(
        payload,
        fields,
        name,
    ):

        if not isinstance(payload, dict):

            raise ValueError(
                f"Invalid {name}"
            )

        if set(payload) != fields:

            raise ValueError(
                f"Invalid {name} fields"
            )

    def validate_count_map(
        self,
        payload,
        name,
    ):

        if not isinstance(payload, dict):

            raise ValueError(
                f"Invalid {name}"
            )

        for key, value in payload.items():

            self.require_text(
                key,
                f"{name}.key",
            )

            self.require_integer(
                value,
                f"{name}.{key}",
                minimum=1,
            )

    def strip_quality_metadata(
        self,
        payload: dict,
    ) -> dict:

        mapped = deepcopy(payload)

        mapped.pop("source_quality", None)

        for source in mapped["sources"]:

            source.pop("quality", None)

        for item in mapped["claims"]:

            item.pop("source_profile", None)

        return mapped

    def validate_quality_payload(
        self,
        payload: dict,
    ):

        self.require_fields(
            payload,
            {
                "sources",
                "claims",
                "source_quality",
            },
        )

        self.require_list(
            payload["sources"],
            "sources",
            nonempty=True,
        )

        self.require_list(
            payload["claims"],
            "claims",
            nonempty=True,
        )

        for source in payload["sources"]:

            if not isinstance(source, dict):

                raise ValueError(
                    "Invalid quality source"
                )

            self.require_fields(
                source,
                {"quality"},
            )

            quality = source["quality"]

            self.require_exact_fields(
                quality,
                self.QUALITY_FIELDS,
                "source quality",
            )

            if not isinstance(
                quality["domain"],
                str,
            ):

                raise ValueError(
                    "Invalid source domain"
                )

            if quality["domain_origin"] not in {
                "url_hostname",
                "grounding_title",
                "unknown",
            }:

                raise ValueError(
                    "Invalid domain origin"
                )

            self.require_text(
                quality["category"],
                "quality.category",
            )

            if quality["review_priority"] not in {
                "high",
                "medium",
                "review",
            }:

                raise ValueError(
                    "Invalid review priority"
                )

            self.require_list(
                quality["flags"],
                "quality.flags",
            )

            for flag in quality["flags"]:

                self.require_text(
                    flag,
                    "quality.flag",
                )

            if len(quality["flags"]) != len(
                set(quality["flags"])
            ):

                raise ValueError(
                    "Duplicate quality flags"
                )

            for field in [
                "content_verified",
                "destination_verified",
                "peer_review_verified",
            ]:

                if quality[field] is not False:

                    raise ValueError(
                        f"Unsafe verification flag: {field}"
                    )

        for item in payload["claims"]:

            if not isinstance(item, dict):

                raise ValueError(
                    "Invalid quality claim"
                )

            self.require_fields(
                item,
                {"source_profile"},
            )

            profile = item["source_profile"]

            self.require_exact_fields(
                profile,
                self.PROFILE_FIELDS,
                "source profile",
            )

            self.require_integer(
                profile["source_count"],
                "profile.source_count",
            )

            for field in [
                "categories",
                "priorities",
            ]:

                self.validate_count_map(
                    profile[field],
                    f"profile.{field}",
                )

            self.require_list(
                profile["flagged_sources"],
                "profile.flagged_sources",
            )

            if (
                profile["independent_verification"]
                is not False
            ):

                raise ValueError(
                    "Unsafe independent verification flag"
                )

        summary = payload["source_quality"]

        self.require_exact_fields(
            summary,
            self.SUMMARY_FIELDS,
            "source quality summary",
        )

        if summary["method"] != "domain_heuristic":

            raise ValueError(
                "Invalid quality assessment method"
            )

        if summary["version"] != "1.0":

            raise ValueError(
                "Invalid quality assessment version"
            )

        for field in [
            "source_count",
            "unknown_source_count",
            "content_verified_count",
            "destination_verified_count",
        ]:

            self.require_integer(
                summary[field],
                f"summary.{field}",
            )

        for field in [
            "content_verified_count",
            "destination_verified_count",
        ]:

            if summary[field] != 0:

                raise ValueError(
                    f"Unsafe verification count: {field}"
                )

        for field in [
            "categories",
            "priorities",
        ]:

            self.validate_count_map(
                summary[field],
                f"summary.{field}",
            )

        mapped = self.strip_quality_metadata(
            payload
        )

        self.validate_mapping_payload(mapped)

        if (
            mapped["statistics"]["missing_claim_count"]
            or mapped["statistics"]["unmapped_support_count"]
        ):

            raise ValueError(
                "Unresolved mapping evidence gaps"
            )

        # Rebuild from the embedded mapping content.
        # This checks quality metadata independently
        # of the upstream checkpoint.

        rebuilt = self.quality_engine.assess_report(
            mapped
        )

        if self.canonical_json(
            rebuilt
        ) != self.canonical_json(
            payload
        ):

            raise ValueError(
                "Source quality metadata mismatch"
            )

    def validate_quality_dependency(
        self,
        payload: dict,
        mapped: dict,
    ):

        for field in [
            "research_id",
            "batch_id",
            "topic",
            "claim_ids",
        ]:

            if payload[field] != mapped[field]:

                raise StaleCheckpointError(
                    f"Quality dependency mismatch: {field}"
                )

        rebuilt = self.quality_engine.assess_report(
            deepcopy(mapped)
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
                "Source quality rebuild mismatch: "
                + ", ".join(different_fields)
            )

    def validate_source_quality(
        self,
        research_id: str,
        batch_id: int,
    ) -> StageCheckpoint:

        checkpoint = self.inspector.inspect_checkpoint(
            research_id,
            PipelineStage.SOURCE_QUALITY,
            batch_id,
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        try:

            payload = self.read_snapshot(
                checkpoint
            )

            self.validate_quality_payload(
                payload
            )

            mapping_checkpoint = self.validate_mapping(
                research_id,
                batch_id,
            )

            if (
                mapping_checkpoint.status
                != CheckpointStatus.VALID
            ):

                return self.update_status(
                    checkpoint,
                    CheckpointStatus.PRESENT,
                    "Mapping dependency is not valid",
                )

            mapped = self.read_snapshot(
                mapping_checkpoint
            )

            self.validate_quality_dependency(
                payload,
                mapped,
            )

            self.read_snapshot(
                mapping_checkpoint
            )

            self.read_snapshot(
                checkpoint
            )

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Source quality content, safety flags "
                "and deterministic rebuild checks passed",
            )

        except StaleCheckpointError as exc:

            return self.update_status(
                checkpoint,
                CheckpointStatus.STALE,
                str(exc),
            )

        except (ValueError, OSError, TypeError, KeyError) as exc:

            return self.update_status(
                checkpoint,
                CheckpointStatus.INVALID,
                str(exc),
            )

