
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class NormalizedClaim(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    text: str = Field(min_length=1)

    candidate_ids: list[int] = Field(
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

    search_query: str = Field(min_length=1)

    @field_validator("candidate_ids")
    @classmethod
    def validate_candidate_ids(
        cls,
        value: list[int],
    ) -> list[int]:

        if any(item < 1 for item in value):
            raise ValueError(
                "Candidate IDs must be positive"
            )

        if len(value) != len(set(value)):
            raise ValueError(
                "Duplicate candidate IDs"
            )

        return value


class ClaimNormalizationResult(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    claims: list[NormalizedClaim] = Field(
        min_length=1
    )

    discarded_candidate_ids: list[int] = Field(
        default_factory=list
    )

    def validate_coverage(
        self,
        expected_ids: set[int],
    ) -> None:

        used_ids = {
            candidate_id
            for claim in self.claims
            for candidate_id in claim.candidate_ids
        }

        discarded_ids = set(
            self.discarded_candidate_ids
        )

        if len(discarded_ids) != len(
            self.discarded_candidate_ids
        ):
            raise ValueError(
                "Duplicate discarded candidate IDs"
            )

        if used_ids & discarded_ids:
            raise ValueError(
                "Candidate both used and discarded"
            )

        actual_ids = used_ids | discarded_ids

        unknown = actual_ids - expected_ids
        missing = expected_ids - actual_ids

        if unknown:
            raise ValueError(
                f"Unknown candidate IDs: {unknown}"
            )

        if missing:
            raise ValueError(
                f"Missing candidate IDs: {missing}"
            )
