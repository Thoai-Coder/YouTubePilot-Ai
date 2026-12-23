
import argparse
import json
import re

from config.settings import settings
from core.logger import setup_logger, logger
from engines.source_quality import SourceQualityEngine
from engines.engine_checkpoint_store import save_engine_checkpoint
from engines.verification_checkpoint import CheckpointInspector
from engines.verification_pipeline_models import PipelineStage


def main():

    parser = argparse.ArgumentParser(
        description="Source Quality Assessment"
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

        raise ValueError("Invalid research ID")

    if args.batch < 1:

        raise ValueError("Invalid batch ID")

    base_dir = (
        settings.storage_dir
        / "verification"
    )

    filename = f"batch_{args.batch:03d}.json"

    input_path = (
        base_dir
        / "mapped"
        / args.research_id
        / filename
    )

    output_path = (
        base_dir
        / "quality"
        / args.research_id
        / filename
    )

    report = CheckpointInspector.decode_json(input_path.read_bytes())

    if (
        report["research_id"] != args.research_id
        or report["batch_id"] != args.batch
    ):

        raise ValueError(
            "Mapped checkpoint mismatch"
        )

    if output_path.exists():

        raise FileExistsError(output_path)

    engine = SourceQualityEngine()

    result = engine.assess_report(report)

    print("\n--- SOURCE CLASSIFICATION ---\n")

    for source in result["sources"]:

        quality = source["quality"]

        print(f'Source #{source["id"]}')
        print("Domain:", quality["domain"])
        print("Category:", quality["category"])
        print("Priority:", quality["review_priority"])
        print("Flags:", quality["flags"])
        print("-" * 60)

    print("\n--- CLAIM SOURCE PROFILES ---\n")

    for item in result["claims"]:

        profile = item["source_profile"]

        print(f'Claim #{item["claim"]["id"]}')
        print("Sources:", profile["source_count"])
        print("Categories:", profile["categories"])
        print("Priorities:", profile["priorities"])
        print("Status:", item["status"])
        print("-" * 60)

    print("\n--- SOURCE QUALITY SUMMARY ---\n")

    print(
        json.dumps(
            result["source_quality"],
            ensure_ascii=False,
            indent=2,
        )
    )

    assert len(result["sources"]) == len(
        report["sources"]
    )

    assert len(result["claims"]) == len(
        report["claims"]
    )

    save_engine_checkpoint(result, PipelineStage.SOURCE_QUALITY, settings.storage_dir)

    print("\nSaved:", output_path)

    print("\nSource classification: PASSED")

    print("Independent verification: PENDING")

    print("No API request was made.")


if __name__ == "__main__":

    setup_logger()

    try:
        main()

    finally:
        logger.complete()
