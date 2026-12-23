
import json

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from core.logger import setup_logger, logger
from engines.verification import VerificationEngine


def main():

    research_path = Path(
        "storage/research/"
        "d9abcfa942754eadba2f0cee88dacd31.json"
    )

    engine = VerificationEngine()

    report = engine.load_research(research_path)

    output_dir = Path(
        "storage/verification/normalized"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_path = output_dir / (
        f'{report["research_id"]}.json'
    )

    if output_path.exists():
        print("Normalized report already exists:")
        print(output_path)
        print("Skipping API request.")
        return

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
        "research_path": str(research_path),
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

    temp_path = output_path.with_suffix(".tmp")

    try:
        temp_path.write_text(
            json.dumps(
                output,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        temp_path.replace(output_path)

    finally:
        temp_path.unlink(missing_ok=True)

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
