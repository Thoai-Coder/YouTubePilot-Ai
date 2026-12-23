
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class EvidenceClaim(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    id: int = Field(gt=0)

    text: str = Field(min_length=1)

    candidate_ids: list[int] = Field(
        min_length=1
    )

    source_ids: list[int] = Field(
        min_length=1
    )

    category: Literal[
        "fact",
        "statistic",
        "historical",
        "hypothesis",
        "disputed",
        "scientific",
    ]

    priority: Literal[
        "high",
        "medium",
        "low",
    ]

    search_query: str = Field(
        min_length=1
    )

    status: Literal["unverified"]

    @field_validator("candidate_ids")
    @classmethod
    def validate_candidate_ids(cls, value):

        if any(item < 1 for item in value):
            raise ValueError(
                "Invalid candidate ID"
            )

        if len(value) != len(set(value)):
            raise ValueError(
                "Duplicate candidate IDs"
            )

        return value

    @field_validator("source_ids")
    @classmethod
    def validate_source_ids(cls, value):

        if any(item < 0 for item in value):
            raise ValueError(
                "Invalid source ID"
            )

        if len(value) != len(set(value)):
            raise ValueError(
                "Duplicate source IDs"
            )

        return value


class EvidenceBatch(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    batch_id: int = Field(gt=0)

    claims: list[EvidenceClaim] = Field(
        min_length=1
    )

    @property
    def claim_ids(self) -> list[int]:

        return [
            claim.id
            for claim in self.claims
        ]
