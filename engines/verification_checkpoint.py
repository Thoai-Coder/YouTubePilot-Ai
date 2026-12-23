
import hashlib
import json
import re

from pathlib import Path

from config.settings import settings

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
    PipelineOptions,
    BATCH_STAGES,
)


class CheckpointInspector:

    DIRECTORY_MAP = {
        PipelineStage.NORMALIZATION: "normalized",
        PipelineStage.EVIDENCE: "evidence",
        PipelineStage.MAPPING: "mapped",
        PipelineStage.SOURCE_QUALITY: "quality",
        PipelineStage.ASSESSMENT_INPUT: "assessment_input",
        PipelineStage.ASSESSMENT: "assessment",
        PipelineStage.REPORT: "reports",
    }

    BATCH_PATTERN = re.compile(
        r"batch_([0-9]{3,})\.json"
    )

    def __init__(
        self,
        storage_dir: Path | None = None,
    ):

        self.storage_dir = (
            Path(storage_dir)
            if storage_dir is not None
            else settings.storage_dir
        )

        self.verification_dir = (
            self.storage_dir / "verification"
        )

    @staticmethod
    def validate_research_id(
        research_id: str,
    ):

        PipelineOptions(
            research_id=research_id
        )

    @staticmethod
    def validate_batch_id(
        stage: PipelineStage,
        batch_id: int | None,
    ):

        if stage in BATCH_STAGES:

            if (
                type(batch_id) is not int
                or batch_id <= 0
            ):

                raise ValueError(
                    "Batch stage requires a "
                    "positive integer batch_id"
                )

        elif batch_id is not None:

            raise ValueError(
                "Research-level stage cannot "
                "have batch_id"
            )

    def get_checkpoint_path(
        self,
        research_id: str,
        stage: PipelineStage,
        batch_id: int | None = None,
    ) -> Path:

        self.validate_research_id(
            research_id
        )

        stage = PipelineStage(stage)

        self.validate_batch_id(
            stage,
            batch_id,
        )

        if stage == PipelineStage.RESEARCH:

            return (
                self.storage_dir
                / "research"
                / f"{research_id}.json"
            )

        directory = (
            self.verification_dir
            / self.DIRECTORY_MAP[stage]
        )

        if stage in BATCH_STAGES:

            return (
                directory
                / research_id
                / f"batch_{batch_id:03d}.json"
            )

        return (
            directory
            / f"{research_id}.json"
        )

    @staticmethod
    def calculate_hash(
        data: bytes,
    ) -> str:

        return hashlib.sha256(
            data
        ).hexdigest()

    @staticmethod
    def reject_duplicate_keys(pairs):

        result = {}

        for key, value in pairs:

            if key in result:

                raise ValueError(
                    f"Duplicate JSON key: {key}"
                )

            result[key] = value

        return result

    @staticmethod
    def reject_nonfinite(value):

        raise ValueError(
            f"Invalid JSON constant: {value}"
        )

    @classmethod
    def decode_json(
        cls,
        data: bytes,
    ) -> dict:

        payload = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=(
                cls.reject_duplicate_keys
            ),
            parse_constant=(
                cls.reject_nonfinite
            ),
        )

        if not isinstance(payload, dict):

            raise ValueError(
                "Checkpoint must be a JSON object"
            )

        return payload

    @staticmethod
    def validate_identity(
        payload: dict,
        research_id: str,
        stage: PipelineStage,
        batch_id: int | None,
    ):

        if stage == PipelineStage.REPORT:

            payload = payload.get("report")

            if not isinstance(payload, dict):

                raise ValueError(
                    "Invalid report envelope"
                )

        if (
            payload.get("research_id")
            != research_id
        ):

            raise ValueError(
                "Checkpoint research ID mismatch"
            )

        if stage in BATCH_STAGES:

            actual_batch_id = payload.get(
                "batch_id"
            )

            if (
                type(actual_batch_id) is not int
                or actual_batch_id != batch_id
            ):

                raise ValueError(
                    "Checkpoint batch ID mismatch"
                )

    def inspect_checkpoint(
        self,
        research_id: str,
        stage: PipelineStage,
        batch_id: int | None = None,
    ) -> StageCheckpoint:

        stage = PipelineStage(stage)

        path = self.get_checkpoint_path(
            research_id,
            stage,
            batch_id,
        )

        common = {
            "stage": stage,
            "batch_id": batch_id,
            "path": str(path),
        }

        digest = None

        try:

            if path.is_symlink():

                raise ValueError(
                    "Symbolic link checkpoint "
                    "is not allowed"
                )

            if not path.exists():

                return StageCheckpoint(
                    **common,
                    status=CheckpointStatus.MISSING,
                    reason="Checkpoint does not exist",
                )

            if not path.is_file():

                raise ValueError(
                    "Checkpoint is not a regular file"
                )

            data = path.read_bytes()

            digest = self.calculate_hash(
                data
            )

            payload = self.decode_json(
                data
            )

            self.validate_identity(
                payload,
                research_id,
                stage,
                batch_id,
            )

            return StageCheckpoint(
                **common,
                status=CheckpointStatus.PRESENT,
                sha256=digest,
                reason=(
                    "JSON and identity checks passed; "
                    "content and dependencies "
                    "not yet validated"
                ),
            )

        except (
            OSError,
            ValueError,
        ) as exc:

            return StageCheckpoint(
                **common,
                status=CheckpointStatus.INVALID,
                sha256=digest,
                reason=str(exc),
            )

    def discover_batch_ids(
        self,
        research_id: str,
        stage: PipelineStage,
    ) -> list[int]:

        self.validate_research_id(
            research_id
        )

        stage = PipelineStage(stage)

        if stage not in BATCH_STAGES:

            raise ValueError(
                "Stage is not batch-based"
            )

        directory = (
            self.verification_dir
            / self.DIRECTORY_MAP[stage]
            / research_id
        )

        if not directory.exists():

            return []

        if not directory.is_dir():

            raise ValueError(
                "Batch path is not a directory"
            )

        batch_ids = []

        for path in directory.glob(
            "batch_*.json"
        ):

            match = self.BATCH_PATTERN.fullmatch(
                path.name
            )

            if match is None:

                raise ValueError(
                    f"Invalid batch filename: "
                    f"{path.name}"
                )

            batch_id = int(
                match.group(1)
            )

            if (
                batch_id <= 0
                or path.name
                != f"batch_{batch_id:03d}.json"
            ):

                raise ValueError(
                    f"Noncanonical batch filename: "
                    f"{path.name}"
                )

            batch_ids.append(batch_id)

        return sorted(batch_ids)

    def discover_all_batch_ids(
        self,
        research_id: str,
    ) -> list[int]:

        batch_ids = set()

        for stage in BATCH_STAGES:

            batch_ids.update(
                self.discover_batch_ids(
                    research_id,
                    stage,
                )
            )

        return sorted(batch_ids)

    def inspect_research(
        self,
        research_id: str,
    ) -> list[StageCheckpoint]:

        self.validate_research_id(
            research_id
        )

        checkpoints = [
            self.inspect_checkpoint(
                research_id,
                PipelineStage.RESEARCH,
            ),
            self.inspect_checkpoint(
                research_id,
                PipelineStage.NORMALIZATION,
            ),
        ]

        batch_ids = (
            self.discover_all_batch_ids(
                research_id
            )
        )

        for batch_id in batch_ids:

            for stage in [
                PipelineStage.EVIDENCE,
                PipelineStage.MAPPING,
                PipelineStage.SOURCE_QUALITY,
                PipelineStage.ASSESSMENT_INPUT,
                PipelineStage.ASSESSMENT,
            ]:

                checkpoints.append(
                    self.inspect_checkpoint(
                        research_id,
                        stage,
                        batch_id,
                    )
                )

        checkpoints.append(
            self.inspect_checkpoint(
                research_id,
                PipelineStage.REPORT,
            )
        )

        return checkpoints
