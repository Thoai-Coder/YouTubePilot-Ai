
import argparse
import json
import re

from config.settings import settings
from core.logger import setup_logger, logger

from engines.evidence_mapping import (
    EvidenceMapper,
)


def main():

    parser = argparse.ArgumentParser(
        description="Evidence Mapping Test"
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

    args = parser.parse_args()

    if not re.fullmatch(
        r"[a-f0-9]{32}",
        args.research_id,
    ):

        raise ValueError(
            "Invalid research ID"
        )

    if args.batch < 1:

        raise ValueError(
            "Invalid batch ID"
        )

    input_path = (
        settings.storage_dir
        / "verification"
        / "evidence"
        / args.research_id
        / f"batch_{args.batch:03d}.json"
    )

    report = json.loads(
        input_path.read_text(
            encoding="utf-8"
        )
    )

    if (
        report["research_id"] != args.research_id
        or report["batch_id"] != args.batch
    ):

        raise ValueError(
            "Evidence checkpoint mismatch"
        )

    mapper = EvidenceMapper()

    result = mapper.map_report(report)

    print("\n--- MAPPED CLAIMS ---\n")

    for item in result["claims"]:

        claim = item["claim"]

        print(f'Claim #{claim["id"]}')
        print("Text:", claim["text"])
        print("Sources:", item["source_ids"])
        print("Supports:", len(item["supports"]))
        print("Evidence:", item["evidence_status"])
        print("Status:", item["status"])
        print("-" * 60)

    print("\n--- MAPPING STATISTICS ---\n")

    stats = result["statistics"]

    for key, value in stats.items():

        print(f"{key}: {value}")

    assert (
        stats["mapped_support_count"]
        + stats["unmapped_support_count"]
        + stats["duplicate_support_count"]
        == stats["original_support_count"]
    )

    print("\n--- UNMAPPED SUPPORTS ---\n")

    for item in result["unmapped_supports"]:

        print("Index:", item["support_index"])
        print("Reason:", item["reason"])
        print("Text:", item["support"]["text"])
        print("-" * 60)

    output_path = mapper.save_report(
        result
    )

    print("\nSaved:", output_path)

    if (
        stats["missing_claim_count"] == 0
        and stats["unmapped_support_count"] == 0
    ):

        print("\nEvidence mapping: PASSED")

    else:

        print("\nEvidence mapping: REVIEW REQUIRED")

    print("No API request was made.")


if __name__ == "__main__":

    setup_logger()

    try:
        main()

    finally:
        logger.complete()
