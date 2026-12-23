
import argparse

from collections import Counter
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from core.logger import setup_logger, logger

from engines.verification_assessment_input_validator import (
    AssessmentInputCheckpointValidator,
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
        description="Validate assessment input checkpoints"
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

    validator = AssessmentInputCheckpointValidator(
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
            PipelineStage.ASSESSMENT_INPUT,
        )
    )

    batch_ids = sorted(
        expected_ids | discovered_ids
    )

    results = [
        validator.validate_assessment_input(
            args.research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    table = Table(
        title="Assessment Input Checkpoint Validation"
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

    totals = Counter()
    observed_claim_ids = []

    for item in results:

        if item.status != CheckpointStatus.VALID:

            continue

        payload = validator.read_snapshot(
            item
        )

        quality_checkpoint = (
            validator.validate_source_quality(
                args.research_id,
                item.batch_id,
            )
        )

        assert (
            quality_checkpoint.status
            == CheckpointStatus.VALID
        )

        quality = validator.read_snapshot(
            quality_checkpoint
        )

        stats = (
            validator.assessment_input_builder
            .measure_payload(
                quality,
                payload,
            )
        )

        totals["claims"] += len(
            payload["claims"]
        )

        totals["sources"] += len(
            payload["sources"]
        )

        totals["supports"] += sum(
            len(claim["supports"])
            for claim in payload["claims"]
        )

        totals["quality_bytes"] += stats[
            "original_bytes"
        ]

        totals["input_bytes"] += stats[
            "payload_bytes"
        ]

        observed_claim_ids.extend(
            claim["claim_id"]
            for claim in payload["claims"]
        )

        assert (
            payload["independent_verification"]
            is False
        )

        for source in payload["sources"]:

            assert source["content_verified"] is False

            assert source["destination_verified"] is False

            assert source["peer_review_verified"] is False

            assert "url" not in source

    repeated = [
        validator.validate_assessment_input(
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

    print("\n--- ASSESSMENT INPUT TOTALS ---")

    for key, value in totals.items():

        print(key, value)

    saved_bytes = (
        totals["quality_bytes"]
        - totals["input_bytes"]
    )

    reduction = (
        saved_bytes
        / totals["quality_bytes"]
        * 100
    )

    print("Saved bytes:", saved_bytes)
    print("Reduction:", f"{reduction:.2f}%")

    if args.research_id == DEFAULT_RESEARCH_ID:

        assert len(results) == 4
        assert totals["claims"] == 17
        assert totals["sources"] == 106
        assert totals["supports"] == 203
        assert totals["quality_bytes"] == 200822
        assert totals["input_bytes"] == 134888

    print("\n--- FINAL STATUS ---")

    print("Assessment input validation: PASSED")
    print("Source quality dependency validation: PASSED")
    print("Deterministic rebuild: PASSED")
    print("Source references: PASSED")
    print("Support coverage: PASSED")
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
