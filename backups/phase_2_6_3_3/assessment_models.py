from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


AssessmentStatus = Literal[
    "supported",
    "partially_supported",
    "disputed",
    "unsupported",
    "contradicted",
    "unverified",
]


AssessmentConfidence = Literal[
    "high",
    "medium",
    "low",
]


ScriptAction = Literal[
    "include",
    "qualify",
    "exclude",
    "review",
]


class ClaimAssessment(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    claim_id: int = Field(gt=0)

    status: AssessmentStatus

    confidence: AssessmentConfidence

    explanation: str = Field(min_length=1)

    corrected_text: str | None = Field(
        default=None,
        min_length=1,
    )

    supporting_source_ids: list[int] = Field(
        default_factory=list
    )

    contradicting_source_ids: list[int] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(
        default_factory=list
    )

    script_action: ScriptAction

    @field_validator(
        "supporting_source_ids",
        "contradicting_source_ids",
    )
    @classmethod
    def validate_source_ids(cls, value):

        if any(item < 0 for item in value):
            raise ValueError("Invalid source ID")

        if len(value) != len(set(value)):
            raise ValueError("Duplicate source IDs")

        return value

    @model_validator(mode="after")
    def validate_assessment(self):

        if self.status in {
            "supported",
            "partially_supported",
        } and not self.supporting_source_ids:

            raise ValueError(
                "Supporting sources required"
            )

        if self.status == "contradicted":

            if not self.contradicting_source_ids:
                raise ValueError(
                    "Contradicting sources required"
                )

        if self.status == "disputed":

            if not self.supporting_source_ids:
                raise ValueError(
                    "Supporting sources required"
                )

            if not self.contradicting_source_ids:
                raise ValueError(
                    "Contradicting sources required"
                )

        if self.script_action == "include":

            if self.status != "supported":
                raise ValueError(
                    "Only supported claims "
                    "can be included directly"
                )

            if self.confidence == "low":
                raise ValueError(
                    "Low confidence claim "
                    "requires review"
                )

        if self.script_action == "qualify":

            if self.status not in {
                "supported",
                "partially_supported",
                "disputed",
            }:
                raise ValueError(
                    "Invalid status for qualification"
                )

            if not self.corrected_text:
                raise ValueError(
                    "Qualified text required"
                )

        if self.status in {
            "unsupported",
            "contradicted",
            "unverified",
        }:

            if self.script_action not in {
                "exclude",
                "review",
            }:
                raise ValueError(
                    "Unsafe script action"
                )

        return self


class BatchAssessmentResult(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    assessments: list[ClaimAssessment] = Field(
        min_length=1
    )

    def validate_coverage(
        self,
        expected_claim_ids: set[int],
    ) -> None:

        actual_ids = [
            item.claim_id
            for item in self.assessments
        ]

        if len(actual_ids) != len(set(actual_ids)):
            raise ValueError(
                "Duplicate assessment claim IDs"
            )

        missing = expected_claim_ids - set(actual_ids)

        unknown = set(actual_ids) - expected_claim_ids

        if missing:
            raise ValueError(
                f"Missing claim IDs: {sorted(missing)}"
            )

        if unknown:
            raise ValueError(
                f"Unknown claim IDs: {sorted(unknown)}"
            )

    def validate_source_references(
        self,
        allowed_sources: dict[int, set[int]],
    ) -> None:

        self.validate_coverage(
            set(allowed_sources)
        )

        for assessment in self.assessments:

            valid_ids = allowed_sources[
                assessment.claim_id
            ]

            referenced_ids = set(
                assessment.supporting_source_ids
                + assessment.contradicting_source_ids
            )

            invalid = referenced_ids - valid_ids

            if invalid:
                raise ValueError(
                    f"Claim {assessment.claim_id}: "
                    f"invalid source IDs "
                    f"{sorted(invalid)}"
                )
