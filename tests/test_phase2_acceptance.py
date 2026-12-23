"""Offline acceptance against copies of the saved research, never the originals."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from config.settings import settings
from engines.phase2_author import template, workflow, ReviewError
from engines.phase2_pipeline import Phase2Pipeline, Phase2PipelineError
from engines.phase2_stages import registry
from engines.script_contract import load_script_bundle, load_approved_script, save_approval
from engines.verification_checkpoint import CheckpointInspector
from engines.verification_checkpoint_writer import AtomicCheckpointWriter
from engines.verification_execution_planner import ExecutionPlanner
from engines.verification_models import ClaimNormalizationResult
from engines.verification_pipeline_models import PipelineOptions, PipelineStage as Stage, ExecutionAction
from engines.verification_report_validator import ReportCheckpointValidator
from providers.llm_providers.base import LLMResponse
from providers.llm_providers.grounding import GroundedResponse, GroundingSource, GroundingSupport


PROJECT = Path(__file__).resolve().parents[1]
RID = "d9abcfa942754eadba2f0cee88dacd31"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    root = tmp_path / "storage"
    for name in ("research", "verification"):
        shutil.copytree(PROJECT / "storage" / name, root / name)
    monkeypatch.setattr(type(settings), "storage_dir", property(lambda self: root))
    return root, ReportCheckpointValidator(inspector=CheckpointInspector(storage_dir=root))


def plan_item(validator, stage):
    plan = ExecutionPlanner(validator).build_plan(PipelineOptions(research_id=RID, allow_api=True))
    return next(item for item in plan.stages
                if item.checkpoint.stage == stage and item.checkpoint.batch_id in (None, 1))


@pytest.mark.parametrize("stage", list(Stage)[1:])
def test_every_stage_creates_new_checkpoint_and_reuses(isolated, monkeypatch, stage):
    root, validator = isolated
    original = plan_item(validator, stage)
    path = Path(original.checkpoint.path)
    saved = json.loads(path.read_bytes())
    if stage == Stage.NORMALIZATION:
        fields = ("text", "candidate_ids", "category", "priority", "search_query")
        result = ClaimNormalizationResult.model_validate(dict(
            claims=[{key: row[key] for key in fields} for row in saved["claims"]],
            discarded_candidate_ids=saved["discarded_candidate_ids"],
        ))
        monkeypatch.setattr(validator.verification_engine, "normalize_claims", Mock(return_value=result))
        # Normalization can only start without pre-existing downstream artifacts.
        shutil.rmtree(root / "verification")
    else:
        path.unlink()
    if stage == Stage.EVIDENCE:
        response = GroundedResponse(
            text=saved["evidence_text"], provider="mock", model="offline", finish_reason="STOP",
            search_queries=saved["search_queries"],
            sources=[GroundingSource(**row) for row in saved["sources"]],
            supports=[GroundingSupport(**row) for row in saved["supports"]],
        )
        monkeypatch.setattr(validator.evidence_engine, "search_batch", Mock(return_value=response))
    elif stage == Stage.ASSESSMENT:
        from engines.assessment import AssessmentEngine
        from engines.assessment_models import BatchAssessmentResult
        fields = set(BatchAssessmentResult.model_fields["assessments"].annotation.__args__[0].model_fields)
        result = BatchAssessmentResult.model_validate(dict(
            assessments=[{key: value for key, value in row.items() if key in fields}
                         for row in saved["assessments"]],
        ))
        monkeypatch.setattr(AssessmentEngine, "assess_batch", Mock(return_value=(
            result, LLMResponse(text="{}", provider="mock", model="offline", finish_reason="STOP"),
        )))
    paid = Mock(side_effect=lambda operation, *args, **kwargs: operation(*args, **kwargs))
    executor = registry(AtomicCheckpointWriter, paid)[stage](validator)
    options = PipelineOptions(research_id=RID, allow_api=True)
    item = plan_item(validator, stage)
    assert item.action == ExecutionAction.EXECUTE
    result = executor.run(options, item)
    assert result.successful, result.model_dump()
    assert path.is_file()
    resumed = executor.run(options, plan_item(validator, stage))
    assert resumed.reused
    assert resumed.checkpoint.sha256 == result.checkpoint.sha256
    assert paid.call_count == int(stage in (Stage.NORMALIZATION, Stage.EVIDENCE, Stage.ASSESSMENT))


def test_pipeline_rebuilds_offline_tail_and_resumes_after_failure(isolated):
    root, validator = isolated
    plan = ExecutionPlanner(validator).build_plan(PipelineOptions(research_id=RID))
    removed = []
    for item in plan.stages:
        cp = item.checkpoint
        if cp.stage == Stage.REPORT or (cp.batch_id == 1 and cp.stage in (
                Stage.MAPPING, Stage.SOURCE_QUALITY, Stage.ASSESSMENT_INPUT, Stage.ASSESSMENT)):
            path = Path(cp.path)
            removed.append((path, path.read_bytes()))
            path.unlink()
    # Restore only saved AI assessment, after recomputing its deterministic inputs.
    class FailOnceWriter:
        failed = False

        @classmethod
        def write(cls, path, payload):
            if not cls.failed:
                cls.failed = True
                raise OSError("simulated disk failure")
            return AtomicCheckpointWriter.write(path, payload)

    pipeline = Phase2Pipeline(validator, writer=FailOnceWriter)
    # Without API permission no output is created for an incomplete AI tail.
    with pytest.raises(Phase2PipelineError, match="Blocked"):
        pipeline.run(PipelineOptions(research_id=RID))
    from engines.assessment import AssessmentEngine
    from engines.assessment_models import BatchAssessmentResult, ClaimAssessment
    assessment = json.loads(next(data for path, data in removed if "assessment/" in str(path)))
    result = BatchAssessmentResult(assessments=[ClaimAssessment.model_validate(
        {key: row[key] for key in ClaimAssessment.model_fields}) for row in assessment["assessments"]])
    from unittest.mock import patch
    with patch.object(AssessmentEngine, "assess_batch", return_value=(
            result, LLMResponse(text="{}", provider="mock", model="offline", finish_reason="STOP"))):
        paid = Mock(side_effect=lambda operation, **kwargs: operation(**kwargs))
        pipeline = Phase2Pipeline(validator, writer=FailOnceWriter, paid=paid)
        options = PipelineOptions(research_id=RID, allow_api=True)
        with pytest.raises(Phase2PipelineError, match="failed"):
            pipeline.run(options)
        complete = pipeline.run(options)
        hashes = {item.checkpoint.key: item.checkpoint.sha256 for item in complete.stages}
        assert len(hashes) == 23
        pipeline.run(options)
        assert paid.call_count == 1
        assert hashes == {item.checkpoint.key: item.checkpoint.sha256
                          for item in pipeline.run(options).stages}


def test_pipeline_dry_run_has_no_writes_or_calls(isolated):
    root, validator = isolated
    path = Path(plan_item(validator, Stage.REPORT).checkpoint.path)
    path.unlink()
    paid = Mock(side_effect=AssertionError("API must not run"))
    plan = Phase2Pipeline(validator, paid=paid).run(PipelineOptions(research_id=RID, dry_run=True))
    assert not path.exists()
    assert plan.stages[-1].action == ExecutionAction.EXECUTE
    paid.assert_not_called()


@pytest.fixture
def draft_bundle(isolated, tmp_path):
    root, validator = isolated
    cp = validator.validate_report(RID)
    report = validator.validate_report_payload(validator.read_snapshot(cp), RID)
    form = template(report, cp.sha256)
    form["reviewer"] = "Offline acceptance tester"
    for index, row in enumerate(form["claims"]):
        row["decision"] = "approve" if index == 0 else "exclude"
        if index == 0:
            row.update(approved_text=row["original"], evidence="Synthetic test decision, not production approval")
    review_path = root / "scripts" / RID / cp.sha256 / "review.json"
    AtomicCheckpointWriter.write(review_path, form)
    # Vietnamese fixture exercises duration/encoding, not editorial quality.
    draft = dict(sections=[dict(part=part, text=(part + " " + "Đại dương cần được nghiên cứu thận trọng. " * 66),
                                claim_ids=[form["claims"][0]["id"]]) for part in ("intro", "body", "outro")])
    source = tmp_path / "draft.json"
    source.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    args = argparse.Namespace(review=False, generate=False, import_script=str(source))
    paid = Mock(side_effect=AssertionError("API must not run"))
    workflow(root, report, cp.sha256, 600, args, AtomicCheckpointWriter, paid)
    script = next((root / "scripts").rglob("script.json"))
    return script, (root, report, cp.sha256, 600, args, AtomicCheckpointWriter, paid)


def test_script_handoff_requires_separate_section_review_and_detects_changes(draft_bundle):
    script, params = draft_bundle
    bundle, _ = load_script_bundle(script)
    assert bundle.target_seconds == 600
    with pytest.raises(FileNotFoundError):
        load_approved_script(script)
    path = save_approval(script, "Test reviewer", ["Checked approved claims only"] * len(bundle.sections))
    assert path.name == "script_approval.json"
    assert load_approved_script(script)[1].publication_approved is False
    with pytest.raises(FileExistsError):
        save_approval(script, "Test reviewer", ["Checked"] * len(bundle.sections))
    before = script.read_bytes()
    workflow(*params)
    assert script.read_bytes() == before
    script.write_bytes(before + b"\n")
    with pytest.raises(ValueError, match="provenance"):
        load_approved_script(script)


@pytest.mark.parametrize("field", ["approved_claims", "estimated_seconds"])
def test_workflow_rejects_tampered_saved_metadata(draft_bundle, field):
    script, params = draft_bundle
    data = json.loads(script.read_bytes())
    data[field] = {"1": "Changed"} if field == "approved_claims" else 601
    script.write_text(json.dumps(data))
    with pytest.raises(ReviewError):
        workflow(*params)
    with pytest.raises(ValueError):
        load_script_bundle(script)


def test_cli_entrypoint_help_runs():
    proc = subprocess.run([sys.executable, str(PROJECT / "main.py"), "--help"],
                          cwd=PROJECT, capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, proc.stderr
    assert "verify" in proc.stdout and "script" in proc.stdout


def test_fresh_pipeline_from_research_only_with_offline_provider(isolated, monkeypatch):
    """Exercise real engines and validators, replacing only the external LLM."""
    root, validator = isolated
    normalized = json.loads((root / "verification" / "normalized" / f"{RID}.json").read_bytes())
    evidence = [json.loads(path.read_bytes()) for path in sorted(
        (root / "verification" / "evidence" / RID).glob("*.json"))]
    shutil.rmtree(root / "verification")

    class OfflineProvider:
        calls = []
        evidence_index = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def generate(self, *, prompt, operation, **kwargs):
            self.calls.append(operation)
            if operation == "claim_normalization":
                fields = ("text", "candidate_ids", "category", "priority", "search_query")
                payload = dict(claims=[{key: row[key] for key in fields} for row in normalized["claims"]],
                               discarded_candidate_ids=normalized["discarded_candidate_ids"])
            else:
                assert operation == "fact_assessment"
                data = json.loads(prompt.split("ASSESSMENT_PAYLOAD:\n", 1)[1])
                payload = dict(assessments=[dict(
                    claim_id=row["claim_id"], status="unverified", confidence="low",
                    explanation="Offline mock, no independent verification performed.",
                    limitations=["Synthetic mock assessment; not evidence."], script_action="review",
                ) for row in data["claims"]])
            return LLMResponse(text=json.dumps(payload), provider="mock", model="offline", finish_reason="STOP")

        def research(self, **kwargs):
            self.calls.append("evidence_search")
            data = evidence[self.evidence_index]
            self.evidence_index += 1
            return GroundedResponse(
                text=data["evidence_text"], provider="mock", model="offline", finish_reason="STOP",
                search_queries=data["search_queries"],
                sources=[GroundingSource(**row) for row in data["sources"]],
                supports=[GroundingSupport(**row) for row in data["supports"]],
            )

    provider = OfflineProvider()
    for module in ("engines.verification", "engines.evidence", "engines.assessment"):
        monkeypatch.setattr(module + ".get_llm_provider", lambda: provider)
    paid = Mock(side_effect=lambda operation, **kwargs: operation(**kwargs))
    pipeline = Phase2Pipeline(validator, paid=paid)
    options = PipelineOptions(research_id=RID, allow_api=True)
    plan = pipeline.run(options)
    assert len(plan.stages) == 23
    assert all(item.action == ExecutionAction.REUSE for item in plan.stages)
    assert len(provider.calls) == paid.call_count == 9
    report = validator.report_store.load_report(RID)
    assert len(report.claims) == 17
    assert all(row.effective_script_action in ("review", "exclude") for row in report.claims)
    assert report.publication_approved is False
    pipeline.run(options)
    assert paid.call_count == 9


def test_generator_uses_only_approved_input_and_resumes_without_api(draft_bundle, monkeypatch):
    from providers.llm_providers.base import BaseLLMProvider

    script, params = draft_bundle
    root, report, sha, seconds, args, writer, _ = params
    bundle, _ = load_script_bundle(script)
    draft = dict(sections=bundle.sections)
    script.unlink()
    script.with_name("narration.txt").unlink()

    class OfflineAuthor(BaseLLMProvider):
        prompts = []

        def generate(self, *, prompt, **kwargs):
            self.prompts.append(json.loads(prompt))
            return LLMResponse(text=json.dumps(draft), provider="mock", model="offline", finish_reason="STOP")

        def research(self, **kwargs):
            raise AssertionError("Script generation must not research")

        def close(self):
            pass

    provider = OfflineAuthor()
    monkeypatch.setattr("providers.llm.get_llm_provider", lambda: provider)
    args = argparse.Namespace(review=False, generate=True, import_script=None)
    paid = Mock(side_effect=lambda operation: operation())
    assert workflow(root, report, sha, seconds, args, writer, paid)
    assert provider.prompts[0]["claims"] == bundle.approved_claims
    assert len(provider.prompts[0]["claims"]) == 1
    assert workflow(root, report, sha, seconds, args, writer, paid)
    assert paid.call_count == 1
    assert script.is_file()


def test_generator_permission_denied_never_opens_provider(monkeypatch):
    from engines.phase2_author import create_script
    from engines.phase2_stages import disabled

    provider = Mock(side_effect=AssertionError("Provider must not be constructed"))
    monkeypatch.setattr("providers.llm.get_llm_provider", provider)
    with pytest.raises(PermissionError):
        create_script("Topic", {1: "Approved"}, 600, disabled)
    provider.assert_not_called()


@pytest.mark.parametrize("change", ["narration", "review", "section_notes", "section_hash", "missing_section"])
def test_handoff_fail_closed_on_changed_artifacts(draft_bundle, change):
    script, _ = draft_bundle
    bundle, _ = load_script_bundle(script)
    approval_path = save_approval(script, "Tester", ["Checked"] * len(bundle.sections))
    if change == "narration":
        script.with_name("narration.txt").write_text("Changed")
    elif change == "review":
        review_path = script.parents[2] / "review.json"
        form = json.loads(review_path.read_bytes())
        form["reviewer"] = "Changed"
        review_path.write_text(json.dumps(form))
    else:
        form = json.loads(approval_path.read_bytes())
        if change == "section_notes":
            form["sections"][0]["notes"] = ""
        elif change == "section_hash":
            form["sections"][0]["text_sha256"] = "0" * 64
        else:
            form["sections"].pop()
        approval_path.write_text(json.dumps(form))
    with pytest.raises(ValueError):
        load_approved_script(script)


def test_narration_failure_can_resume_without_regenerating(draft_bundle, monkeypatch):
    import engines.phase2_author as author

    script, params = draft_bundle
    text_path = script.with_name("narration.txt")
    text_path.unlink()
    original_script = script.read_bytes()
    real_link = author.os.link
    monkeypatch.setattr(author.os, "link", Mock(side_effect=OSError("simulated publish failure")))
    with pytest.raises(OSError):
        workflow(*params)
    assert not text_path.exists()
    assert not list(script.parent.glob(".narration-*"))
    monkeypatch.setattr(author.os, "link", real_link)
    assert workflow(*params)
    assert script.read_bytes() == original_script
    assert load_script_bundle(script)[0].research_id == RID


def test_concurrent_operation_is_blocked_before_api(isolated):
    from core.operation_lock import storage_operation_lock

    root, validator = isolated
    paid = Mock(side_effect=AssertionError("API must not run"))
    with storage_operation_lock(root):
        with pytest.raises(RuntimeError, match="Another operation"):
            Phase2Pipeline(validator, paid=paid).run(PipelineOptions(research_id=RID, allow_api=True))
    paid.assert_not_called()


def test_research_cli_requires_api_permission():
    proc = subprocess.run([sys.executable, str(PROJECT / "main.py"), "research", "--topic", "Test"],
                          cwd=PROJECT, capture_output=True, text=True, timeout=20)
    assert proc.returncode == 2
    assert "--allow-api" in proc.stderr


def test_approval_rejects_changed_reviewed_hashes(draft_bundle):
    script, _ = draft_bundle
    with pytest.raises(ValueError, match="changed during manual review"):
        save_approval(script, "Tester", ["Checked"] * 3, expected_hashes={"script_sha256": "0" * 64})
    assert not script.with_name("script_approval.json").exists()


def test_manual_claim_review_saves_partial_progress_without_auto_approval(isolated, monkeypatch):
    from io import StringIO
    import builtins

    root, validator = isolated
    checkpoint = validator.validate_report(RID)
    report = validator.validate_report_payload(validator.read_snapshot(checkpoint), RID)
    real_open = builtins.open
    answers = StringIO("Tester\na\nSynthetic evidence note\nApproved test wording\nq\n")

    def open_tty(path, *args, **kwargs):
        return answers if path == "/dev/tty" else real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", open_tty)
    args = argparse.Namespace(review=True, generate=False, import_script=None)
    paid = Mock(side_effect=AssertionError("API must not run"))
    assert workflow(root, report, checkpoint.sha256, 600, args, AtomicCheckpointWriter, paid) is False
    form = json.loads((root / "scripts" / RID / checkpoint.sha256 / "review.json").read_bytes())
    assert form["claims"][0]["decision"] == "approve"
    assert sum(row["decision"] == "pending" for row in form["claims"]) == 16
    assert checkpoint.sha256 == validator.validate_report(RID).sha256
    paid.assert_not_called()


def test_manual_draft_rejection_does_not_write_approval(draft_bundle, monkeypatch):
    from io import StringIO
    import builtins
    from cli.authoring import handle_script_command

    script, _ = draft_bundle
    real_open = builtins.open
    answers = StringIO("REJECT\n")
    monkeypatch.setattr(builtins, "open", lambda path, *a, **kw:
                        answers if path == "/dev/tty" else real_open(path, *a, **kw))
    with pytest.raises(ValueError, match="not approved"):
        handle_script_command(argparse.Namespace(script_command="approve", script=script, reviewer="Tester"))
    assert not script.with_name("script_approval.json").exists()


@pytest.mark.parametrize("field,value", [
    ("publication_approved", 0), ("publication_approved", True),
    ("manual_review_required", 1), ("manual_review_required", False),
])
def test_handoff_rejects_non_boolean_or_unsafe_flags(draft_bundle, field, value):
    script, _ = draft_bundle
    payload = json.loads(script.read_bytes())
    payload[field] = value
    script.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        load_script_bundle(script)


def test_handoff_rejects_duplicate_json_keys(draft_bundle):
    script, _ = draft_bundle
    data = script.read_text()
    script.write_text(data.rstrip()[:-1] + ', "publication_approved":false}')
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        load_script_bundle(script)