
import argparse

from collections import Counter
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_report_validator import (
    ReportCheckpointValidator,
)
from engines.verification_execution_planner import ExecutionPlanner

from engines.verification_pipeline_models import (
    CheckpointStatus,
    PipelineOptions,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def main():

    parser = argparse.ArgumentParser(
        description="Inspect verification checkpoints"
    )

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    args = parser.parse_args()

    console = Console()

    inspector = CheckpointInspector()

    validator = ReportCheckpointValidator(
        inspector=inspector,
    )

    checkpoints = inspector.inspect_research(
        args.research_id
    )

    table = Table(
        title="Verification Checkpoint Inspection"
    )

    table.add_column("Stage")
    table.add_column("Status")
    table.add_column("SHA256")
    table.add_column("Reason")

    colors = {
        CheckpointStatus.PRESENT: "yellow",
        CheckpointStatus.MISSING: "dim",
        CheckpointStatus.INVALID: "red",
        CheckpointStatus.VALID: "green",
        CheckpointStatus.STALE: "yellow",
    }

    snapshots = {}

    for item in checkpoints:

        table.add_row(
            item.key,
            Text(
                item.status.value,
                style=colors[item.status],
            ),
            (
                item.sha256[:16] + "..."
                if item.sha256
                else "-"
            ),
            Text(item.reason),
        )

        path = Path(item.path)

        if (
            item.status == CheckpointStatus.PRESENT
        ):

            data = path.read_bytes()

            assert (
                inspector.calculate_hash(data)
                == item.sha256
            )

            snapshots[item.key] = (
                item.sha256,
                path.stat().st_mtime_ns,
            )

    console.print(table)

    statistics = Counter(
        item.status.value
        for item in checkpoints
    )

    print("\n--- CHECKPOINT STATISTICS ---\n")

    print("Research ID:", args.research_id)
    print("Total checkpoints:", len(checkpoints))

    for status in CheckpointStatus:

        print(
            f"{status.value}:",
            statistics[status.value],
        )

    batch_ids = (
        inspector.discover_all_batch_ids(
            args.research_id
        )
    )

    print("Discovered batch IDs:", batch_ids)

    repeated = inspector.inspect_research(
        args.research_id
    )

    assert repeated == checkpoints

    for item in repeated:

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

    if args.research_id == DEFAULT_RESEARCH_ID:

        assert len(checkpoints) == 23

        assert statistics["present"] == 23

        assert statistics["missing"] == 0

        assert statistics["invalid"] == 0

        assert batch_ids == [1, 2, 3, 4]

    assert statistics["valid"] == 0

    plan = ExecutionPlanner(validator).build_plan(PipelineOptions(research_id=args.research_id))
    results = [stage.checkpoint for stage in plan.stages]

    for item in results:

        print(
            f"{item.key}: {item.status.value}"
        )

        if item.status != CheckpointStatus.VALID:

            raise AssertionError(
                f"Checkpoint {item.key} did not "
                f"pass content validation"
            )

    if plan.stages[-1].checkpoint.stage.value != "report" or plan.blocked:
        raise AssertionError("Verification checkpoints are incomplete")

    print("\n--- FINAL STATUS ---\n")

    print("Checkpoint discovery: PASSED")
    print("JSON and identity validation: PASSED")
    print("SHA256 calculation: PASSED")
    print("Repeated inspection: PASSED")
    print("Checkpoint immutability: PASSED")
    print(f"Content and dependency validation: {len(results)}/{len(results)} PASSED")

    print("No checkpoint was modified.")
    print("No API request was made.")


if __name__ == "__main__":

    main()
