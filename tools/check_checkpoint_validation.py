
import argparse

from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from core.logger import setup_logger, logger

from engines.verification_checkpoint_validator import (
    CheckpointValidator,
)

from engines.verification_pipeline_models import (
    CheckpointStatus,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def main():

    parser = argparse.ArgumentParser(
        description="Validate verification checkpoints"
    )

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    args = parser.parse_args()

    console = Console()

    validator = CheckpointValidator()

    before = (
        validator.inspector.inspect_research(
            args.research_id
        )
    )

    snapshots = {}

    for item in before:

        if item.status == CheckpointStatus.PRESENT:

            path = Path(item.path)

            snapshots[item.key] = (
                item.sha256,
                path.stat().st_mtime_ns,
            )

    results = [
        validator.validate_research(
            args.research_id
        ),
        validator.validate_normalization(
            args.research_id
        ),
    ]

    table = Table(
        title="Checkpoint Content Validation"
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

    repeated = [
        validator.validate_research(
            args.research_id
        ),
        validator.validate_normalization(
            args.research_id
        ),
    ]

    assert repeated == results

    after = (
        validator.inspector.inspect_research(
            args.research_id
        )
    )

    assert before == after

    for item in after:

        if item.key not in snapshots:

            continue

        expected_hash, expected_mtime = (
            snapshots[item.key]
        )

        path = Path(item.path)

        assert item.sha256 == expected_hash

        assert (
            path.stat().st_mtime_ns
            == expected_mtime
        )

    valid_count = sum(
        item.status == CheckpointStatus.VALID
        for item in results
    )

    print("\n--- VALIDATION STATISTICS ---")

    print("Research ID:", args.research_id)
    print("Stages checked:", len(results))
    print("Valid stages:", valid_count)

    for item in results:

        print(
            f"{item.key}: {item.status.value}"
        )

    assert valid_count == 2

    print("\n--- FINAL STATUS ---")

    print("Research validation: PASSED")
    print("Normalization validation: PASSED")
    print("Dependency checks: PASSED")
    print("Repeated validation: PASSED")
    print("Checkpoint immutability: PASSED")

    print("Historical provenance: NOT VERIFIED")
    print("Independent verification: NOT PERFORMED")

    print("No checkpoint was modified.")
    print("No API request was made.")


if __name__ == "__main__":

    setup_logger()

    try:

        main()

    finally:

        logger.complete()
