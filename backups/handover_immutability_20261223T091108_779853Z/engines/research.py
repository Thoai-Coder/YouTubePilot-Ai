
import json

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from config.settings import settings
from core.logger import logger

from prompts.research import (
    RESEARCH_SYSTEM_PROMPT,
    build_research_prompt,
)

from providers.llm import get_llm_provider
from providers.llm_providers.grounding import (
    GroundedResponse,
)


class ResearchEngine:

    def __init__(self) -> None:
        self.output_dir = (
            settings.storage_dir / "research"
        )

        self.output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    def validate_input(
        self,
        topic: str,
        target_duration: int,
    ) -> None:

        if not topic.strip():
            raise ValueError("Topic cannot be empty")

        if len(topic) > 500:
            raise ValueError("Topic is too long")

        if not (
            settings.min_duration
            <= target_duration
            <= settings.max_duration
        ):
            raise ValueError(
                "Target duration must be between "
                f"{settings.min_duration} and "
                f"{settings.max_duration} seconds"
            )

    def build_report(
        self,
        topic: str,
        target_duration: int,
        result: GroundedResponse,
    ) -> dict:

        if not result.text.strip():
            raise ValueError("Research content is empty")

        if not result.sources:
            raise ValueError("Research has no sources")

        valid_ids = {
            source.id for source in result.sources
        }

        if len(valid_ids) != len(result.sources):
            raise ValueError("Duplicate source IDs")

        supports = [
            support
            for support in result.supports
            if support.text.strip()
            and support.source_ids
            and set(support.source_ids).issubset(valid_ids)
        ]

        if not supports:
            raise ValueError(
                "Research has no usable source references"
            )

        finish_reason = (
            result.finish_reason or ""
        ).split(".")[-1].upper()

        if finish_reason != "STOP":
            raise ValueError(
                "Research response may be incomplete: "
                f"{result.finish_reason}"
            )

        return {
            "schema_version": "1.0",
            "research_id": uuid4().hex,
            "created_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "topic": topic,
            "language": settings.content_language,
            "target_duration": target_duration,
            "provider": result.provider,
            "model": result.model,
            "research_text": result.text,
            "search_queries": result.search_queries,
            "sources": [
                asdict(source)
                for source in result.sources
            ],
            "supports": [
                asdict(support)
                for support in supports
            ],
            "usage": {
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "thinking_tokens": result.thinking_tokens,
                "total_tokens": result.total_tokens,
            },
            "statistics": {
                "source_count": len(result.sources),
                "support_count": len(supports),
                "query_count": len(result.search_queries),
            },
            "verification_status": "pending",
        }

    def save_report(self, report: dict) -> Path:

        output_path = (
            self.output_dir
            / f'{report["research_id"]}.json'
        )

        temp_path = output_path.with_suffix(".tmp")

        try:
            with temp_path.open(
                "w",
                encoding="utf-8",
            ) as file:
                json.dump(
                    report,
                    file,
                    ensure_ascii=False,
                    indent=2,
                )

            temp_path.replace(output_path)

        finally:
            temp_path.unlink(missing_ok=True)

        logger.success(
            "Research report saved: {}",
            output_path,
        )

        return output_path

    def run(
        self,
        topic: str,
        target_duration: int | None = None,
        video_id: int | None = None,
    ) -> Path:

        topic = topic.strip()

        if target_duration is None:
            target_duration = settings.default_duration

        self.validate_input(
            topic,
            target_duration,
        )

        prompt = build_research_prompt(
            topic=topic,
            target_duration=target_duration,
            language=settings.content_language,
        )

        logger.info(
            "Research started | Topic: {} | Duration: {}s",
            topic,
            target_duration,
        )

        with get_llm_provider() as llm:

            result = llm.research(
                prompt=prompt,
                system_prompt=RESEARCH_SYSTEM_PROMPT,
                max_tokens=settings.llm_max_tokens,
                operation="topic_research",
                video_id=video_id,
            )

        if not isinstance(result, GroundedResponse):
            raise TypeError(
                "Provider returned invalid research data"
            )

        report = self.build_report(
            topic=topic,
            target_duration=target_duration,
            result=result,
        )

        return self.save_report(report)
