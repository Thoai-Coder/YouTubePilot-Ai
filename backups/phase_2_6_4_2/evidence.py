
import re

from dataclasses import asdict
from datetime import datetime, timezone

from config.settings import settings

from providers.llm import get_llm_provider

from providers.llm_providers.grounding import (
    GroundedResponse,
)

from prompts.evidence import (
    EVIDENCE_SEARCH_SYSTEM_PROMPT,
    build_evidence_search_prompt,
)

import json

from pathlib import Path

from core.logger import logger

from engines.evidence_models import (
    EvidenceClaim,
    EvidenceBatch,
)


class EvidenceEngine:

    PRIORITY_ORDER = {
        "high": 0,
        "medium": 1,
        "low": 2,
    }

    def load_normalized(
        self,
        normalized_path: str | Path,
    ) -> dict:

        path = Path(normalized_path)

        if not path.is_file():
            raise FileNotFoundError(path)

        with path.open(
            encoding="utf-8"
        ) as file:

            report = json.load(file)

        if not isinstance(report, dict):
            raise ValueError(
                "Invalid normalized report"
            )

        required_fields = {
            "research_id",
            "topic",
            "claims",
            "normalized_count",
        }

        missing = (
            required_fields - report.keys()
        )

        if missing:
            raise ValueError(
                f"Missing fields: {missing}"
            )

        if not isinstance(
            report["claims"], list
        ):
            raise ValueError(
                "Claims must be a list"
            )

        if not report["claims"]:
            raise ValueError(
                "No normalized claims"
            )

        claims = [
            EvidenceClaim.model_validate(item)
            for item in report["claims"]
        ]

        if len(claims) != report["normalized_count"]:
            raise ValueError(
                "Normalized count mismatch"
            )

        ids = [
            claim.id
            for claim in claims
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate claim IDs"
            )

        logger.success(
            "Normalized report loaded | "
            "Topic: {} | Claims: {}",
            report["topic"],
            len(claims),
        )

        return report

    def create_batches(
        self,
        claims: list[EvidenceClaim],
        batch_size: int = 5,
    ) -> list[EvidenceBatch]:

        if type(batch_size) is not int:
            raise ValueError(
                "Batch size must be an integer"
            )

        if not 1 <= batch_size <= 10:
            raise ValueError(
                "Batch size must be between 1 and 10"
            )

        if not claims:
            raise ValueError(
                "No claims to process"
            )

        ids = [
            claim.id
            for claim in claims
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate claim IDs"
            )

        ordered_claims = sorted(
            claims,
            key=lambda claim: (
                self.PRIORITY_ORDER[
                    claim.priority
                ],
                claim.id,
            ),
        )

        batches = []

        for start in range(
            0,
            len(ordered_claims),
            batch_size,
        ):

            batch = EvidenceBatch(
                batch_id=len(batches) + 1,
                claims=ordered_claims[
                    start:start + batch_size
                ],
            )

            batches.append(batch)

        logger.success(
            "Batch planning completed | "
            "Claims: {} | Batches: {} | "
            "Batch size: {}",
            len(claims),
            len(batches),
            batch_size,
        )

        return batches


    def search_batch(
        self,
        topic: str,
        batch: EvidenceBatch,
        video_id: int | None = None,
    ) -> GroundedResponse:

        if not topic.strip():
            raise ValueError(
                "Topic cannot be empty"
            )

        claims = [
            {
                "id": claim.id,
                "text": claim.text,
                "category": claim.category,
                "priority": claim.priority,
                "search_query": claim.search_query,
            }
            for claim in batch.claims
        ]

        prompt = build_evidence_search_prompt(
            topic=topic,
            claims=claims,
        )

        logger.info(
            "Evidence search started | "
            "Batch: {} | Claims: {}",
            batch.batch_id,
            batch.claim_ids,
        )

        with get_llm_provider() as llm:

            result = llm.research(
                prompt=prompt,
                system_prompt=(
                    EVIDENCE_SEARCH_SYSTEM_PROMPT
                ),
                max_tokens=(
                    settings.evidence_max_tokens
                ),
                operation="evidence_search",
                video_id=video_id,
            )

        if not isinstance(
            result,
            GroundedResponse,
        ):
            raise TypeError(
                "Invalid grounded response"
            )

        self.validate_evidence(
            batch=batch,
            result=result,
        )

        logger.success(
            "Evidence search completed | "
            "Batch: {} | Sources: {} | "
            "Supports: {} | Tokens: {}",
            batch.batch_id,
            len(result.sources),
            len(result.supports),
            result.total_tokens,
        )

        return result



    def validate_evidence(
        self,
        batch: EvidenceBatch,
        result: GroundedResponse,
    ) -> None:

        finish_reason = (
            result.finish_reason or ""
        ).split(".")[-1].upper()

        if finish_reason != "STOP":

            raise ValueError(
                "Incomplete evidence response: "
                f"{result.finish_reason}"
            )

        if not result.text.strip():

            raise ValueError(
                "Evidence text is empty"
            )

        if not result.sources:

            raise ValueError(
                "Evidence has no sources"
            )

        source_ids = {
            source.id
            for source in result.sources
        }

        if len(source_ids) != len(
            result.sources
        ):
            raise ValueError(
                "Duplicate evidence source IDs"
            )

        valid_supports = [
            support
            for support in result.supports
            if support.text.strip()
            and support.source_ids
            and set(
                support.source_ids
            ).issubset(source_ids)
        ]

        if not valid_supports:

            raise ValueError(
                "No usable grounding supports"
            )

        found_ids = [
            int(value)
            for value in re.findall(
                r"^##\s+CLAIM_ID:\s*(\d+)\s*$",
                result.text,
                flags=re.MULTILINE,
            )
        ]

        expected_ids = set(
            batch.claim_ids
        )

        actual_ids = set(found_ids)

        if len(found_ids) != len(actual_ids):

            raise ValueError(
                "Duplicate evidence claim IDs"
            )

        missing_ids = (
            expected_ids - actual_ids
        )

        unknown_ids = (
            actual_ids - expected_ids
        )

        if missing_ids:

            raise ValueError(
                f"Missing claim IDs: {missing_ids}"
            )

        if unknown_ids:

            raise ValueError(
                f"Unknown claim IDs: {unknown_ids}"
            )

        logger.success(
            "Evidence validation passed | "
            "Batch: {} | Claims: {}",
            batch.batch_id,
            len(actual_ids),
        )



    def build_evidence_report(
        self,
        research_id: str,
        topic: str,
        batch: EvidenceBatch,
        result: GroundedResponse,
    ) -> dict:

        self.validate_evidence(
            batch=batch,
            result=result,
        )

        return {
            "schema_version": "1.0",
            "research_id": research_id,
            "batch_id": batch.batch_id,
            "topic": topic,
            "created_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "provider": result.provider,
            "model": result.model,
            "claim_ids": batch.claim_ids,
            "claims": [
                claim.model_dump()
                for claim in batch.claims
            ],
            "evidence_text": result.text,
            "search_queries": (
                result.search_queries
            ),
            "sources": [
                asdict(source)
                for source in result.sources
            ],
            "supports": [
                asdict(support)
                for support in result.supports
            ],
            "usage": {
                "input_tokens": (
                    result.input_tokens
                ),
                "output_tokens": (
                    result.output_tokens
                ),
                "thinking_tokens": (
                    result.thinking_tokens
                ),
                "total_tokens": (
                    result.total_tokens
                ),
            },
            "statistics": {
                "claim_count": len(
                    batch.claims
                ),
                "source_count": len(
                    result.sources
                ),
                "support_count": len(
                    result.supports
                ),
                "query_count": len(
                    result.search_queries
                ),
            },
            "finish_reason": (
                result.finish_reason
            ),
            "verification_status": "pending",
        }

    def save_evidence_report(
        self,
        report: dict,
    ) -> Path:

        research_id = report["research_id"]

        if not re.fullmatch(
            r"[a-f0-9]{32}",
            research_id,
        ):
            raise ValueError(
                "Invalid research ID"
            )

        output_dir = (
            settings.storage_dir
            / "verification"
            / "evidence"
            / research_id
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        batch_id = report["batch_id"]

        output_path = (
            output_dir
            / f"batch_{batch_id:03d}.json"
        )

        if output_path.exists():
            raise FileExistsError(output_path)

        temp_path = output_path.with_suffix(
            ".tmp"
        )

        try:

            temp_path.write_text(
                json.dumps(
                    report,
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            temp_path.replace(output_path)

        finally:

            temp_path.unlink(
                missing_ok=True
            )

        logger.success(
            "Evidence report saved: {}",
            output_path,
        )

        return output_path
