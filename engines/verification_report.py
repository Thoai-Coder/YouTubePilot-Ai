
import hashlib
import json
import re

from engines.script_safety import ScriptSafetyPolicy

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from config.settings import settings
from core.logger import logger

from engines.assessment import AssessmentEngine
from engines.assessment_input import AssessmentInputBuilder
from engines.assessment_models import (
    ClaimAssessment,
    BatchAssessmentResult,
)
from engines.evidence import EvidenceEngine
from engines.verification_report_models import (
    VerificationSource,
    VerificationClaim,
    VerificationBatch,
    VerificationUsage,
    VerificationReport,
)


class VerificationReportBuilder:

    POLICY_VERSION = "pending"

    def __init__(self):

        self.root = (
            settings.storage_dir / "verification"
        )

        self.assessment_engine = AssessmentEngine()
        self.input_builder = AssessmentInputBuilder()

    @staticmethod
    def validate_research_id(research_id: str):

        if not isinstance(research_id, str):
            raise ValueError("Invalid research ID")

        if not re.fullmatch(
            r"[a-f0-9]{32}",
            research_id,
        ):
            raise ValueError("Invalid research ID")

    @staticmethod
    def namespace_source_id(
        batch_id: int,
        source_id: int,
    ) -> str:

        if type(batch_id) is not int or batch_id < 1:
            raise ValueError("Invalid batch ID")

        if type(source_id) is not int or source_id < 0:
            raise ValueError("Invalid source ID")

        return f"B{batch_id:03d}-S{source_id:03d}"

    @staticmethod
    def sha256_bytes(data: bytes) -> str:

        return hashlib.sha256(data).hexdigest()

    @classmethod
    def read_checkpoint(cls, path: Path):

        if not path.is_file():
            raise FileNotFoundError(
                f"Checkpoint not found: {path}"
            )

        raw = path.read_bytes()

        data = json.loads(
            raw.decode("utf-8")
        )

        if not isinstance(data, dict):
            raise ValueError(
                f"Invalid checkpoint: {path}"
            )

        return data, cls.sha256_bytes(raw)

    def relative_path(self, path: Path) -> str:

        return path.relative_to(
            settings.storage_dir
        ).as_posix()

    def discover_batches(
        self,
        research_id: str,
    ) -> list[int]:

        self.validate_research_id(research_id)

        assessment_dir = (
            self.root
            / "assessment"
            / research_id
        )

        if not assessment_dir.is_dir():
            raise FileNotFoundError(
                f"Assessment directory not found: "
                f"{assessment_dir}"
            )

        batch_ids = []

        for path in assessment_dir.glob(
            "batch_*.json"
        ):

            match = re.fullmatch(
                r"batch_(\d{3,})\.json",
                path.name,
            )

            if not match:
                raise ValueError(
                    f"Invalid batch filename: {path.name}"
                )

            batch_id = int(match.group(1))

            if batch_id < 1:
                raise ValueError("Invalid batch ID")

            if path.name != f"batch_{batch_id:03d}.json":
                raise ValueError(
                    "Noncanonical batch filename"
                )

            batch_ids.append(batch_id)

        batch_ids.sort()

        if not batch_ids:
            raise ValueError(
                "No assessment batches found"
            )

        expected = list(
            range(1, len(batch_ids) + 1)
        )

        if batch_ids != expected:
            raise ValueError(
                "Missing or duplicate assessment batches"
            )

        return batch_ids

    def build_source(
        self,
        batch_id: int,
        assessment_source: dict,
        quality_source: dict,
    ) -> VerificationSource:

        expected_source = (
            self.input_builder.compact_source(
                quality_source
            )
        )

        if assessment_source != expected_source:
            raise ValueError(
                "Assessment and quality source mismatch"
            )

        source_id = assessment_source["id"]

        metadata = {
            key: value
            for key, value in assessment_source.items()
            if key != "id"
        }

        return VerificationSource(
            source_id=self.namespace_source_id(
                batch_id,
                source_id,
            ),
            batch_id=batch_id,
            local_source_id=source_id,
            url=quality_source["url"],
            **metadata,
        )

    def build_claim(
        self,
        batch_id: int,
        item: dict,
        payload_claim: dict,
        normalized_claim: dict,
    ) -> VerificationClaim:

        expected_metadata = {
            "claim_id": normalized_claim["id"],
            "original_text": normalized_claim["text"],
            "category": normalized_claim["category"],
            "priority": normalized_claim["priority"],
        }

        for key, expected in expected_metadata.items():

            if item.get(key) != expected:
                raise ValueError(
                    f"Assessment claim metadata mismatch: "
                    f"{key}"
                )

        if (
            payload_claim["claim_id"]
            != normalized_claim["id"]
            or payload_claim["text"]
            != normalized_claim["text"]
            or payload_claim["category"]
            != normalized_claim["category"]
            or payload_claim["priority"]
            != normalized_claim["priority"]
        ):
            raise ValueError(
                "Normalized and payload claim mismatch"
            )

        assessment_data = {
            key: value
            for key, value in item.items()
            if key not in {
                "original_text",
                "category",
                "priority",
            }
        }

        assessment = ClaimAssessment.model_validate(
            assessment_data
        )

        allowed_sources = set(
            payload_claim["source_ids"]
        )

        referenced_sources = set(
            assessment.supporting_source_ids
            + assessment.contradicting_source_ids
        )

        if not referenced_sources <= allowed_sources:
            raise ValueError(
                "Source reference outside claim evidence"
            )

        effective_action = (
            "exclude"
            if assessment.script_action == "exclude"
            else "review"
        )

        data = assessment.model_dump()

        for key in (
            "supporting_source_ids",
            "contradicting_source_ids",
        ):

            data[key] = [
                self.namespace_source_id(
                    batch_id,
                    source_id,
                )
                for source_id in data[key]
            ]

        return VerificationClaim(
            **data,
            batch_id=batch_id,
            original_text=item["original_text"],
            category=item["category"],
            priority=item["priority"],
            effective_script_action=effective_action,
            policy_flags=["policy_pending"],
            policy_reasons=[
                "Script Safety Policy has not been applied."
            ],
        )

    def build_batch(
        self,
        research_id: str,
        batch_id: int,
        topic: str,
        normalized_map: dict,
    ):

        payload = self.assessment_engine.load_input(
            research_id,
            batch_id,
        )

        assessment_path = (
            self.assessment_engine.get_output_path(
                research_id,
                batch_id,
            )
        )

        quality_path = (
            self.root
            / "quality"
            / research_id
            / f"batch_{batch_id:03d}.json"
        )

        report, assessment_hash = (
            self.read_checkpoint(assessment_path)
        )

        quality, quality_hash = (
            self.read_checkpoint(quality_path)
        )

        self.input_builder.validate_report(
            quality
        )

        for checkpoint in (
            payload,
            report,
            quality,
        ):

            if checkpoint["research_id"] != research_id:
                raise ValueError(
                    "Research ID mismatch"
                )

            if checkpoint["batch_id"] != batch_id:
                raise ValueError(
                    "Batch ID mismatch"
                )

            if checkpoint["topic"] != topic:
                raise ValueError(
                    "Topic mismatch"
                )

        expected_states = {
            "assessment_status": "completed",
            "verification_status": "pending",
            "source_id_scope": "batch",
            "evidence_origin": "llm_grounded_summary",
        }

        for key, expected in expected_states.items():

            if report.get(key) != expected:
                raise ValueError(
                    f"Invalid assessment state: {key}"
                )

        if report.get("independent_verification") is not False:
            raise ValueError(
                "Unexpected independent verification"
            )

        if report.get("publication_approved") is not False:
            raise ValueError(
                "Unexpected publication approval"
            )

        finish_reason = str(
            report.get("finish_reason", "")
        ).split(".")[-1].upper()

        if finish_reason != "STOP":
            raise ValueError(
                "Assessment generation incomplete"
            )

        rebuilt_payload = (
            self.input_builder.build_payload(quality)
        )

        if rebuilt_payload != payload:
            raise ValueError(
                "Assessment input and quality mismatch"
            )

        input_hash = self.assessment_engine.calculate_hash(
            payload
        )

        if report["input_sha256"] != input_hash:
            raise ValueError(
                "Assessment input SHA256 mismatch"
            )

        if report["sources"] != payload["sources"]:
            raise ValueError(
                "Assessment source snapshot mismatch"
            )

        payload_map = {
            claim["claim_id"]: claim
            for claim in payload["claims"]
        }

        expected_ids = set(payload_map)

        report_ids = report["claim_ids"]

        if (
            len(report_ids) != len(expected_ids)
            or set(report_ids) != expected_ids
        ):
            raise ValueError(
                "Assessment claim coverage mismatch"
            )

        raw_assessments = [
            {
                key: value
                for key, value in item.items()
                if key not in {
                    "original_text",
                    "category",
                    "priority",
                }
            }
            for item in report["assessments"]
        ]

        assessment_result = (
            BatchAssessmentResult.model_validate(
                {
                    "assessments": raw_assessments,
                }
            )
        )

        assessment_result.validate_source_references(
            {
                claim_id: set(claim["source_ids"])
                for claim_id, claim
                in payload_map.items()
            }
        )

        quality_source_map = {
            source["id"]: source
            for source in quality["sources"]
        }

        sources = []

        for source in report["sources"]:

            local_id = source["id"]

            if local_id not in quality_source_map:
                raise ValueError(
                    "Missing quality source"
                )

            sources.append(
                self.build_source(
                    batch_id,
                    source,
                    quality_source_map[local_id],
                )
            )

        claims = []

        for item in report["assessments"]:

            claim_id = item["claim_id"]

            if claim_id not in normalized_map:
                raise ValueError(
                    "Unknown normalized claim"
                )

            claims.append(
                self.build_claim(
                    batch_id,
                    item,
                    payload_map[claim_id],
                    normalized_map[claim_id],
                )
            )

        support_count = sum(
            len(claim["supports"])
            for claim in payload["claims"]
        )

        batch = VerificationBatch(
            batch_id=batch_id,
            claim_ids=sorted(expected_ids),
            source_count=len(sources),
            support_count=support_count,
            provider=report["provider"],
            model=report["model"],
            prompt_version=report["prompt_version"],
            input_sha256=input_hash,
            assessment_sha256=assessment_hash,
            quality_sha256=quality_hash,
            assessment_path=self.relative_path(
                assessment_path
            ),
            quality_path=self.relative_path(
                quality_path
            ),
            usage=VerificationUsage.model_validate(
                report["usage"]
            ),
        )

        logger.success(
            "Verification batch built | "
            "Batch: {} | Claims: {} | Sources: {}",
            batch_id,
            len(claims),
            len(sources),
        )

        return batch, sources, claims

    def build_report(
        self,
        research_id: str,
    ) -> VerificationReport:

        self.validate_research_id(research_id)

        normalized_path = (
            self.root
            / "normalized"
            / f"{research_id}.json"
        )

        normalized, normalized_hash = (
            self.read_checkpoint(normalized_path)
        )

        validated_normalized = (
            EvidenceEngine().load_normalized(
                normalized_path
            )
        )

        if validated_normalized != normalized:
            raise ValueError(
                "Normalized checkpoint changed"
            )

        if normalized["research_id"] != research_id:
            raise ValueError(
                "Normalized research ID mismatch"
            )

        topic = normalized["topic"]

        normalized_map = {
            claim["id"]: claim
            for claim in normalized["claims"]
        }

        batches = []
        sources = []
        claims = []

        usage = Counter()

        for batch_id in self.discover_batches(
            research_id
        ):

            batch, batch_sources, batch_claims = (
                self.build_batch(
                    research_id,
                    batch_id,
                    topic,
                    normalized_map,
                )
            )

            batches.append(batch)
            sources.extend(batch_sources)
            claims.extend(batch_claims)

            usage.update(
                batch.usage.model_dump()
            )

        result = VerificationReport(
            research_id=research_id,
            topic=topic,
            created_at=datetime.now(
                timezone.utc
            ).isoformat(),
            policy_version=self.POLICY_VERSION,
            normalized_sha256=normalized_hash,
            normalized_claim_ids=sorted(
                normalized_map
            ),
            batches=batches,
            sources=sorted(
                sources,
                key=lambda source: (
                    source.batch_id,
                    source.local_source_id,
                ),
            ),
            claims=sorted(
                claims,
                key=lambda claim: claim.claim_id,
            ),
            usage=VerificationUsage(
                **dict(usage)
            ),
        )

        result = ScriptSafetyPolicy().apply(
            result
        )

        logger.success(
            "Verification report built | "
            "Batches: {} | Claims: {} | Sources: {}",
            len(result.batches),
            len(result.claims),
            len(result.sources),
        )

        return result
