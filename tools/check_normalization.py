
import argparse

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from config.settings import settings
from core.logger import setup_logger, logger
from engines.engine_checkpoint_store import save_engine_checkpoint
from engines.verification import VerificationEngine
from engines.verification_pipeline_models import CheckpointStatus, PipelineStage
from engines.verification_report_validator import ReportCheckpointValidator


def main():

    parser = argparse.ArgumentParser(description="Normalize claims without replacing checkpoints")
    parser.add_argument("--research-id", required=True)
    parser.add_argument("--allow-api", action="store_true")
    args = parser.parse_args()
    validator = ReportCheckpointValidator()
    checkpoint = validator.validate_research(args.research_id)
    if checkpoint.status != CheckpointStatus.VALID:
        raise ValueError("A valid research checkpoint is required")
    research_path = Path(checkpoint.path)

    engine = VerificationEngine()

    report = engine.load_research(research_path)

    output_path = validator.inspector.get_checkpoint_path(
        args.research_id, PipelineStage.NORMALIZATION,
    )

    existing = validator.validate_normalization(args.research_id)
    if existing.status != CheckpointStatus.MISSING:
        if existing.status != CheckpointStatus.VALID:
            raise ValueError("Existing normalization checkpoint is invalid or stale")
        print("Normalized report already exists:")
        print(output_path)
        print("Skipping API request.")
        return

    if not args.allow_api:
        raise PermissionError("Claim normalization requires --allow-api")

    candidates = engine.extract_claims(report)

    result = engine.normalize_claims(
        topic=report["topic"],
        claims=candidates,
    )

    candidate_map = {
        claim.id: claim
        for claim in candidates
    }

    normalized_claims = []

    for index, claim in enumerate(
        result.claims,
        start=1,
    ):

        source_ids = sorted({
            source_id
            for candidate_id in claim.candidate_ids
            for source_id in
            candidate_map[candidate_id].source_ids
        })

        normalized_claims.append({
            "id": index,
            **claim.model_dump(),
            "source_ids": source_ids,
            "status": "unverified",
        })

    categories = Counter(
        claim.category
        for claim in result.claims
    )

    priorities = Counter(
        claim.priority
        for claim in result.claims
    )

    output = {
        "schema_version": "1.0",
        "research_id": report["research_id"],
        "topic": report["topic"],
        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "research_path": f"storage/research/{args.research_id}.json",
        "candidate_count": len(candidates),
        "normalized_count": len(result.claims),
        "discarded_count": len(
            result.discarded_candidate_ids
        ),
        "discarded_candidate_ids": (
            result.discarded_candidate_ids
        ),
        "categories": dict(categories),
        "priorities": dict(priorities),
        "claims": normalized_claims,
        "verification_status": "pending",
    }

    validator.validate_normalization_payload(output, report, candidates)
    save_engine_checkpoint(output, PipelineStage.NORMALIZATION, settings.storage_dir)

    print("\n--- NORMALIZED CLAIMS ---\n")

    for claim in normalized_claims:

        print(f'Claim #{claim["id"]}')
        print("Text:", claim["text"])
        print("Category:", claim["category"])
        print("Priority:", claim["priority"])
        print("Candidates:", claim["candidate_ids"])
        print("Sources:", claim["source_ids"])
        print("Search:", claim["search_query"])
        print("-" * 60)

    print("\n--- SUMMARY ---\n")

    print("Original candidates:", len(candidates))
    print("Normalized claims:", len(result.claims))
    print("Discarded:", len(
        result.discarded_candidate_ids
    ))

    print("Categories:", dict(categories))
    print("Priorities:", dict(priorities))
    print("Saved:", output_path)

    print("\nClaim normalization: PASSED")


if __name__ == "__main__":

    setup_logger()

    try:
        main()
    finally:
        logger.complete()
