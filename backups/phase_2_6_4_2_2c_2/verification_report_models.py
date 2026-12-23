
from collections import Counter
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from engines.assessment_models import (
    AssessmentStatus,
    AssessmentConfidence,
    ScriptAction,
)


class VerificationBaseModel(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )


class VerificationSource(VerificationBaseModel):

    source_id: str = Field(
        pattern=r"^B\d{3,}-S\d{3,}$"
    )

    batch_id: int = Field(gt=0)
    local_source_id: int = Field(ge=0)

    title: str
    url: str = Field(min_length=1)

    domain: str

    domain_origin: Literal[
        "url_hostname",
        "grounding_title",
        "unknown",
    ]

    category: str = Field(min_length=1)

    review_priority: Literal[
        "high",
        "medium",
        "review",
    ]

    flags: list[str] = Field(
        default_factory=list
    )

    content_verified: Literal[False] = False
    destination_verified: Literal[False] = False
    peer_review_verified: Literal[False] = False

    @field_validator("url")
    @classmethod
    def validate_url(cls, value):

        parsed = urlsplit(value)

        if parsed.scheme not in {"http", "https"}:
            raise ValueError(
                "Unsupported source URL scheme"
            )

        if not parsed.hostname:
            raise ValueError(
                "Source URL has no hostname"
            )

        return value

    @model_validator(mode="after")
    def validate_namespace(self):

        expected = (
            f"B{self.batch_id:03d}"
            f"-S{self.local_source_id:03d}"
        )

        if self.source_id != expected:
            raise ValueError(
                "Source namespace mismatch"
            )

        return self


class VerificationClaim(VerificationBaseModel):

    claim_id: int = Field(gt=0)
    batch_id: int = Field(gt=0)

    original_text: str = Field(min_length=1)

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

    status: AssessmentStatus
    confidence: AssessmentConfidence

    explanation: str = Field(min_length=1)

    corrected_text: str | None = Field(
        default=None,
        min_length=1,
    )

    supporting_source_ids: list[str] = Field(
        default_factory=list
    )

    contradicting_source_ids: list[str] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(
        default_factory=list
    )

    script_action: ScriptAction

    effective_script_action: ScriptAction = "review"

    policy_flags: list[str] = Field(
        default_factory=list
    )

    policy_reasons: list[str] = Field(
        default_factory=list
    )

    manual_review_required: Literal[True] = True

    independent_verification: Literal[False] = False

    publication_approved: Literal[False] = False

    @field_validator(
        "supporting_source_ids",
        "contradicting_source_ids",
    )
    @classmethod
    def validate_source_ids(cls, value):

        if len(value) != len(set(value)):
            raise ValueError(
                "Duplicate source references"
            )

        return value

    @model_validator(mode="after")
    def validate_claim(self):

        prefix = f"B{self.batch_id:03d}-S"

        all_source_ids = (
            self.supporting_source_ids
            + self.contradicting_source_ids
        )

        for source_id in all_source_ids:

            if not source_id.startswith(prefix):
                raise ValueError(
                    "Cross-batch source reference"
                )

        if self.status in {
            "supported",
            "partially_supported",
            "disputed",
        } and not self.supporting_source_ids:

            raise ValueError(
                "Supporting sources required"
            )

        if self.status in {
            "contradicted",
            "disputed",
        } and not self.contradicting_source_ids:

            raise ValueError(
                "Contradicting sources required"
            )

        for action in (
            self.script_action,
            self.effective_script_action,
        ):

            if action == "include":

                if self.status != "supported":
                    raise ValueError(
                        "Include requires supported status"
                    )

                if self.confidence == "low":
                    raise ValueError(
                        "Low-confidence claim cannot be included"
                    )

            if action == "qualify":

                if self.status not in {
                    "supported",
                    "partially_supported",
                    "disputed",
                }:
                    raise ValueError(
                        "Invalid qualify status"
                    )

                if not self.corrected_text:
                    raise ValueError(
                        "Qualify requires corrected text"
                    )

        allowed_transitions = {
            "include": {
                "include",
                "qualify",
                "review",
                "exclude",
            },
            "qualify": {
                "qualify",
                "review",
                "exclude",
            },
            "review": {
                "review",
                "exclude",
            },
            "exclude": {
                "exclude",
            },
        }

        if self.effective_script_action not in (
            allowed_transitions[self.script_action]
        ):

            raise ValueError(
                "Unsafe script action transition"
            )

        return self


class VerificationUsage(VerificationBaseModel):

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    thinking_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class VerificationBatch(VerificationBaseModel):

    batch_id: int = Field(gt=0)

    claim_ids: list[int] = Field(min_length=1)

    source_count: int = Field(gt=0)
    support_count: int = Field(ge=0)

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)

    prompt_version: str = Field(min_length=1)

    input_sha256: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    assessment_sha256: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    quality_sha256: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    assessment_path: str = Field(min_length=1)
    quality_path: str = Field(min_length=1)

    usage: VerificationUsage

    @field_validator("claim_ids")
    @classmethod
    def validate_claim_ids(cls, value):

        if any(claim_id <= 0 for claim_id in value):
            raise ValueError(
                "Invalid claim ID"
            )

        if len(value) != len(set(value)):
            raise ValueError(
                "Duplicate batch claim IDs"
            )

        return value


class VerificationReport(VerificationBaseModel):

    schema_version: Literal["1.0"] = "1.0"

    research_id: str = Field(
        pattern=r"^[a-f0-9]{32}$"
    )

    topic: str = Field(min_length=1)
    created_at: str = Field(min_length=1)

    source_id_scope: Literal[
        "research_report"
    ] = "research_report"

    evidence_origin: Literal[
        "llm_grounded_research"
    ] = "llm_grounded_research"

    policy_version: str = Field(min_length=1)

    normalized_sha256: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    normalized_claim_ids: list[int] = Field(
        min_length=1
    )

    batches: list[VerificationBatch] = Field(
        min_length=1
    )

    sources: list[VerificationSource] = Field(
        min_length=1
    )

    claims: list[VerificationClaim] = Field(
        min_length=1
    )

    usage: VerificationUsage

    assessment_status: Literal[
        "completed"
    ] = "completed"

    report_status: Literal[
        "completed"
    ] = "completed"

    verification_status: Literal[
        "pending"
    ] = "pending"

    manual_review_required: Literal[True] = True

    independent_verification: Literal[False] = False

    publication_approved: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self):

        batch_map = {
            batch.batch_id: batch
            for batch in self.batches
        }

        if len(batch_map) != len(self.batches):
            raise ValueError(
                "Duplicate batch IDs"
            )

        source_map = {
            source.source_id: source
            for source in self.sources
        }

        if len(source_map) != len(self.sources):
            raise ValueError(
                "Duplicate global source IDs"
            )

        claim_map = {
            claim.claim_id: claim
            for claim in self.claims
        }

        if len(claim_map) != len(self.claims):
            raise ValueError(
                "Duplicate claim IDs"
            )

        expected_ids = set(
            self.normalized_claim_ids
        )

        if len(expected_ids) != len(
            self.normalized_claim_ids
        ):
            raise ValueError(
                "Duplicate normalized claim IDs"
            )

        if set(claim_map) != expected_ids:
            raise ValueError(
                "Normalized claim coverage mismatch"
            )

        for source in self.sources:

            if source.batch_id not in batch_map:
                raise ValueError(
                    "Source references unknown batch"
                )

        for claim in self.claims:

            if claim.batch_id not in batch_map:
                raise ValueError(
                    "Claim references unknown batch"
                )

            references = set(
                claim.supporting_source_ids
                + claim.contradicting_source_ids
            )

            unknown = references - set(source_map)

            if unknown:
                raise ValueError(
                    f"Unknown source references: {unknown}"
                )

        for batch in self.batches:

            actual_claim_ids = {
                claim.claim_id
                for claim in self.claims
                if claim.batch_id == batch.batch_id
            }

            if actual_claim_ids != set(batch.claim_ids):
                raise ValueError(
                    "Batch claim coverage mismatch"
                )

            actual_source_count = sum(
                source.batch_id == batch.batch_id
                for source in self.sources
            )

            if actual_source_count != batch.source_count:
                raise ValueError(
                    "Batch source count mismatch"
                )

        for field in (
            "input_tokens",
            "output_tokens",
            "thinking_tokens",
            "total_tokens",
        ):

            expected = sum(
                getattr(batch.usage, field)
                for batch in self.batches
            )

            if getattr(self.usage, field) != expected:
                raise ValueError(
                    f"Usage aggregation mismatch: {field}"
                )

        return self

    @property
    def statistics(self):

        return {
            "batch_count": len(self.batches),
            "claim_count": len(self.claims),
            "source_count": len(self.sources),
            "support_count": sum(
                batch.support_count
                for batch in self.batches
            ),
            "statuses": dict(
                Counter(
                    claim.status
                    for claim in self.claims
                )
            ),
            "confidence": dict(
                Counter(
                    claim.confidence
                    for claim in self.claims
                )
            ),
            "script_actions": dict(
                Counter(
                    claim.script_action
                    for claim in self.claims
                )
            ),
            "effective_script_actions": dict(
                Counter(
                    claim.effective_script_action
                    for claim in self.claims
                )
            ),
            "manual_review_count": sum(
                claim.manual_review_required
                for claim in self.claims
            ),
            "independently_verified_count": 0,
            "publication_approved_count": 0,
        }
