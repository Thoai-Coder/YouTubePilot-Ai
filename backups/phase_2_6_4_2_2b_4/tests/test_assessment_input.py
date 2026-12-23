
import json

from copy import deepcopy

import pytest

from config.settings import settings
from engines.assessment_input import AssessmentInputBuilder


def make_report():

    return {
        "schema_version": "1.0",
        "research_id": "a" * 32,
        "batch_id": 1,
        "topic": "Ocean mysteries",
        "verification_status": "pending",
        "claim_ids": [6],
        "unmapped_supports": [],
        "statistics": {
            "missing_claim_count": 0,
        },
        "source_quality": {
            "method": "domain_heuristic",
        },
        "claims": [
            {
                "claim": {
                    "id": 6,
                    "text": "Test ocean claim",
                    "candidate_ids": [8],
                    "source_ids": [99],
                    "category": "scientific",
                    "priority": "high",
                    "search_query": "ocean research",
                    "status": "unverified",
                },
                "evidence_text": (
                    "Supporting evidence.\n"
                    "Contradicting evidence.\n"
                    "Evidence gaps."
                ),
                "supports": [
                    {
                        "text": "Test evidence",
                        "source_ids": [0],
                        "original_source_ids": [10],
                        "start_index": 0,
                        "end_index": 13,
                    },
                ],
                "source_ids": [0],
                "status": "unverified",
                "evidence_status": "grounded",
            },
        ],
        "sources": [
            {
                "id": 0,
                "title": "noaa.gov",
                "url": (
                    "https://example.com/"
                    + "x" * 500
                ),
                "quality": {
                    "domain": "noaa.gov",
                    "domain_origin": "grounding_title",
                    "category": "government",
                    "review_priority": "high",
                    "flags": [
                        "destination_domain_unverified"
                    ],
                    "content_verified": False,
                    "destination_verified": False,
                    "peer_review_verified": False,
                },
            },
        ],
    }


def test_valid_payload():

    payload = AssessmentInputBuilder().build_payload(
        make_report()
    )

    assert payload["batch_id"] == 1
    assert payload["claims"][0]["claim_id"] == 6
    assert len(payload["sources"]) == 1


def test_load_quality(tmp_path, monkeypatch):

    monkeypatch.setattr(
        type(settings),
        "storage_dir",
        property(lambda self: tmp_path),
    )

    report = make_report()

    path = (
        tmp_path
        / "verification"
        / "quality"
        / report["research_id"]
        / "batch_001.json"
    )

    path.parent.mkdir(parents=True)

    path.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    result = AssessmentInputBuilder().load_quality(
        report["research_id"],
        1,
    )

    assert result == report


def test_missing_file(tmp_path, monkeypatch):

    monkeypatch.setattr(
        type(settings),
        "storage_dir",
        property(lambda self: tmp_path),
    )

    with pytest.raises(FileNotFoundError):

        AssessmentInputBuilder().load_quality(
            "a" * 32,
            1,
        )


def test_missing_field():

    report = make_report()
    del report["claims"]

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_claim_coverage():

    report = make_report()
    report["claim_ids"] = [6, 7]

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_duplicate_claim():

    report = make_report()

    report["claims"].append(
        deepcopy(report["claims"][0])
    )

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_duplicate_source():

    report = make_report()

    report["sources"].append(
        deepcopy(report["sources"][0])
    )

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_unknown_claim_source():

    report = make_report()
    report["claims"][0]["source_ids"] = [999]

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_invalid_support_source():

    report = make_report()

    report["claims"][0]["supports"][0][
        "source_ids"
    ] = [999]

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_preserve_evidence_text():

    report = make_report()

    payload = AssessmentInputBuilder().build_payload(
        report
    )

    assert payload["claims"][0]["evidence_text"] == (
        report["claims"][0]["evidence_text"]
    )

    assert "Contradicting evidence" in (
        payload["claims"][0]["evidence_text"]
    )

    assert "Evidence gaps" in (
        payload["claims"][0]["evidence_text"]
    )


def test_preserve_source_flags():

    payload = AssessmentInputBuilder().build_payload(
        make_report()
    )

    assert "destination_domain_unverified" in (
        payload["sources"][0]["flags"]
    )

    assert payload["sources"][0][
        "content_verified"
    ] is False


def test_remove_metadata():

    payload = AssessmentInputBuilder().build_payload(
        make_report()
    )

    assert "url" not in payload["sources"][0]

    support = payload["claims"][0]["supports"][0]

    assert "start_index" not in support
    assert "end_index" not in support
    assert "original_source_ids" not in support

    assert "statistics" not in payload


def test_correct_source_scope():

    payload = AssessmentInputBuilder().build_payload(
        make_report()
    )

    assert payload["claims"][0]["source_ids"] == [0]

    assert 99 not in (
        payload["claims"][0]["source_ids"]
    )


def test_allowed_sources():

    allowed = (
        AssessmentInputBuilder()
        .build_allowed_sources(make_report())
    )

    assert allowed == {6: {0}}


def test_preserve_original_report():

    report = make_report()
    original = deepcopy(report)

    payload = AssessmentInputBuilder().build_payload(
        report
    )

    payload["sources"][0]["flags"].append("new_flag")

    payload["claims"][0]["source_ids"].append(99)

    assert report == original


def test_payload_size():

    builder = AssessmentInputBuilder()

    report = make_report()
    payload = builder.build_payload(report)

    stats = builder.measure_payload(
        report,
        payload,
    )

    assert stats["saved_bytes"] > 0
    assert stats["reduction_percent"] > 0


def test_unmapped_supports():

    report = make_report()
    report["unmapped_supports"] = [{"text": "Test"}]

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_missing_claim_statistics():

    report = make_report()

    report["statistics"]["missing_claim_count"] = 1

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_empty_supports():

    report = make_report()
    report["claims"][0]["supports"] = []

    with pytest.raises(ValueError):

        AssessmentInputBuilder().build_payload(report)


def test_no_false_verification():

    payload = AssessmentInputBuilder().build_payload(
        make_report()
    )

    assert payload["independent_verification"] is False

    assert payload["evidence_origin"] == (
        "llm_grounded_summary"
    )

    assert payload["claims"][0]["status"] == (
        "unverified"
    )

