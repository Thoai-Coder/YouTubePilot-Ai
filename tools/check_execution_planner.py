import argparse
import hashlib
import shutil

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from loguru import logger
from rich.console import Console
from rich.table import Table

from config.settings import settings

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_report_validator import (
    ReportCheckpointValidator,
)

from engines.verification_execution_planner import (
    ExecutionPlanner,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    ExecutionAction,
    PipelineOptions,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)

REUSE = ExecutionAction.REUSE
EXECUTE = ExecutionAction.EXECUTE
BLOCKED = ExecutionAction.BLOCKED

BATCH_ORDER = ExecutionPlanner.BATCH_ORDER


def snapshot(storage_dir, research_id):

    inspector = CheckpointInspector(
        storage_dir=storage_dir
    )

    result = {}

    for checkpoint in inspector.inspect_research(
        research_id
    ):

        path = Path(checkpoint.path)

        if path.is_file():

            stat = path.stat()

            result[str(path)] = (
                hashlib.sha256(
                    path.read_bytes()
                ).hexdigest(),
                stat.st_size,
                stat.st_mtime_ns,
            )

    return result


def copy_checkpoints(
    source_root,
    target_root,
    research_id,
):

    inspector = CheckpointInspector(
        storage_dir=source_root
    )

    copied = 0

    for checkpoint in inspector.inspect_research(
        research_id
    ):

        path = Path(checkpoint.path)

        if not path.is_file():
            continue

        relative = path.relative_to(
            source_root
        )

        destination = target_root / relative

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        shutil.copy2(
            path,
            destination,
        )

        copied += 1

    return copied


def remove_checkpoint(
    inspector,
    research_id,
    stage,
    batch_id=None,
):

    path = inspector.get_checkpoint_path(
        research_id,
        stage,
        batch_id,
    )

    path.unlink()


def remove_report(
    inspector,
    research_id,
):

    remove_checkpoint(
        inspector,
        research_id,
        PipelineStage.REPORT,
    )


def remove_batch(
    inspector,
    research_id,
    batch_id,
):

    for stage in BATCH_ORDER:

        remove_checkpoint(
            inspector,
            research_id,
            stage,
            batch_id,
        )


def keep_only_research(
    inspector,
    research_id,
):

    for checkpoint in inspector.inspect_research(
        research_id
    ):

        if checkpoint.stage == PipelineStage.RESEARCH:
            continue

        Path(checkpoint.path).unlink(
            missing_ok=True
        )


def corrupt_checkpoint(
    inspector,
    research_id,
    stage,
    batch_id=None,
):

    path = inspector.get_checkpoint_path(
        research_id,
        stage,
        batch_id,
    )

    path.write_text(
        "{invalid json",
        encoding="utf-8",
    )


def build_plan(
    planner,
    research_id,
    allow_api=False,
    dry_run=False,
):

    return planner.build_plan(
        PipelineOptions(
            research_id=research_id,
            allow_api=allow_api,
            dry_run=dry_run,
        )
    )


def check_counts(
    plan,
    reuse,
    execute,
    blocked,
    api_stages,
):

    counts = Counter(
        item.action
        for item in plan.stages
    )

    assert counts[REUSE] == reuse, counts
    assert counts[EXECUTE] == execute, counts
    assert counts[BLOCKED] == blocked, counts

    assert len(plan.stages) == (
        reuse + execute + blocked
    )

    assert plan.api_stage_count == api_stages

    assert plan.blocked == (blocked > 0)

    assert plan.executable == (
        blocked == 0
        and not plan.options.dry_run
    )

    return (
        f"REUSE={reuse}, "
        f"EXECUTE={execute}, "
        f"BLOCKED={blocked}, "
        f"API={api_stages}"
    )


def check_action(
    plan,
    key,
    expected,
):

    actions = {
        item.checkpoint.key: item.action
        for item in plan.stages
    }

    assert actions[key] == expected


def run_scenario(
    scenario,
    planner,
    inspector,
    research_id,
):

    def plan(**kwargs):

        return build_plan(
            planner,
            research_id,
            **kwargs,
        )

    if scenario == "S01":

        return check_counts(
            plan(),
            23, 0, 0, 0,
        )

    if scenario == "S02":

        remove_report(
            inspector,
            research_id,
        )

        result = plan()

        check_action(
            result,
            "report",
            EXECUTE,
        )

        return check_counts(
            result,
            22, 1, 0, 0,
        )

    if scenario in {"S03", "S04"}:

        remove_report(
            inspector,
            research_id,
        )

        remove_checkpoint(
            inspector,
            research_id,
            PipelineStage.ASSESSMENT,
            4,
        )

        allowed = scenario == "S04"

        result = plan(
            allow_api=allowed
        )

        expected = (
            EXECUTE if allowed else BLOCKED
        )

        check_action(
            result,
            "assessment:004",
            expected,
        )

        check_action(
            result,
            "report",
            expected,
        )

        return check_counts(
            result,
            21,
            2 if allowed else 0,
            0 if allowed else 2,
            1 if allowed else 0,
        )

    if scenario in {"S05", "S06"}:

        remove_report(
            inspector,
            research_id,
        )

        remove_batch(
            inspector,
            research_id,
            4,
        )

        allowed = scenario == "S05"

        result = plan(
            allow_api=allowed
        )

        return check_counts(
            result,
            17,
            6 if allowed else 0,
            0 if allowed else 6,
            2 if allowed else 0,
        )

    if scenario == "S07":

        corrupt_checkpoint(
            inspector,
            research_id,
            PipelineStage.REPORT,
        )

        result = plan()

        assert (
            result.stages[-1].checkpoint.status
            == CheckpointStatus.INVALID
        )

        return check_counts(
            result,
            22, 0, 1, 0,
        )

    if scenario == "S08":

        corrupt_checkpoint(
            inspector,
            research_id,
            PipelineStage.EVIDENCE,
            1,
        )

        result = plan(
            allow_api=True
        )

        check_action(
            result,
            "evidence:001",
            BLOCKED,
        )

        check_action(
            result,
            "report",
            BLOCKED,
        )

        return check_counts(
            result,
            17, 0, 6, 0,
        )

    if scenario in {"S09", "S10"}:

        keep_only_research(
            inspector,
            research_id,
        )

        allowed = scenario == "S10"

        result = plan(
            allow_api=allowed
        )

        return check_counts(
            result,
            1,
            1 if allowed else 0,
            0 if allowed else 1,
            1 if allowed else 0,
        )

    if scenario == "S11":

        remove_checkpoint(
            inspector,
            research_id,
            PipelineStage.NORMALIZATION,
        )

        try:

            plan(allow_api=True)

        except ValueError as exc:

            assert (
                "Downstream checkpoints exist"
                in str(exc)
            )

            return "Orphan checkpoints rejected"

        raise AssertionError(
            "Orphan checkpoints accepted"
        )

    if scenario == "S12":

        original = inspector.get_checkpoint_path(
            research_id,
            PipelineStage.EVIDENCE,
            4,
        )

        unexpected = inspector.get_checkpoint_path(
            research_id,
            PipelineStage.EVIDENCE,
            5,
        )

        shutil.copy2(
            original,
            unexpected,
        )

        try:

            plan()

        except ValueError as exc:

            assert (
                "Unexpected batch checkpoints"
                in str(exc)
            )

            return "Unexpected batch rejected"

        raise AssertionError(
            "Unexpected batch accepted"
        )

    if scenario == "S13":

        changed_validator = (
            ReportCheckpointValidator(
                inspector=inspector,
                batch_size=3,
            )
        )

        changed_planner = ExecutionPlanner(
            validator=changed_validator
        )

        result = build_plan(
            changed_planner,
            research_id,
            allow_api=True,
        )

        assert result.blocked is True

        assert result.executable is False

        check_action(
            result,
            "report",
            BLOCKED,
        )

        return "Changed batch configuration blocked"

    if scenario == "S14":

        keep_only_research(
            inspector,
            research_id,
        )

        remove_checkpoint(
            inspector,
            research_id,
            PipelineStage.RESEARCH,
        )

        return check_counts(
            plan(allow_api=True),
            0, 0, 2, 0,
        )

    if scenario == "S15":

        remove_report(
            inspector,
            research_id,
        )

        result = plan(
            dry_run=True
        )

        assert result.executable is False

        return check_counts(
            result,
            22, 1, 0, 0,
        )

    if scenario == "S16":

        first = plan()
        second = plan()

        assert first == second

        return "Repeated plans are identical"

    raise ValueError(
        f"Unknown scenario: {scenario}"
    )


SCENARIOS = {
    "S01": "Complete pipeline",
    "S02": "Missing report",
    "S03": "Missing assessment / API denied",
    "S04": "Missing assessment / API allowed",
    "S05": "Missing batch / API allowed",
    "S06": "Missing batch / API denied",
    "S07": "Corrupted report",
    "S08": "Corrupted evidence",
    "S09": "Research only / API denied",
    "S10": "Research only / API allowed",
    "S11": "Orphan checkpoints",
    "S12": "Unexpected batch",
    "S13": "Changed batch configuration",
    "S14": "Missing research",
    "S15": "Dry-run protection",
    "S16": "Repeatability",
}


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    args = parser.parse_args()

    research_id = args.research_id

    console = Console()

    production_root = Path(
        settings.storage_dir
    ).resolve()

    before = snapshot(
        production_root,
        research_id,
    )

    assert len(before) == 23, (
        "Integration fixture requires "
        "23 production checkpoints"
    )

    table = Table(
        title="Execution Planner Integration"
    )

    table.add_column("ID")
    table.add_column("Scenario")
    table.add_column("Status")
    table.add_column("Result")

    passed = 0

    logger.disable("engines")

    try:

        with patch(
            "providers.llm.get_llm_provider",
            side_effect=AssertionError(
                "Unexpected API provider access"
            ),
        ) as api_guard:

            for scenario, description in (
                SCENARIOS.items()
            ):

                with TemporaryDirectory(
                    prefix="youtubepilot_planner_"
                ) as directory:

                    temporary_root = (
                        Path(directory) / "storage"
                    )

                    copied = copy_checkpoints(
                        production_root,
                        temporary_root,
                        research_id,
                    )

                    assert copied == 23

                    # storage_dir is a read-only
                    # property. Patch the class,
                    # not the settings instance.

                    with patch.object(
                        type(settings),
                        "storage_dir",
                        new=property(
                            lambda self: temporary_root
                        ),
                    ):

                        inspector = CheckpointInspector(
                            storage_dir=temporary_root
                        )

                        validator = (
                            ReportCheckpointValidator(
                                inspector=inspector,
                                batch_size=5,
                            )
                        )

                        planner = ExecutionPlanner(
                            validator=validator
                        )

                        result = run_scenario(
                            scenario,
                            planner,
                            inspector,
                            research_id,
                        )

                        table.add_row(
                            scenario,
                            description,
                            "[green]PASS[/green]",
                            result,
                        )

                        passed += 1

                        console.print(
                            f"[green]{scenario} PASS[/green]"
                        )

            api_guard.assert_not_called()

    finally:

        logger.enable("engines")

        after = snapshot(
            production_root,
            research_id,
        )

        assert before == after, (
            "Production checkpoint mutation detected"
        )

        console.print(
            "[green]Production immutability: PASS[/green]"
        )

    console.print(table)

    assert passed == len(SCENARIOS)

    console.print(
        f"\nScenarios: {passed}/{len(SCENARIOS)}"
    )

    console.print(
        "[green]API provider guard: PASS[/green]"
    )

    console.print(
        "[green]Temporary directory cleanup: PASS[/green]"
    )

    console.print(
        "[bold green]"
        "EXECUTION PLANNER INTEGRATION: PASS"
        "[/bold green]"
    )


if __name__ == "__main__":
    main()
