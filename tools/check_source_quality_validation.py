
import argparse

from collections import Counter
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from core.logger import setup_logger, logger

from engines.verification_source_quality_validator import (
    SourceQualityCheckpointValidator,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def main():

    parser = argparse.ArgumentParser(
        description="Validate source quality checkpoints"
    )

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=None,
    )

    args = parser.parse_args()

    validator = SourceQualityCheckpointValidator(
        batch_size=args.batch_size,
    )

    console = Console()

    before = validator.inspector.inspect_research(
        args.research_id
    )

    snapshots = {
        item.key: (
            item.sha256,
            Path(item.path).stat().st_mtime_ns,
        )
        for item in before
        if item.status == CheckpointStatus.PRESENT
    }

    normalization = validator.validate_normalization(
        args.research_id
    )

    assert normalization.status == CheckpointStatus.VALID

    normalized = validator.read_snapshot(
        normalization
    )

    batches = validator.build_expected_batches(
        normalized
    )

    expected_ids = {
        batch.batch_id
        for batch in batches
    }

    discovered_ids = set(
        validator.inspector.discover_batch_ids(
            args.research_id,
            PipelineStage.SOURCE_QUALITY,
        )
    )

    batch_ids = sorted(
        expected_ids | discovered_ids
    )

    results = [
        validator.validate_source_quality(
            args.research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    table = Table(
        title="Source Quality Checkpoint Validation"
    )

    table.add_column("Stage")
    table.add_column("Status")
    table.add_column("Reason")

    for item in results:

        table.add_row(
            item.key,
            Text(
                item.status.value,
                style=(
                    "green"
                    if item.status == CheckpointStatus.VALID
                    else "yellow"
                ),
            ),
            Text(item.reason),
        )

    console.print(table)

    statuses = Counter(
        item.status.value
        for item in results
    )

    categories = Counter()
    priorities = Counter()
    flags = Counter()

    observed_claim_ids = []

    source_count = 0

    for item in results:

        if item.status != CheckpointStatus.VALID:

            continue

        payload = validator.read_snapshot(
            item
        )

        observed_claim_ids.extend(
            payload["claim_ids"]
        )

        for source in payload["sources"]:

            quality = source["quality"]

            categories[quality["category"]] += 1

            priorities[
                quality["review_priority"]
            ] += 1

            flags.update(
                quality["flags"]
            )

            source_count += 1

            assert quality["content_verified"] is False

            assert quality["destination_verified"] is False

            assert quality["peer_review_verified"] is False

        for claim in payload["claims"]:

            assert (
                claim["source_profile"][
                    "independent_verification"
                ] is False
            )

    repeated = [
        validator.validate_source_quality(
            args.research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    assert repeated == results

    after = validator.inspector.inspect_research(
        args.research_id
    )

    assert before == after

    for item in after:

        if item.key not in snapshots:

            continue

        expected_hash, expected_mtime = (
            snapshots[item.key]
        )

        assert item.sha256 == expected_hash

        assert (
            Path(item.path).stat().st_mtime_ns
            == expected_mtime
        )

    print("\n--- VALIDATION STATISTICS ---")

    print("Research ID:", args.research_id)
    print("Expected batches:", sorted(expected_ids))
    print("Discovered batches:", sorted(discovered_ids))

    for status in CheckpointStatus:

        print(
            f"{status.value}:",
            statuses[status.value],
        )

    print("\n--- SOURCE QUALITY TOTALS ---")

    print("Claims:", len(observed_claim_ids))
    print("Source records:", source_count)

    print("\nCategories:")

    for key, value in categories.most_common():

        print(key, value)

    print("\nPriorities:")

    for key, value in priorities.most_common():

        print(key, value)

    print("\nFlags:")

    for key, value in flags.most_common():

        print(key, value)

    assert expected_ids == discovered_ids

    assert statuses["valid"] == len(batches)

    expected_claim_ids = {
        claim["id"]
        for claim in normalized["claims"]
    }

    assert set(observed_claim_ids) == expected_claim_ids

    assert len(observed_claim_ids) == len(
        set(observed_claim_ids)
    )

    assert sum(categories.values()) == source_count
    assert sum(priorities.values()) == source_count

    if args.research_id == DEFAULT_RESEARCH_ID:

        assert len(results) == 4
        assert len(observed_claim_ids) == 17
        assert source_count == 106

        assert priorities == {
            "high": 36,
            "medium": 13,
            "review": 57,
        }

        assert categories["unknown"] == 41

        assert flags == {
            "destination_domain_unverified": 106,
            "source_type_unknown": 41,
            "original_source_required": 19,
            "peer_review_not_confirmed": 4,
            "potential_conflict_of_interest": 2,
        }

    print("\n--- FINAL STATUS ---")

    print("Source quality validation: PASSED")
    print("Mapping dependency validation: PASSED")
    print("Deterministic rebuild: PASSED")
    print("Safety flags: PASSED")
    print("Global claim coverage: PASSED")
    print("Repeated validation: PASSED")
    print("Checkpoint immutability: PASSED")

    print("Independent verification: NOT PERFORMED")
    print("No checkpoint was modified.")
    print("No API request was made.")


if __name__ == "__main__":

    setup_logger()

    try:

        main()

    finally:

        logger.complete()
