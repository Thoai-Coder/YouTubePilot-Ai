
import json

import pytest

from engines.evidence import EvidenceEngine
from engines.evidence_models import EvidenceClaim


def make_claim(
    claim_id=1,
    priority="medium",
):

    return EvidenceClaim(
        id=claim_id,
        text="Ocean depth claim",
        candidate_ids=[claim_id],
        source_ids=[0],
        category="scientific",
        priority=priority,
        search_query="NOAA ocean depth",
        status="unverified",
    )


def test_create_batches():

    engine = EvidenceEngine()

    claims = [
        make_claim(i)
        for i in range(1, 18)
    ]

    batches = engine.create_batches(
        claims,
        batch_size=5,
    )

    assert len(batches) == 4

    assert [
        len(batch.claims)
        for batch in batches
    ] == [5, 5, 5, 2]


def test_priority_order():

    engine = EvidenceEngine()

    claims = [
        make_claim(1, "low"),
        make_claim(2, "medium"),
        make_claim(3, "high"),
    ]

    batches = engine.create_batches(
        claims
    )

    assert batches[0].claim_ids == [
        3, 2, 1
    ]


def test_claim_coverage():

    engine = EvidenceEngine()

    claims = [
        make_claim(i)
        for i in range(1, 18)
    ]

    batches = engine.create_batches(
        claims
    )

    ids = [
        claim.id
        for batch in batches
        for claim in batch.claims
    ]

    assert sorted(ids) == list(
        range(1, 18)
    )

    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(
    "batch_size",
    [0, -1, 11],
)
def test_invalid_batch_size(batch_size):

    engine = EvidenceEngine()

    with pytest.raises(ValueError):

        engine.create_batches(
            [make_claim()],
            batch_size=batch_size,
        )


def test_empty_claims():

    engine = EvidenceEngine()

    with pytest.raises(ValueError):

        engine.create_batches([])


def test_duplicate_claim_ids():

    engine = EvidenceEngine()

    with pytest.raises(ValueError):

        engine.create_batches([
            make_claim(1),
            make_claim(1),
        ])


def test_load_normalized(tmp_path):

    path = tmp_path / "normalized.json"

    report = {
        "research_id": "test",
        "topic": "Ocean",
        "normalized_count": 1,
        "claims": [
            make_claim().model_dump()
        ],
    }

    path.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    engine = EvidenceEngine()

    loaded = engine.load_normalized(path)

    assert loaded["normalized_count"] == 1


def test_missing_normalized_file(tmp_path):

    engine = EvidenceEngine()

    with pytest.raises(FileNotFoundError):

        engine.load_normalized(
            tmp_path / "missing.json"
        )


def test_count_mismatch(tmp_path):

    path = tmp_path / "normalized.json"

    path.write_text(
        json.dumps({
            "research_id": "test",
            "topic": "Ocean",
            "normalized_count": 2,
            "claims": [
                make_claim().model_dump()
            ],
        }),
        encoding="utf-8",
    )

    engine = EvidenceEngine()

    with pytest.raises(ValueError):

        engine.load_normalized(path)
