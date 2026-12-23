
import argparse

from collections import Counter
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from core.logger import setup_logger, logger

from engines.verification_evidence_validator import (
    EvidenceCheckpointValidator,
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
        description="Validate evidence checkpoints"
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

    validator = EvidenceCheckpointValidator(
        batch_size=args.batch_size
    )

    console = Console()

    before = validator.inspector.inspect_research(
        args.research_id
    )

    snapshots = {}

    for item in before:

        if item.status == CheckpointStatus.PRESENT:

            path = Path(item.path)

            snapshots[item.key] = (
                item.sha256,
                path.stat().st_mtime_ns,
            )

    research = validator.validate_research(
        args.research_id
    )

    normalization = validator.validate_normalization(
        args.research_id
    )

    assert research.status == CheckpointStatus.VALID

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
            PipelineStage.EVIDENCE,
        )
    )

    batch_ids = sorted(
        expected_ids | discovered_ids
    )

    results = [
        validator.validate_evidence(
            args.research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    table = Table(
        title="Evidence Checkpoint Validation"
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
        validator.validate_evidence(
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
    print("Batch size:", validator.batch_size)
    print("Expected batches:", sorted(expected_ids))
    print("Discovered batches:", sorted(discovered_ids))

    for status in CheckpointStatus:

        print(
            f"{status.value}:",
            statistics[status.value],
        )

    print("\n--- VALID EVIDENCE TOTALS ---")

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

    if args.research_id == DEFAULT_RESEARCH_ID:

        assert len(results) == 4
        assert totals["claim_count"] == 17
        assert totals["source_count"] == 112
        assert totals["support_count"] == 203
        assert totals["query_count"] == 22

    print("\n--- FINAL STATUS ---")

    print("Evidence content validation: PASSED")
    print("Batch dependency validation: PASSED")
    print("Global claim coverage: PASSED")
    print("Repeated validation: PASSED")
    print("Checkpoint immutability: PASSED")

    print("Historical batch plan: NOT PERSISTED")
    print("Independent verification: NOT PERFORMED")

    print("No checkpoint was modified.")
    print("No API request was made.")


if __name__ == "__main__":

    setup_logger()

    try:

        main()

    finally:

        logger.complete()
