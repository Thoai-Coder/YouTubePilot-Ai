
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from engines.verification import VerificationEngine

from engines.verification_models import (
    ClaimNormalizationResult,
)

from engines.evidence_models import (
    EvidenceClaim,
)

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)


class StaleCheckpointError(ValueError):

    pass


class CheckpointValidator:

    def __init__(
        self,
        inspector: CheckpointInspector | None = None,
    ):

        self.inspector = (
            inspector
            if inspector is not None
            else CheckpointInspector()
        )

        self.verification_engine = (
            VerificationEngine()
        )

    @staticmethod
    def require_fields(
        payload: dict,
        fields: set[str],
    ):

        missing = fields - payload.keys()

        if missing:

            raise ValueError(
                f"Missing fields: {sorted(missing)}"
            )

    @staticmethod
    def require_text(
        value,
        field: str,
    ):

        if (
            not isinstance(value, str)
            or not value.strip()
        ):

            raise ValueError(
                f"Invalid text field: {field}"
            )

    @staticmethod
    def require_integer(
        value,
        field: str,
        minimum: int = 0,
    ):

        if (
            type(value) is not int
            or value < minimum
        ):

            raise ValueError(
                f"Invalid integer field: {field}"
            )

    @staticmethod
    def require_list(
        value,
        field: str,
        nonempty: bool = False,
    ):

        if not isinstance(value, list):

            raise ValueError(
                f"Invalid list field: {field}"
            )

        if nonempty and not value:

            raise ValueError(
                f"Empty list field: {field}"
            )

    @classmethod
    def validate_ids(
        cls,
        values,
        field: str,
        minimum: int = 0,
        nonempty: bool = False,
    ):

        cls.require_list(
            values,
            field,
            nonempty=nonempty,
        )

        for value in values:

            cls.require_integer(
                value,
                field,
                minimum,
            )

        if len(values) != len(set(values)):

            raise ValueError(
                f"Duplicate IDs: {field}"
            )

    @staticmethod
    def validate_counts(
        actual,
        expected: dict,
        field: str,
    ):

        if not isinstance(actual, dict):

            raise ValueError(
                f"Invalid counts: {field}"
            )

        if any(
            type(value) is not int
            or value < 0
            for value in actual.values()
        ):

            raise ValueError(
                f"Invalid counts: {field}"
            )

        if actual != expected:

            raise ValueError(
                f"Count mismatch: {field}"
            )

    @staticmethod
    def validate_common(payload: dict):

        if payload.get("schema_version") != "1.0":

            raise ValueError(
                "Unsupported schema version"
            )

        if payload.get(
            "verification_status"
        ) != "pending":

            raise ValueError(
                "Invalid verification status"
            )

    def read_snapshot(
        self,
        checkpoint: StageCheckpoint,
    ) -> dict:

        path = Path(checkpoint.path)

        data = path.read_bytes()

        actual_hash = (
            self.inspector.calculate_hash(data)
        )

        if actual_hash != checkpoint.sha256:

            raise StaleCheckpointError(
                "Checkpoint changed during validation"
            )

        return self.inspector.decode_json(data)

    @staticmethod
    def update_status(
        checkpoint: StageCheckpoint,
        status: CheckpointStatus,
        reason: str,
    ) -> StageCheckpoint:

        data = checkpoint.model_dump()

        data.update({
            "status": status,
            "reason": reason,
        })

        return StageCheckpoint.model_validate(
            data
        )

    def validate_research_payload(
        self,
        payload: dict,
    ):

        self.require_fields(
            payload,
            {
                "schema_version",
                "research_id",
                "created_at",
                "topic",
                "language",
                "target_duration",
                "provider",
                "model",
                "research_text",
                "search_queries",
                "sources",
                "supports",
                "usage",
                "statistics",
                "verification_status",
            },
        )

        self.validate_common(payload)

        for field in [
            "research_id",
            "created_at",
            "topic",
            "language",
            "provider",
            "model",
            "research_text",
        ]:

            self.require_text(
                payload[field],
                field,
            )

        self.require_integer(
            payload["target_duration"],
            "target_duration",
            minimum=1,
        )

        sources = payload["sources"]
        supports = payload["supports"]
        queries = payload["search_queries"]

        self.require_list(
            sources,
            "sources",
            nonempty=True,
        )

        self.require_list(
            supports,
            "supports",
            nonempty=True,
        )

        self.require_list(
            queries,
            "search_queries",
        )

        for query in queries:

            self.require_text(
                query,
                "search_query",
            )

        source_ids = []

        for source in sources:

            if not isinstance(source, dict):

                raise ValueError(
                    "Invalid research source"
                )

            self.require_fields(
                source,
                {"id", "title", "url"},
            )

            self.require_integer(
                source["id"],
                "source.id",
            )

            if not isinstance(
                source["title"], str
            ):

                raise ValueError(
                    "Invalid source title"
                )

            self.require_text(
                source["url"],
                "source.url",
            )

            url = urlsplit(source["url"])

            if (
                url.scheme not in {"http", "https"}
                or not url.hostname
            ):

                raise ValueError(
                    "Invalid source URL"
                )

            source_ids.append(source["id"])

        self.validate_ids(
            source_ids,
            "sources",
            nonempty=True,
        )

        valid_source_ids = set(source_ids)

        for support in supports:

            if not isinstance(support, dict):

                raise ValueError(
                    "Invalid research support"
                )

            self.require_fields(
                support,
                {"text", "source_ids"},
            )

            if not isinstance(
                support["text"], str
            ):

                raise ValueError(
                    "Invalid support text"
                )

            self.validate_ids(
                support["source_ids"],
                "support.source_ids",
            )

            if not set(
                support["source_ids"]
            ).issubset(valid_source_ids):

                raise ValueError(
                    "Unknown research source reference"
                )

            start = support.get("start_index")
            end = support.get("end_index")

            for name, value in [
                ("start_index", start),
                ("end_index", end),
            ]:

                if value is not None:

                    self.require_integer(
                        value,
                        name,
                    )

            if (
                start is not None
                and end is not None
                and end < start
            ):

                raise ValueError(
                    "Invalid support offset order"
                )

        self.validate_counts(
            payload["statistics"],
            {
                "source_count": len(sources),
                "support_count": len(supports),
                "query_count": len(queries),
            },
            "research.statistics",
        )

        usage = payload["usage"]

        if not isinstance(usage, dict):

            raise ValueError(
                "Invalid research usage"
            )

        for field in [
            "input_tokens",
            "output_tokens",
            "thinking_tokens",
            "total_tokens",
        ]:

            self.require_integer(
                usage.get(field),
                f"usage.{field}",
            )

        candidates = (
            self.verification_engine.extract_claims(
                payload
            )
        )

        return candidates

    def validate_normalization_payload(
        self,
        payload: dict,
        research: dict,
        candidates: list,
    ):

        self.require_fields(
            payload,
            {
                "schema_version",
                "research_id",
                "topic",
                "created_at",
                "research_path",
                "candidate_count",
                "normalized_count",
                "discarded_count",
                "discarded_candidate_ids",
                "categories",
                "priorities",
                "claims",
                "verification_status",
            },
        )

        self.validate_common(payload)

        for field in [
            "topic",
            "created_at",
            "research_path",
        ]:

            self.require_text(
                payload[field],
                field,
            )

        for field in [
            "candidate_count",
            "normalized_count",
            "discarded_count",
        ]:

            self.require_integer(
                payload[field],
                field,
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

        self.validate_ids(
            [claim.id for claim in claims],
            "claim IDs",
            minimum=1,
            nonempty=True,
        )

        self.validate_ids(
            payload["discarded_candidate_ids"],
            "discarded_candidate_ids",
            minimum=1,
        )

        if payload["normalized_count"] != len(claims):

            raise ValueError(
                "Normalized count mismatch"
            )

        if payload["discarded_count"] != len(
            payload["discarded_candidate_ids"]
        ):

            raise ValueError(
                "Discarded count mismatch"
            )

        self.validate_counts(
            payload["categories"],
            dict(Counter(
                claim.category
                for claim in claims
            )),
            "normalization.categories",
        )

        self.validate_counts(
            payload["priorities"],
            dict(Counter(
                claim.priority
                for claim in claims
            )),
            "normalization.priorities",
        )

        result = ClaimNormalizationResult(
            claims=[
                claim.model_dump(
                    exclude={
                        "id",
                        "source_ids",
                        "status",
                    }
                )
                for claim in claims
            ],
            discarded_candidate_ids=(
                payload["discarded_candidate_ids"]
            ),
        )

        candidate_map = {
            item.id: item
            for item in candidates
        }

        if (
            payload["research_id"]
            != research["research_id"]
        ):

            raise StaleCheckpointError(
                "Research identity mismatch"
            )

        if payload["topic"] != research["topic"]:

            raise StaleCheckpointError(
                "Research topic mismatch"
            )

        if payload["candidate_count"] != len(
            candidates
        ):

            raise StaleCheckpointError(
                "Research candidate count mismatch"
            )

        try:

            result.validate_coverage(
                set(candidate_map)
            )

        except ValueError as exc:

            raise StaleCheckpointError(
                f"Candidate coverage mismatch: {exc}"
            ) from exc

        for claim in claims:

            expected_sources = {
                source_id
                for candidate_id in claim.candidate_ids
                for source_id in
                candidate_map[candidate_id].source_ids
            }

            if set(claim.source_ids) != expected_sources:

                raise StaleCheckpointError(
                    f"Source inheritance mismatch "
                    f"for claim {claim.id}"
                )

        return claims

    def validate_research(
        self,
        research_id: str,
    ) -> StageCheckpoint:

        checkpoint = (
            self.inspector.inspect_checkpoint(
                research_id,
                PipelineStage.RESEARCH,
            )
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        try:

            payload = self.read_snapshot(checkpoint)

            self.validate_research_payload(
                payload
            )

            self.read_snapshot(checkpoint)

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Research content validation passed",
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

    def validate_normalization(
        self,
        research_id: str,
    ) -> StageCheckpoint:

        checkpoint = (
            self.inspector.inspect_checkpoint(
                research_id,
                PipelineStage.NORMALIZATION,
            )
        )

        if checkpoint.status != CheckpointStatus.PRESENT:

            return checkpoint

        research_checkpoint = (
            self.validate_research(research_id)
        )

        if (
            research_checkpoint.status
            != CheckpointStatus.VALID
        ):

            return self.update_status(
                checkpoint,
                CheckpointStatus.PRESENT,
                "Research dependency is not valid",
            )

        try:

            research = self.read_snapshot(
                research_checkpoint
            )

            candidates = (
                self.validate_research_payload(
                    research
                )
            )

            payload = self.read_snapshot(
                checkpoint
            )

            self.validate_normalization_payload(
                payload,
                research,
                candidates,
            )

            self.read_snapshot(
                research_checkpoint
            )

            self.read_snapshot(checkpoint)

            return self.update_status(
                checkpoint,
                CheckpointStatus.VALID,
                "Normalization structure and "
                "dependency checks passed; "
                "historical research hash unavailable",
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
