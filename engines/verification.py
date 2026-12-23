
import json
from config.settings import settings
from providers.llm import get_llm_provider

from prompts.verification import (
    CLAIM_NORMALIZATION_SYSTEM_PROMPT,
    build_claim_normalization_prompt,
)

from engines.verification_models import (
    ClaimNormalizationResult,
)
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from core.logger import logger


class VerificationStatus(StrEnum):

    UNVERIFIED = "unverified"
    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    DISPUTED = "disputed"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"


@dataclass
class Claim:

    id: int
    text: str

    source_ids: list[int] = field(
        default_factory=list
    )

    status: VerificationStatus = (
        VerificationStatus.UNVERIFIED
    )

    explanation: str = ""

    corrected_text: str | None = None


class VerificationEngine:

    def load_research(
        self,
        research_path: str | Path,
    ) -> dict:

        path = Path(research_path)

        if not path.is_file():
            raise FileNotFoundError(path)

        with path.open(encoding="utf-8") as file:
            report = json.load(file)

        if not isinstance(report, dict):
            raise ValueError("Invalid research report")

        required_fields = {
            "research_id",
            "topic",
            "research_text",
            "sources",
            "supports",
        }

        missing = required_fields - report.keys()

        if missing:
            raise ValueError(
                f"Missing research fields: {missing}"
            )

        if not report["research_text"].strip():
            raise ValueError("Empty research content")

        if not report["sources"]:
            raise ValueError("Research has no sources")

        logger.info(
            "Research loaded | Topic: {}",
            report["topic"],
        )

        return report

    def extract_claims(
        self,
        report: dict,
    ) -> list[Claim]:

        valid_source_ids = {
            source["id"]
            for source in report["sources"]
        }

        collected: dict[str, Claim] = {}

        for support in report["supports"]:

            text = support.get("text", "").strip()

            if not text:
                continue

            source_ids = sorted({
                source_id
                for source_id in support.get(
                    "source_ids", []
                )
                if source_id in valid_source_ids
            })

            if not source_ids:
                continue

            normalized = " ".join(
                text.split()
            ).casefold()

            if normalized in collected:

                existing = collected[normalized]

                existing.source_ids = sorted(
                    set(existing.source_ids)
                    | set(source_ids)
                )

                continue

            collected[normalized] = Claim(
                id=len(collected) + 1,
                text=text,
                source_ids=source_ids,
            )

        claims = list(collected.values())

        if not claims:
            raise ValueError(
                "No usable claim candidates found"
            )

        logger.success(
            "Claim candidates extracted: {}",
            len(claims),
        )

        return claims

    
    def normalize_claims(
        self,
        topic: str,
        claims: list[Claim],
        video_id: int | None = None,
    ) -> ClaimNormalizationResult:

        if not claims:
            raise ValueError(
                "No claims to normalize"
            )

        candidates = [
            {
                "id": claim.id,
                "text": claim.text,
                "source_ids": claim.source_ids,
            }
            for claim in claims
        ]

        prompt = build_claim_normalization_prompt(
            topic=topic,
            candidates=candidates,
        )

        logger.info(
            "Normalizing {} claim candidates",
            len(claims),
        )


        with get_llm_provider() as llm:

            response = llm.generate(
                prompt=prompt,
                system_prompt=(
                    CLAIM_NORMALIZATION_SYSTEM_PROMPT
                ),
                temperature=0.1,
                max_tokens=(
                    settings.normalization_max_tokens
                ),
                json_mode=True,
                operation="claim_normalization",
                video_id=video_id,
                thinking_level=(
                    settings.normalization_thinking_level
                ),
            )


        finish_reason = (
            response.finish_reason or ""
        ).split(".")[-1].upper()

        if finish_reason != "STOP":
            raise ValueError(
                "Incomplete normalization response: "
                f"{response.finish_reason}"
            )

        result = (
            ClaimNormalizationResult
            .model_validate_json(response.text)
        )

        result.validate_coverage({
            claim.id for claim in claims
        })

        logger.success(
            "Normalization completed | "
            "Candidates: {} | "
            "Normalized: {} | "
            "Discarded: {}",
            len(claims),
            len(result.claims),
            len(result.discarded_candidate_ids),
        )

        return result

