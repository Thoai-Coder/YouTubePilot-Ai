
import json

from engines.evidence_mapping import EvidenceMapper
from engines.evidence_models import EvidenceClaim

from engines.verification_evidence_validator import (
    EvidenceCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)


class MappingCheckpointValidator(
    EvidenceCheckpointValidator
):

    STATISTIC_FIELDS = {
        "claim_count",
        "grounded_claim_count",
        "missing_claim_count",
        "original_source_count",
        "unique_source_count",
        "duplicate_source_count",
        "original_support_count",
        "mapped_support_count",
        "unmapped_support_count",
        "duplicate_support_count",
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

        self.mapper = EvidenceMapper()

    @staticmethod
    def canonical_json(payload: dict) -> str:

        return json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @classmethod
    def comparable_payload(
        cls,
        payload: dict,
    ) -> dict:

        normalized = json.loads(
            json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
            )
        )

        return {
            key: value
            for key, value in normalized.items()
            if key != "created_at"
        }

    def validate_mapping_payload(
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
                "source_id_scope",
                "offset_unit",
                "claim_ids",
                "claims",
                "sources",
                "source_id_map",
                "unmapped_supports",
                "statistics",
                "verification_status",
            },
        )

        self.validate_common(payload)

        for field in [
            "research_id",
            "topic",
            "created_at",
        ]:

            self.require_text(
                payload[field],
                field,
            )

        self.require_integer(
            payload["batch_id"],
            "batch_id",
            minimum=1,
        )

        if payload["source_id_scope"] != "mapped_batch":

            raise ValueError(
                "Invalid mapped source scope"
            )

        if payload["offset_unit"] != "unicode_codepoint":

            raise ValueError(
                "Invalid mapping offset unit"
            )

        self.validate_ids(
            payload["claim_ids"],
            "claim_ids",
            minimum=1,
            nonempty=True,
        )

        for field in [
            "claims",
            "sources",
            "unmapped_supports",
        ]:

            self.require_list(
                payload[field],
                field,
                nonempty=field != "unmapped_supports",
            )

        sources = payload["sources"]
        source_ids = []
        source_urls = []

        for source in sources:

            if not isinstance(source, dict):

                raise ValueError(
                    "Invalid mapped source"
                )

            self.require_fields(
                source,
                {"id", "title", "url"},
            )

            self.require_integer(
                source["id"],
                "source.id",
            )

            if not isinstance(source["title"], str):

                raise ValueError(
                    "Invalid source title"
                )

            self.require_text(
                source["url"],
                "source.url",
            )

            source_ids.append(source["id"])
            source_urls.append(source["url"])

        self.validate_ids(
            source_ids,
            "mapped source IDs",
            nonempty=True,
        )

        if len(source_urls) != len(set(source_urls)):

            raise ValueError(
                "Duplicate mapped source URL"
            )

        valid_source_ids = set(source_ids)

        source_map = payload["source_id_map"]

        if (
            not isinstance(source_map, dict)
            or not source_map
        ):

            raise ValueError(
                "Invalid source ID map"
            )

        for old_id, new_id in source_map.items():

            if (
                not isinstance(old_id, str)
                or not old_id.isascii()
                or not old_id.isdigit()
                or str(int(old_id)) != old_id
            ):

                raise ValueError(
                    "Invalid original source ID"
                )

            self.require_integer(
                new_id,
                "mapped source ID",
            )

            if new_id not in valid_source_ids:

                raise ValueError(
                    "Unknown mapped source ID"
                )

        if set(source_map.values()) != valid_source_ids:

            raise ValueError(
                "Incomplete source ID map"
            )

        actual_claim_ids = []
        mapped_support_count = 0
        grounded_claim_count = 0
        observed_support_indices = set()

        for item in payload["claims"]:

            if not isinstance(item, dict):

                raise ValueError(
                    "Invalid mapped claim"
                )

            self.require_fields(
                item,
                {
                    "claim",
                    "evidence_text",
                    "supports",
                    "source_ids",
                    "status",
                    "evidence_status",
                },
            )

            claim = EvidenceClaim.model_validate(
                item["claim"]
            )

            actual_claim_ids.append(claim.id)

            self.require_text(
                item["evidence_text"],
                "claim.evidence_text",
            )

            if item["status"] != "unverified":

                raise ValueError(
                    "Invalid mapped claim status"
                )

            self.validate_ids(
                item["source_ids"],
                "claim.source_ids",
            )

            self.require_list(
                item["supports"],
                "claim.supports",
            )

            inherited_sources = set()

            for support in item["supports"]:

                if not isinstance(support, dict):

                    raise ValueError(
                        "Invalid mapped support"
                    )

                self.require_fields(
                    support,
                    {
                        "original_support_index",
                        "text",
                        "source_ids",
                        "original_source_ids",
                        "start_index",
                        "end_index",
                    },
                )

                index = support["original_support_index"]

                self.require_integer(
                    index,
                    "original_support_index",
                )

                if index in observed_support_indices:

                    raise ValueError(
                        "Duplicate original support index"
                    )

                observed_support_indices.add(index)

                self.require_text(
                    support["text"],
                    "support.text",
                )

                for field in [
                    "source_ids",
                    "original_source_ids",
                ]:

                    self.validate_ids(
                        support[field],
                        field,
                        nonempty=True,
                    )

                expected_sources = set()

                for old_id in support["original_source_ids"]:

                    if str(old_id) not in source_map:

                        raise ValueError(
                            "Unknown original source reference"
                        )

                    expected_sources.add(
                        source_map[str(old_id)]
                    )

                if (
                    set(support["source_ids"])
                    != expected_sources
                ):

                    raise ValueError(
                        "Mapped support source mismatch"
                    )

                start = support["start_index"]
                end = support["end_index"]

                self.require_integer(
                    start,
                    "support.start_index",
                )

                self.require_integer(
                    end,
                    "support.end_index",
                    minimum=1,
                )

                if end <= start:

                    raise ValueError(
                        "Invalid mapped support offsets"
                    )

                inherited_sources.update(
                    support["source_ids"]
                )

                mapped_support_count += 1

            if set(item["source_ids"]) != inherited_sources:

                raise ValueError(
                    "Mapped claim source inheritance mismatch"
                )

            expected_status = (
                "grounded"
                if item["supports"]
                else "missing"
            )

            if item["evidence_status"] != expected_status:

                raise ValueError(
                    "Invalid evidence status"
                )

            if expected_status == "grounded":

                grounded_claim_count += 1

        self.validate_ids(
            actual_claim_ids,
            "mapped claim IDs",
            minimum=1,
            nonempty=True,
        )

        if actual_claim_ids != payload["claim_ids"]:

            raise ValueError(
                "Mapped claim coverage mismatch"
            )

        statistics = payload["statistics"]

        if not isinstance(statistics, dict):

            raise ValueError(
                "Invalid mapping statistics"
            )

        if set(statistics) != self.STATISTIC_FIELDS:

            raise ValueError(
                "Invalid mapping statistic fields"
            )

        for field, value in statistics.items():

            self.require_integer(
                value,
                f"statistics.{field}",
            )

        expected_counts = {
            "claim_count": len(actual_claim_ids),
            "grounded_claim_count": grounded_claim_count,
            "missing_claim_count": (
                len(actual_claim_ids)
                - grounded_claim_count
            ),
            "original_source_count": len(source_map),
            "unique_source_count": len(sources),
            "duplicate_source_count": (
                len(source_map) - len(sources)
            ),
            "mapped_support_count": mapped_support_count,
            "unmapped_support_count": len(
                payload["unmapped_supports"]
            ),
        }

        for field, expected in expected_counts.items():

            if statistics[field] != expected:

                raise ValueError(
                    f"Mapping statistic mismatch: {field}"
                )

        accounted_supports = (
            statistics["mapped_support_count"]
            + statistics["unmapped_support_count"]
            + statistics["duplicate_support_count"]
        )

        if (
            statistics["original_support_count"]
            != accounted_supports
        ):

            raise ValueError(
                "Mapping support accounting mismatch"
            )

    def validate_mapping_dependency(
        self,
        payload: dict,
        evidence: dict,
    ):

        for field in [
            "research_id",
            "batch_id",
            "topic",
            "claim_ids",
        ]:

            if payload[field] != evidence[field]:

                raise StaleCheckpointError(
                    f"Mapping dependency mismatch: {field}"
                )

        rebuilt = self.mapper.map_report(evidence)

        saved_comparable = self.comparable_payload(
            payload
        )

        rebuilt_comparable = self.comparable_payload(
            rebuilt
        )

        missing = object()

        different_fields = []

        for field in sorted(
            saved_comparable.keys()
            | rebuilt_comparable.keys()
        ):

            saved_value = saved_comparable.get(
                field,
                missing,
            )

            rebuilt_value = rebuilt_comparable.get(
                field,
                missing,
            )

            if (
                saved_value is missing
                or rebuilt_value is missing
            ):

                different_fields.append(field)
                continue

            if self.canonical_json(
                {"value": saved_value}
            ) != self.canonical_json(
                {"value": rebuilt_value}
            ):

                different_fields.append(field)

        if different_fields:

            raise StaleCheckpointError(
                "Mapping rebuild mismatch: "
                + ", ".join(different_fields)
            )

        evidence_text = evidence["evidence_text"]

        for item in payload["claims"]:

            for support in item["supports"]:

                start = support["start_index"]
                end = support["end_index"]

                if end > len(evidence_text):

                    raise ValueError(
                        "Mapped support offset out of range"
                    )

                if (
                    evidence_text[start:end]
                    != support["text"]
                ):

                    raise ValueError(
                        "Mapped support text mismatch"
                    )

        if (
            payload["statistics"]["missing_claim_count"]
            or payload["statistics"]["unmapped_support_count"]
        ):

            raise ValueError(
                "Mapping contains unresolved evidence gaps"
            )

    def validate_mapping(
        self,
        research_id: str,
        batch_id: int,
    ) -> StageCheckpoint:

        checkpoint = self.inspector.inspect_checkpoint(
            research_id,
            PipelineStage.MAPPING,
            batch_id,
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        try:

            payload = self.read_snapshot(checkpoint)

            self.validate_mapping_payload(payload)

            evidence_checkpoint = self.validate_evidence(
                research_id,
                batch_id,
            )

            if (
                evidence_checkpoint.status
                != CheckpointStatus.VALID
            ):

                return self.update_status(
                    checkpoint,
                    CheckpointStatus.PRESENT,
                    "Evidence dependency is not valid",
                )

            evidence = self.read_snapshot(
                evidence_checkpoint
            )

            self.validate_mapping_dependency(
                payload,
                evidence,
            )

            self.read_snapshot(evidence_checkpoint)
            self.read_snapshot(checkpoint)

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Mapping content and deterministic "
                "rebuild checks passed",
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
