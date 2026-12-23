
import json

import pytest

from engines.verification import (
    VerificationEngine,
    VerificationStatus,
)


@pytest.fixture
def engine():
    return VerificationEngine()


def make_report():

    return {
        "research_id": "test-research",
        "topic": "Bí ẩn đại dương",
        "research_text": "Nội dung thử nghiệm.",
        "sources": [
            {
                "id": 0,
                "title": "Source A",
                "url": "https://example.com/a",
            },
            {
                "id": 1,
                "title": "Source B",
                "url": "https://example.com/b",
            },
        ],
        "supports": [
            {
                "text": "Đại dương rất sâu.",
                "source_ids": [0],
            },
            {
                "text": "Áp suất tăng theo độ sâu.",
                "source_ids": [1],
            },
        ],
    }


def test_load_research(engine, tmp_path):

    path = tmp_path / "research.json"

    path.write_text(
        json.dumps(make_report()),
        encoding="utf-8",
    )

    report = engine.load_research(path)

    assert report["research_id"] == "test-research"


def test_missing_file(engine, tmp_path):

    with pytest.raises(FileNotFoundError):
        engine.load_research(
            tmp_path / "missing.json"
        )


def test_invalid_report(engine, tmp_path):

    path = tmp_path / "invalid.json"

    path.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError):
        engine.load_research(path)


def test_extract_claims(engine):

    claims = engine.extract_claims(make_report())

    assert len(claims) == 2
    assert claims[0].id == 1
    assert claims[0].source_ids == [0]


def test_duplicate_claim(engine):

    report = make_report()

    report["supports"].append({
        "text": "Đại dương rất sâu.",
        "source_ids": [1],
    })

    claims = engine.extract_claims(report)

    assert len(claims) == 2
    assert claims[0].source_ids == [0, 1]


def test_invalid_source_ids(engine):

    report = make_report()

    report["supports"][0]["source_ids"] = [
        0, 99
    ]

    claims = engine.extract_claims(report)

    assert claims[0].source_ids == [0]


def test_empty_supports(engine):

    report = make_report()
    report["supports"] = []

    with pytest.raises(ValueError):
        engine.extract_claims(report)


def test_default_status(engine):

    claims = engine.extract_claims(make_report())

    assert all(
        claim.status == VerificationStatus.UNVERIFIED
        for claim in claims
    )
