
import hashlib
import json
import re

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from config.settings import settings
from core.logger import logger

from engines.assessment_input import AssessmentInputBuilder
from engines.assessment_models import BatchAssessmentResult

from providers.llm import get_llm_provider
from providers.llm_providers.base import LLMResponse

from prompts.assessment import (
    ASSESSMENT_PROMPT_VERSION,
    ASSESSMENT_SYSTEM_PROMPT,
    build_assessment_prompt,
)


class AssessmentEngine:

    @staticmethod
    def validate_identity(
        research_id: str,
        batch_id: int,
    ) -> None:

        if not isinstance(research_id, str):
            raise ValueError("Invalid research ID")

        if not re.fullmatch(
            r"[a-f0-9]{32}",
            research_id,
        ):
            raise ValueError("Invalid research ID")

        if type(batch_id) is not int or batch_id < 1:
            raise ValueError("Invalid batch ID")

    @staticmethod
    def calculate_hash(payload: dict) -> str:

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    def load_input(
        self,
        research_id: str,
        batch_id: int,
    ) -> dict:

        self.validate_identity(
            research_id,
            batch_id,
        )

        path = (
            settings.storage_dir
            / "verification"
            / "assessment_input"
            / research_id
            / f"batch_{batch_id:03d}.json"
        )

        if not path.is_file():
            raise FileNotFoundError(path)

        payload = json.loads(
            path.read_text(encoding="utf-8")
        )

        if not isinstance(payload, dict):
            raise ValueError("Invalid assessment input")

        if payload.get("research_id") != research_id:
            raise ValueError("Research ID mismatch")

        if payload.get("batch_id") != batch_id:
            raise ValueError("Batch ID mismatch")

        builder = AssessmentInputBuilder()

        quality_report = builder.load_quality(
            research_id,
            batch_id,
        )

        expected_payload = builder.build_payload(
            quality_report
        )

        if payload != expected_payload:
            raise ValueError(
                "Assessment input checkpoint mismatch"
            )

        return payload

    def validate_result(
        self,
        payload: dict,
        result: BatchAssessmentResult,
    ) -> None:

        expected_ids = {
            claim["claim_id"]
            for claim in payload["claims"]
        }

        actual_ids = [
            item.claim_id
            for item in result.assessments
        ]

        if len(actual_ids) != len(set(actual_ids)):
            raise ValueError(
                "Duplicate assessment claim IDs"
            )

        if set(actual_ids) != expected_ids:
            raise ValueError(
                "Assessment claim coverage mismatch"
            )

        source_ids = {
            source["id"]
            for source in payload["sources"]
        }

        claim_sources = {
            claim["claim_id"]: set(
                claim["source_ids"]
            )
            for claim in payload["claims"]
        }

        for item in result.assessments:

            referenced_ids = (
                set(item.supporting_source_ids)
                | set(item.contradicting_source_ids)
            )

            if not referenced_ids <= source_ids:
                raise ValueError(
                    f"Unknown source ID: "
                    f"Claim {item.claim_id}"
                )

            if not referenced_ids <= claim_sources[
                item.claim_id
            ]:
                raise ValueError(
                    f"Cross-claim source reference: "
                    f"Claim {item.claim_id}"
                )

            if item.script_action == "include":

                if item.status != "supported":
                    raise ValueError(
                        "Unsafe include action"
                    )

                if item.confidence == "low":
                    raise ValueError(
                        "Low confidence include"
                    )

            if item.script_action == "qualify":

                if item.status not in {
                    "supported",
                    "partially_supported",
                    "disputed",
                }:
                    raise ValueError(
                        "Unsafe qualify action"
                    )

                if not item.corrected_text:
                    raise ValueError(
                        "Missing corrected text"
                    )

            if item.status in {
                "unsupported",
                "contradicted",
                "unverified",
            }:

                if item.script_action not in {
                    "review",
                    "exclude",
                }:
                    raise ValueError(
                        "Unsafe script action"
                    )

            if not item.limitations:
                raise ValueError(
                    f"Missing limitations: "
                    f"Claim {item.claim_id}"
                )

            if any(
                not limitation.strip()
                for limitation in item.limitations
            ):
                raise ValueError(
                    "Empty assessment limitation"
                )

    def assess_batch(
        self,
        payload: dict,
        video_id: int | None = None,
    ) -> tuple[BatchAssessmentResult, LLMResponse]:

        self.validate_identity(
            payload["research_id"],
            payload["batch_id"],
        )

        prompt = build_assessment_prompt(payload)

        logger.info(
            "Assessing batch {} | Claims: {}",
            payload["batch_id"],
            len(payload["claims"]),
        )

        with get_llm_provider() as llm:

            response = llm.generate(
                prompt=prompt,
                system_prompt=ASSESSMENT_SYSTEM_PROMPT,
                temperature=settings.assessment_temperature,
                max_tokens=settings.assessment_max_tokens,
                json_mode=True,
                operation="fact_assessment",
                video_id=video_id,
                thinking_level=(
                    settings.assessment_thinking_level
                ),
            )

        if not isinstance(response, LLMResponse):
            raise TypeError("Invalid LLM response")

        finish_reason = str(
            response.finish_reason or ""
        ).split(".")[-1].upper()

        if finish_reason != "STOP":
            raise ValueError(
                f"Incomplete assessment response: "
                f"{response.finish_reason}"
            )

        if not response.text.strip():
            raise ValueError(
                "Empty assessment response"
            )

        result = (
            BatchAssessmentResult.model_validate_json(
                response.text
            )
        )

        self.validate_result(
            payload,
            result,
        )

        logger.success(
            "Assessment completed | Claims: {}",
            len(result.assessments),
        )

        return result, response

    def build_report(
        self,
        payload: dict,
        result: BatchAssessmentResult,
        response: LLMResponse,
    ) -> dict:

        self.validate_result(
            payload,
            result,
        )

        claims = {
            claim["claim_id"]: claim
            for claim in payload["claims"]
        }

        assessments = []

        for item in result.assessments:

            original = claims[item.claim_id]

            assessment = item.model_dump(
                mode="json"
            )

            assessment["original_text"] = (
                original["text"]
            )

            assessment["category"] = (
                original["category"]
            )

            assessment["priority"] = (
                original["priority"]
            )

            assessments.append(assessment)

        return {
            "schema_version": "1.0",
            "prompt_version": (
                ASSESSMENT_PROMPT_VERSION
            ),
            "research_id": payload["research_id"],
            "batch_id": payload["batch_id"],
            "topic": payload["topic"],
            "created_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "provider": response.provider,
            "model": response.model,
            "input_sha256": self.calculate_hash(
                payload
            ),
            "source_id_scope": "batch",
            "evidence_origin": (
                "llm_grounded_summary"
            ),
            "independent_verification": False,
            "assessment_status": "completed",
            "verification_status": "pending",
            "publication_approved": False,
            "claim_ids": [
                claim["claim_id"]
                for claim in payload["claims"]
            ],
            "assessments": assessments,
            "sources": payload["sources"],
            "generation_config": {
                "temperature": (
                    settings.assessment_temperature
                ),
                "max_tokens": (
                    settings.assessment_max_tokens
                ),
                "thinking_level": (
                    settings.assessment_thinking_level
                ),
            },
            "usage": {
                "input_tokens": (
                    response.input_tokens
                ),
                "output_tokens": (
                    response.output_tokens
                ),
                "thinking_tokens": (
                    response.thinking_tokens
                ),
                "total_tokens": (
                    response.total_tokens
                ),
            },
            "finish_reason": (
                response.finish_reason
            ),
            "statistics": {
                "claim_count": len(assessments),
                "statuses": dict(
                    Counter(
                        item.status
                        for item in result.assessments
                    )
                ),
                "confidence": dict(
                    Counter(
                        item.confidence
                        for item in result.assessments
                    )
                ),
                "script_actions": dict(
                    Counter(
                        item.script_action
                        for item in result.assessments
                    )
                ),
            },
        }

    def get_output_path(
        self,
        research_id: str,
        batch_id: int,
    ) -> Path:

        self.validate_identity(
            research_id,
            batch_id,
        )

        return (
            settings.storage_dir
            / "verification"
            / "assessment"
            / research_id
            / f"batch_{batch_id:03d}.json"
        )

    def save_report(
        self,
        report: dict,
    ) -> Path:

        path = self.get_output_path(
            report["research_id"],
            report["batch_id"],
        )

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if path.exists():
            raise FileExistsError(path)

        temp_path = None

        try:

            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                suffix=".tmp",
                delete=False,
            ) as temp:

                temp_path = Path(temp.name)

                json.dump(
                    report,
                    temp,
                    ensure_ascii=False,
                    indent=2,
                )

            # Atomic creation without overwriting
            # an existing checkpoint on Linux.
            temp_path.hardlink_to(path) if False else path.hardlink_to(temp_path)

        finally:

            if temp_path is not None:
                temp_path.unlink(
                    missing_ok=True
                )

        logger.success(
            "Assessment report saved: {}",
            path,
        )

        return path

    def run(
        self,
        research_id: str,
        batch_id: int,
        video_id: int | None = None,
    ) -> Path:

        output_path = self.get_output_path(
            research_id,
            batch_id,
        )

        if output_path.exists():
            raise FileExistsError(output_path)

        payload = self.load_input(
            research_id,
            batch_id,
        )

        result, response = self.assess_batch(
            payload,
            video_id=video_id,
        )

        report = self.build_report(
            payload,
            result,
            response,
        )

        return self.save_report(report)
