
import argparse

from collections import Counter
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from core.logger import setup_logger, logger

from engines.verification_mapping_validator import (
    MappingCheckpointValidator,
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
        description="Validate mapping checkpoints"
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

    validator = MappingCheckpointValidator(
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

    assert (
        normalization.status
        == CheckpointStatus.VALID
    )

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
            PipelineStage.MAPPING,
        )
    )

    batch_ids = sorted(
        expected_ids | discovered_ids
    )

    results = [
        validator.validate_mapping(
            args.research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    table = Table(
        title="Mapping Checkpoint Validation"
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

    statistics = Counter(
        item.status.value
        for item in results
    )

    totals = Counter()
    observed_claim_ids = []

    for item in results:

        if item.status != CheckpointStatus.VALID:

            continue

        payload = validator.read_snapshot(item)

        totals.update(payload["statistics"])

        observed_claim_ids.extend(
            payload["claim_ids"]
        )

    repeated = [
        validator.validate_mapping(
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
            statistics[status.value],
        )

    print("\n--- VALID MAPPING TOTALS ---")

    for key, value in totals.items():

        print(f"{key}: {value}")

    assert expected_ids == discovered_ids
    assert statistics["valid"] == len(batches)

    expected_claim_ids = {
        claim["id"]
        for claim in normalized["claims"]
    }

    assert set(observed_claim_ids) == expected_claim_ids

    assert (
        len(observed_claim_ids)
        == len(set(observed_claim_ids))
    )

    assert totals["missing_claim_count"] == 0
    assert totals["unmapped_support_count"] == 0

    if args.research_id == DEFAULT_RESEARCH_ID:

        assert len(results) == 4
        assert totals["claim_count"] == 17
        assert totals["grounded_claim_count"] == 17
        assert totals["original_source_count"] == 112
        assert totals["unique_source_count"] == 106
        assert totals["duplicate_source_count"] == 6
        assert totals["original_support_count"] == 203
        assert totals["mapped_support_count"] == 203
        assert totals["duplicate_support_count"] == 0

    print("\n--- FINAL STATUS ---")

    print("Mapping content validation: PASSED")
    print("Evidence dependency validation: PASSED")
    print("Deterministic rebuild: PASSED")
    print("Support offset validation: PASSED")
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
