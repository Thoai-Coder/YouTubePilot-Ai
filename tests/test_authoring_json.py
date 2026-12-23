"""Untrusted JSON must have the same meaning in authoring and handoff validation."""

import argparse
import json
from unittest.mock import Mock

import pytest

from engines.phase2_author import create_script, workflow
from providers.llm_providers.base import LLMResponse
from tests.test_phase2_acceptance import draft_bundle, isolated


@pytest.mark.parametrize("text", [
    '{"sections":[],"sections":[]}',
    '{"sections":[],"value":NaN}',
    '{"sections":[],"value":Infinity}',
    '[]',
])
def test_llm_draft_json_rejects_ambiguous_or_non_object_responses(monkeypatch, text):
    provider = Mock()
    provider.__enter__ = Mock(return_value=provider)
    provider.__exit__ = Mock(return_value=False)
    provider.generate.return_value = LLMResponse(
        text=text, provider="mock", model="offline", finish_reason="STOP",
    )
    monkeypatch.setattr("providers.llm.get_llm_provider", lambda: provider)
    with pytest.raises(ValueError):
        create_script("Đại dương", {1: "Synthetic approved claim"}, 600, lambda operation: operation())
    provider.generate.assert_called_once()


@pytest.mark.parametrize("artifact", ["review", "cached_script", "imported_script"])
@pytest.mark.parametrize("malformation", ["duplicate", "nonfinite"])
def test_authoring_rejects_bad_json_before_publishing(draft_bundle, artifact, malformation):
    script, params = draft_bundle
    root, report, sha, seconds, args, writer, paid = params
    if artifact == "review":
        target = root / "scripts" / report.research_id / sha / "review.json"
        duplicate = '"reviewer":"Offline acceptance tester"'
    elif artifact == "cached_script":
        target = script
        duplicate = '"publication_approved":false'
    else:
        from pathlib import Path
        target = Path(args.import_script)
        duplicate = '"sections":' + json.dumps(json.loads(target.read_bytes())["sections"])
        script.unlink()
        script.with_name("narration.txt").unlink()
    tail = duplicate if malformation == "duplicate" else '"invalid":NaN'
    target.write_text(target.read_text(encoding="utf-8").rstrip()[:-1] + "," + tail + "}", encoding="utf-8")
    before = {path: path.read_bytes() for path in (root / "scripts").rglob("*") if path.is_file()}
    args = argparse.Namespace(review=False, generate=False, import_script=args.import_script)
    with pytest.raises(ValueError, match="Duplicate JSON key|Invalid JSON constant"):
        workflow(root, report, sha, seconds, args, writer, paid)
    assert before == {path: path.read_bytes() for path in (root / "scripts").rglob("*") if path.is_file()}
    paid.assert_not_called()