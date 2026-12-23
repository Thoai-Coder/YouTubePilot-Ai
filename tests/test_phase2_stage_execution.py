import argparse
import shutil
from pathlib import Path

import pytest

from config.settings import settings
from engines.phase2_stages import registry
from engines.verification_checkpoint import CheckpointInspector
from engines.verification_checkpoint_writer import AtomicCheckpointWriter
from engines.verification_execution_planner import ExecutionPlanner
from engines.verification_pipeline_models import (
    CheckpointStatus,
    ExecutionAction,
    PipelineOptions,
    PipelineStage,
)
from engines.verification_report_validator import ReportCheckpointValidator


RESEARCH_ID = "d9abcfa942754eadba2f0cee88dacd31"


@pytest.fixture

def phase2_storage(tmp_path):
    root = tmp_path / "storage"
    shutil.copytree(settings.storage_dir / "research", root / "research")
    shutil.copytree(settings.storage_dir / "verification", root / "verification")
    return root


def prepared_mapping(root):
    validator = ReportCheckpointValidator(
        inspector=CheckpointInspector(storage_dir=root)
    )
    options = PipelineOptions(research_id=RESEARCH_ID, allow_api=False)
    plan = ExecutionPlanner(validator).build_plan(options)
    item = next(
        stage
        for stage in plan.stages
        if stage.checkpoint.stage == PipelineStage.MAPPING
        and stage.checkpoint.batch_id == 1
    )
    return validator, options, item


def test_stage_executor_creates_checkpoint_and_resume_reuses_it(phase2_storage):
    root = phase2_storage
    validator, options, original = prepared_mapping(root)
    target = Path(original.checkpoint.path)
    target.unlink()

    planner = ExecutionPlanner(validator)
    planned = planner.build_plan(options)
    item = next(
        stage
        for stage in planned.stages
        if stage.checkpoint.stage == PipelineStage.MAPPING
        and stage.checkpoint.batch_id == 1
    )
    assert item.action == ExecutionAction.EXECUTE
    assert item.checkpoint.status == CheckpointStatus.MISSING

    executor = registry(AtomicCheckpointWriter)[PipelineStage.MAPPING](validator)
    first = executor.run(options, item)
    assert first.successful
    assert first.checkpoint.status == CheckpointStatus.VALID
    assert target.is_file()
    saved_hash = first.checkpoint.sha256

    resumed_plan = planner.build_plan(options)
    resumed = next(
        stage
        for stage in resumed_plan.stages
        if stage.checkpoint.stage == PipelineStage.MAPPING
        and stage.checkpoint.batch_id == 1
    )
    assert resumed.action == ExecutionAction.REUSE
    second = executor.run(options, resumed)
    assert second.reused
    assert second.checkpoint.sha256 == saved_hash


def test_stage_executor_failure_leaves_missing_target_and_can_retry(phase2_storage):
    validator, options, original = prepared_mapping(phase2_storage)
    target = Path(original.checkpoint.path)
    target.unlink()

    class FailOnceWriter:
        calls = 0

        @classmethod
        def write(cls, path, payload):
            cls.calls += 1
            if cls.calls == 1:
                raise OSError("simulated checkpoint write failure")
            return AtomicCheckpointWriter.write(path, payload)

    planner = ExecutionPlanner(validator)
    first_plan = planner.build_plan(options)
    first_item = next(
        stage
        for stage in first_plan.stages
        if stage.checkpoint.stage == PipelineStage.MAPPING
        and stage.checkpoint.batch_id == 1
    )
    executor = registry(FailOnceWriter)[PipelineStage.MAPPING](validator)
    first = executor.run(options, first_item)
    assert first.failed
    assert first.checkpoint.status == CheckpointStatus.MISSING
    assert not target.exists()

    retry_plan = planner.build_plan(options)
    retry_item = next(
        stage
        for stage in retry_plan.stages
        if stage.checkpoint.stage == PipelineStage.MAPPING
        and stage.checkpoint.batch_id == 1
    )
    assert retry_item.action == ExecutionAction.EXECUTE
    retried = executor.run(options, retry_item)
    assert retried.successful
    assert retried.checkpoint.status == CheckpointStatus.VALID
    assert target.is_file()


def test_script_cli_is_integrated_and_generation_requires_explicit_api_permission():
    from cli.authoring import register_authoring_commands

    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    register_authoring_commands(commands)

    review = parser.parse_args(["script", "review", "--research-id", RESEARCH_ID])
    assert (review.command, review.script_command) == ("script", "review")
    imported = parser.parse_args([
        "script", "import", "--research-id", RESEARCH_ID, "--file", "draft.json"
    ])
    assert imported.import_script == "draft.json"

    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["script", "generate", "--research-id", RESEARCH_ID])
    assert exc.value.code == 2

    generated = parser.parse_args([
        "script", "generate", "--research-id", RESEARCH_ID, "--allow-api"
    ])
    assert generated.allow_api is True
