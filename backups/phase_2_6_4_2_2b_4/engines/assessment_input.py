
import json
import re

from copy import deepcopy
from pathlib import Path

from config.settings import settings
from engines.evidence_models import EvidenceClaim


class AssessmentInputBuilder:

    def validate_ids(
        self,
        values: list,
        minimum: int = 0,
    ) -> set[int]:

        if not isinstance(values, list):
            raise ValueError("IDs must be a list")

        if any(
            type(value) is not int
            or value < minimum
            for value in values
        ):
            raise ValueError("Invalid IDs")

        if len(values) != len(set(values)):
            raise ValueError("Duplicate IDs")

        return set(values)

    def load_quality(
        self,
        research_id: str,
        batch_id: int,
    ) -> dict:

        if not re.fullmatch(
            r"[a-f0-9]{32}",
            research_id,
        ):
            raise ValueError("Invalid research ID")

        if type(batch_id) is not int or batch_id < 1:
            raise ValueError("Invalid batch ID")

        path = (
            settings.storage_dir
            / "verification"
            / "quality"
            / research_id
            / f"batch_{batch_id:03d}.json"
        )

        if not path.is_file():
            raise FileNotFoundError(path)

        report = json.loads(
            path.read_text(encoding="utf-8")
        )

        if not isinstance(report, dict):
            raise ValueError("Invalid quality report")

        if report.get("research_id") != research_id:
            raise ValueError("Research ID mismatch")

        if report.get("batch_id") != batch_id:
            raise ValueError("Batch ID mismatch")

        self.validate_report(report)

        return report

    def validate_report(
        self,
        report: dict,
    ) -> None:

        required = {
            "research_id",
            "batch_id",
            "topic",
            "claim_ids",
            "claims",
            "sources",
            "source_quality",
            "verification_status",
            "statistics",
            "unmapped_supports",
        }

        if not isinstance(report, dict):
            raise ValueError("Invalid report")

        missing = required - report.keys()

        if missing:
            raise ValueError(
                f"Missing fields: {sorted(missing)}"
            )

        if report["verification_status"] != "pending":
            raise ValueError(
                "Expected pending verification"
            )

        if report["unmapped_supports"]:
            raise ValueError(
                "Unmapped supports require review"
            )

        if report["statistics"]["missing_claim_count"]:
            raise ValueError(
                "Missing claims require review"
            )

        if not report["claims"]:
            raise ValueError("No claims")

        if not report["sources"]:
            raise ValueError("No sources")

        expected_ids = self.validate_ids(
            report["claim_ids"],
            minimum=1,
        )

        actual_ids = self.validate_ids(
            [
                item["claim"]["id"]
                for item in report["claims"]
            ],
            minimum=1,
        )

        if actual_ids != expected_ids:
            raise ValueError("Claim coverage mismatch")

        source_ids = self.validate_ids(
            [
                source["id"]
                for source in report["sources"]
            ]
        )

        for source in report["sources"]:

            if not isinstance(
                source.get("quality"),
                dict,
            ):
                raise ValueError(
                    "Missing source quality"
                )

        for item in report["claims"]:

            claim = EvidenceClaim.model_validate(
                item["claim"]
            )

            if item["status"] != "unverified":
                raise ValueError(
                    f"Claim {claim.id}: invalid status"
                )

            if item["evidence_status"] != "grounded":
                raise ValueError(
                    f"Claim {claim.id}: not grounded"
                )

            if not item["evidence_text"].strip():
                raise ValueError(
                    f"Claim {claim.id}: empty evidence"
                )

            related_ids = self.validate_ids(
                item["source_ids"]
            )

            if not related_ids:
                raise ValueError(
                    f"Claim {claim.id}: no sources"
                )

            if not related_ids.issubset(source_ids):
                raise ValueError(
                    f"Claim {claim.id}: unknown source"
                )

            if not item["supports"]:
                raise ValueError(
                    f"Claim {claim.id}: no supports"
                )

            support_source_ids = set()

            for support in item["supports"]:

                if not support["text"].strip():
                    raise ValueError(
                        "Empty support text"
                    )

                ids = self.validate_ids(
                    support["source_ids"]
                )

                if not ids:
                    raise ValueError(
                        "Support has no sources"
                    )

                if not ids.issubset(related_ids):
                    raise ValueError(
                        f"Claim {claim.id}: "
                        "invalid support source"
                    )

                support_source_ids.update(ids)

            if support_source_ids != related_ids:
                raise ValueError(
                    f"Claim {claim.id}: "
                    "source coverage mismatch"
                )

    def build_allowed_sources(
        self,
        report: dict,
    ) -> dict[int, set[int]]:

        self.validate_report(report)

        return {
            item["claim"]["id"]: set(
                item["source_ids"]
            )
            for item in report["claims"]
        }

    def compact_source(
        self,
        source: dict,
    ) -> dict:

        quality = source["quality"]

        return {
            "id": source["id"],
            "title": source["title"],
            "domain": quality["domain"],
            "domain_origin": quality["domain_origin"],
            "category": quality["category"],
            "review_priority": quality["review_priority"],
            "flags": deepcopy(quality["flags"]),
            "content_verified": quality["content_verified"],
            "destination_verified": quality[
                "destination_verified"
            ],
            "peer_review_verified": quality[
                "peer_review_verified"
            ],
        }

    def compact_claim(
        self,
        item: dict,
    ) -> dict:

        claim = item["claim"]

        return {
            "claim_id": claim["id"],
            "text": claim["text"],
            "category": claim["category"],
            "priority": claim["priority"],
            "status": item["status"],
            "evidence_status": item["evidence_status"],
            "evidence_text": item["evidence_text"],
            "source_ids": list(item["source_ids"]),
            "supports": [
                {
                    "text": support["text"],
                    "source_ids": list(
                        support["source_ids"]
                    ),
                }
                for support in item["supports"]
            ],
        }

    def build_payload(
        self,
        report: dict,
    ) -> dict:

        self.validate_report(report)

        claims = [
            self.compact_claim(item)
            for item in report["claims"]
        ]

        used_source_ids = {
            source_id
            for claim in claims
            for source_id in claim["source_ids"]
        }

        sources = [
            self.compact_source(source)
            for source in report["sources"]
            if source["id"] in used_source_ids
        ]

        return {
            "schema_version": "1.0",
            "research_id": report["research_id"],
            "batch_id": report["batch_id"],
            "topic": report["topic"],
            "source_id_scope": "batch",
            "independent_verification": False,
            "evidence_origin": "llm_grounded_summary",
            "claims": claims,
            "sources": sources,
        }

    def serialize(
        self,
        payload: dict,
    ) -> str:

        return json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def measure_payload(
        self,
        report: dict,
        payload: dict,
    ) -> dict:

        original_bytes = len(
            self.serialize(report).encode("utf-8")
        )

        payload_bytes = len(
            self.serialize(payload).encode("utf-8")
        )

        reduction = (
            1 - payload_bytes / original_bytes
        ) * 100

        return {
            "original_bytes": original_bytes,
            "payload_bytes": payload_bytes,
            "saved_bytes": original_bytes - payload_bytes,
            "reduction_percent": round(reduction, 2),
        }

