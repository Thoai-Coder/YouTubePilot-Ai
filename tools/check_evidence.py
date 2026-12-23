
import argparse
import json

from pathlib import Path

from config.settings import settings
from core.logger import setup_logger, logger

from engines.evidence import EvidenceEngine
from engines.evidence_models import EvidenceClaim


def main():

    parser = argparse.ArgumentParser(
        description="Evidence Search Integration Test"
    )

    parser.add_argument(
        "--research-id",
        default="d9abcfa942754eadba2f0cee88dacd31",
    )

    parser.add_argument(
        "--batch",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    args = parser.parse_args()

    import re

    if not re.fullmatch(
        r"[a-f0-9]{32}",
        args.research_id,
    ):
        raise ValueError("Invalid research ID")

    engine = EvidenceEngine()

    normalized_path = (
        settings.storage_dir
        / "verification"
        / "normalized"
        / f"{args.research_id}.json"
    )

    report = engine.load_normalized(
        normalized_path
    )

    if report["research_id"] != args.research_id:
        raise ValueError("Research ID mismatch")

    claims = [
        EvidenceClaim.model_validate(item)
        for item in report["claims"]
    ]

    batches = engine.create_batches(
        claims=claims,
        batch_size=settings.evidence_batch_size,
    )

    if not 1 <= args.batch <= len(batches):

        raise ValueError(
            f"Batch must be between "
            f"1 and {len(batches)}"
        )

    batch = batches[args.batch - 1]

    output_path = (
        settings.storage_dir
        / "verification"
        / "evidence"
        / args.research_id
        / f"batch_{batch.batch_id:03d}.json"
    )

    print("\n--- EVIDENCE SEARCH PLAN ---\n")

    print("Topic:", report["topic"])
    print("Research ID:", args.research_id)
    print("Batch:", batch.batch_id)
    print("Total batches:", len(batches))
    print("Claim IDs:", batch.claim_ids)
    print("Max tokens:", settings.evidence_max_tokens)
    print("Output:", output_path)

    print("\n--- CLAIMS ---\n")

    for claim in batch.claims:

        print(f"Claim #{claim.id}")
        print("Text:", claim.text)
        print("Priority:", claim.priority)
        print("Search:", claim.search_query)
        print("-" * 60)

    if args.dry_run:

        print("\nDry run: PASSED")
        print("No API request was made.")

        return

    if output_path.exists():

        print("\nCheckpoint already exists.")

        saved = json.loads(
            output_path.read_text(
                encoding="utf-8"
            )
        )

        if (
            saved.get("research_id")
            != args.research_id
            or saved.get("batch_id")
            != batch.batch_id
            or saved.get("claims")
            != [
                claim.model_dump()
                for claim in batch.claims
            ]
        ):
            raise ValueError(
                "Checkpoint does not match current batch"
            )

        print("Skipping API request.")
        print("Saved:", output_path)

        return

    result = engine.search_batch(
        topic=report["topic"],
        batch=batch,
    )

    evidence_report = (
        engine.build_evidence_report(
            research_id=args.research_id,
            topic=report["topic"],
            batch=batch,
            result=result,
        )
    )

    saved_path = engine.save_evidence_report(
        evidence_report
    )

    print("\n--- EVIDENCE TEXT ---\n")

    print(result.text)

    print("\n--- SEARCH QUERIES ---\n")

    for query in result.search_queries:

        print("-", query)

    print("\n--- SOURCES ---\n")

    for source in result.sources:

        print(f"Source #{source.id}")
        print("Title:", source.title)
        print("URL:", source.url)
        print("-" * 60)

    print("\n--- GROUNDING SUPPORTS ---\n")

    for index, support in enumerate(
        result.supports,
        start=1,
    ):

        print(f"Support #{index}")
        print("Text:", support.text)
        print("Source IDs:", support.source_ids)
        print("Start index:", support.start_index)
        print("End index:", support.end_index)
        print("-" * 60)

    print("\n--- API USAGE ---\n")

    print("Input tokens:", result.input_tokens)
    print("Output tokens:", result.output_tokens)
    print("Thinking tokens:", result.thinking_tokens)
    print("Total tokens:", result.total_tokens)
    print("Finish reason:", result.finish_reason)

    print("\n--- SUMMARY ---\n")

    print("Batch:", batch.batch_id)
    print("Claim IDs:", batch.claim_ids)
    print("Claims:", len(batch.claims))
    print("Sources:", len(result.sources))
    print("Supports:", len(result.supports))
    print("Queries:", len(result.search_queries))
    print("Saved:", saved_path)

    print("\nEvidence search integration: PASSED")


if __name__ == "__main__":

    setup_logger()

    try:
        main()

    finally:
        logger.complete()
