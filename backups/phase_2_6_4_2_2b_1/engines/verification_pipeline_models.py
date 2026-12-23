
from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


PIPELINE_VERSION = "1.0"


class PipelineStage(StrEnum):

    RESEARCH = "research"
    NORMALIZATION = "normalization"
    EVIDENCE = "evidence"
    MAPPING = "mapping"
    SOURCE_QUALITY = "source_quality"
    ASSESSMENT_INPUT = "assessment_input"
    ASSESSMENT = "assessment"
    REPORT = "report"


class CheckpointStatus(StrEnum):

    MISSING = "missing"
    PRESENT = "present"
    VALID = "valid"
    INVALID = "invalid"
    STALE = "stale"


class ExecutionAction(StrEnum):

    REUSE = "reuse"
    EXECUTE = "execute"
    BLOCKED = "blocked"


BATCH_STAGES = frozenset({
    PipelineStage.EVIDENCE,
    PipelineStage.MAPPING,
    PipelineStage.SOURCE_QUALITY,
    PipelineStage.ASSESSMENT_INPUT,
    PipelineStage.ASSESSMENT,
})


API_STAGES = frozenset({
    PipelineStage.NORMALIZATION,
    PipelineStage.EVIDENCE,
    PipelineStage.ASSESSMENT,
})


class PipelineBaseModel(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class PipelineOptions(PipelineBaseModel):

    research_id: str = Field(
        pattern=r"^[a-f0-9]{32}$",
        strict=True,
    )

    dry_run: bool = Field(
        default=False,
        strict=True,
    )

    allow_api: bool = Field(
        default=False,
        strict=True,
    )


class StageCheckpoint(PipelineBaseModel):

    stage: PipelineStage

    batch_id: int | None = Field(
        default=None,
        gt=0,
        strict=True,
    )

    path: str = Field(
        min_length=1,
    )

    status: CheckpointStatus

    reason: str = Field(
        default="",
    )

    sha256: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    @model_validator(mode="after")
    def validate_checkpoint(self):

        if self.stage in BATCH_STAGES:

            if self.batch_id is None:

                raise ValueError(
                    "Batch stage requires batch_id"
                )

        elif self.batch_id is not None:

            raise ValueError(
                "Research-level stage cannot "
                "have batch_id"
            )

        if (
            self.status == CheckpointStatus.VALID
            and self.sha256 is None
        ):

            raise ValueError(
                "Valid checkpoint requires SHA256"
            )

        if (
            self.status == CheckpointStatus.MISSING
            and self.sha256 is not None
        ):

            raise ValueError(
                "Missing checkpoint cannot "
                "have SHA256"
            )

        return self

    @property
    def key(self) -> str:

        if self.batch_id is None:

            return self.stage.value

        return (
            f"{self.stage.value}:"
            f"{self.batch_id:03d}"
        )

    @property
    def requires_api(self) -> bool:

        return self.stage in API_STAGES


class PlannedStage(PipelineBaseModel):

    checkpoint: StageCheckpoint

    action: ExecutionAction

    reason: str = Field(
        min_length=1,
    )

    @model_validator(mode="after")
    def validate_action(self):

        status = self.checkpoint.status

        if self.action == ExecutionAction.REUSE:

            if status != CheckpointStatus.VALID:

                raise ValueError(
                    "Only valid checkpoints "
                    "can be reused"
                )

        if self.action == ExecutionAction.EXECUTE:

            if status != CheckpointStatus.MISSING:

                raise ValueError(
                    "Only missing checkpoints "
                    "can be executed"
                )

            if (
                self.checkpoint.stage
                == PipelineStage.RESEARCH
            ):

                raise ValueError(
                    "Research must exist before "
                    "verification"
                )

        return self

    @property
    def requires_api(self) -> bool:

        return (
            self.action == ExecutionAction.EXECUTE
            and self.checkpoint.requires_api
        )


class PipelinePlan(PipelineBaseModel):

    options: PipelineOptions

    stages: list[PlannedStage] = Field(
        min_length=1,
    )

    @model_validator(mode="after")
    def validate_plan(self):

        keys = [
            item.checkpoint.key
            for item in self.stages
        ]

        if len(keys) != len(set(keys)):

            raise ValueError(
                "Duplicate pipeline stage"
            )

        if not self.options.allow_api:

            if any(
                item.requires_api
                for item in self.stages
            ):

                raise ValueError(
                    "API execution is not allowed"
                )

        return self

    @property
    def blocked(self) -> bool:

        return any(
            item.action == ExecutionAction.BLOCKED
            for item in self.stages
        )

    @property
    def api_stage_count(self) -> int:

        return sum(
            item.requires_api
            for item in self.stages
        )

    @property
    def executable(self) -> bool:

        return (
            not self.blocked
            and not self.options.dry_run
        )

    @property
    def statistics(self) -> dict:

        return {
            "total": len(self.stages),

            "reuse": sum(
                item.action == ExecutionAction.REUSE
                for item in self.stages
            ),

            "execute": sum(
                item.action == ExecutionAction.EXECUTE
                for item in self.stages
            ),

            "blocked": sum(
                item.action == ExecutionAction.BLOCKED
                for item in self.stages
            ),

            "api_stages": self.api_stage_count,

            "dry_run": self.options.dry_run,

            "allow_api": self.options.allow_api,

            "executable": self.executable,
        }
