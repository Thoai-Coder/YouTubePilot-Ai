import argparse
import hashlib

from collections import Counter
from pathlib import Path

from loguru import logger
from rich.console import Console
from rich.table import Table

from engines.verification_report_validator import (
    ReportCheckpointValidator,
)

from engines.verification_pipeline_models import (
    CheckpointStatus,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def snapshot(validator, research_id):

    checkpoints = (
        validator.inspector.inspect_research(
            research_id
        )
    )

    result = {}

    for checkpoint in checkpoints:

        path = Path(checkpoint.path)

        if path.is_file():

            result[str(path)] = {
                "sha256": hashlib.sha256(
                    path.read_bytes()
                ).hexdigest(),
                "size": path.stat().st_size,
                "mtime_ns": path.stat().st_mtime_ns,
            }

    return result


def validate_all(validator, research_id):

    checkpoints = [
        validator.validate_research(
            research_id
        ),
        validator.validate_normalization(
            research_id
        ),
    ]

    normalization = checkpoints[-1]

    assert normalization.status == (
        CheckpointStatus.VALID
    )

    normalized = validator.read_snapshot(
        normalization
    )

    expected = validator.build_expected_batches(
        normalized
    )

    batch_ids = {
        batch.batch_id
        for batch in expected
    }

    discovered = set(
        validator.inspector.discover_all_batch_ids(
            research_id
        )
    )

    for batch_id in sorted(
        batch_ids | discovered
    ):

        for method in (
            validator.validate_evidence,
            validator.validate_mapping,
            validator.validate_source_quality,
            validator.validate_assessment_input,
            validator.validate_assessment,
        ):

            checkpoints.append(
                method(
                    research_id,
                    batch_id,
                )
            )

    checkpoints.append(
        validator.validate_report(
            research_id
        )
    )

    return checkpoints


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    args = parser.parse_args()

    console = Console()

    validator = ReportCheckpointValidator()

    before = snapshot(
        validator,
        args.research_id,
    )

    # Reduce repeated validation logs.
    logger.disable("engines")

    try:

        checkpoints = validate_all(
            validator,
            args.research_id,
        )

        table = Table(
            title="Verification Checkpoint Validation"
        )

        table.add_column("Stage")
        table.add_column("Batch")
        table.add_column("Status")

        for checkpoint in checkpoints:

            status = checkpoint.status.value

            color = (
                "green"
                if checkpoint.status
                == CheckpointStatus.VALID
                else "red"
            )

            table.add_row(
                checkpoint.stage.value,
                (
                    str(checkpoint.batch_id)
                    if checkpoint.batch_id is not None
                    else "-"
                ),
                f"[{color}]{status}[/{color}]",
            )

            if checkpoint.status != (
                CheckpointStatus.VALID
            ):

                console.print(
                    checkpoint.key,
                    checkpoint.reason,
                )

        console.print(table)

        counts = Counter(
            checkpoint.status.value
            for checkpoint in checkpoints
        )

        console.print(
            "\nTotal checkpoints:",
            len(checkpoints),
        )

        console.print(
            "Status counts:",
            dict(counts),
        )

        assert all(
            checkpoint.status
            == CheckpointStatus.VALID
            for checkpoint in checkpoints
        )

        assert len({
            checkpoint.key
            for checkpoint in checkpoints
        }) == len(checkpoints)

        console.print(
            "[green]Checkpoint validation: PASS[/green]"
        )

        repeated = validate_all(
            validator,
            args.research_id,
        )

        assert repeated == checkpoints

        console.print(
            "[green]Repeatability: PASS[/green]"
        )

        report = validator.report_store.load_report(
            args.research_id
        )

        assert report.manual_review_required is True

        assert report.publication_approved is False

        assert report.independent_verification is False

        assert all(
            claim.effective_script_action
            in {"review", "exclude"}
            for claim in report.claims
        )

        console.print(
            "[green]Safety policy: PASS[/green]"
        )

        console.print(
            "Claims:",
            len(report.claims),
        )

        console.print(
            "Sources:",
            len(report.sources),
        )

        console.print(
            "Batches:",
            len(report.batches),
        )

        # Simulate a changed batch configuration.

        changed = ReportCheckpointValidator(
            batch_size=3
        )

        changed_report = changed.validate_report(
            args.research_id
        )

        assert changed_report.status == (
            CheckpointStatus.STALE
        )

        console.print(
            "Changed batch size:",
            changed_report.status.value,
        )

        console.print(
            "[green]Stale configuration: PASS[/green]"
        )

        after = snapshot(
            validator,
            args.research_id,
        )

        assert before == after

        console.print(
            "[green]Checkpoint immutability: PASS[/green]"
        )

        console.print(
            "\n[bold green]"
            "REPORT VALIDATION INTEGRATION: PASS"
            "[/bold green]"
        )

    finally:

        logger.enable("engines")


if __name__ == "__main__":
    main()
