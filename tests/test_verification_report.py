
import hashlib
import json

from copy import deepcopy

import pytest

from engines.verification_report import (
    VerificationReportBuilder,
)


@pytest.fixture
def builder():

    return VerificationReportBuilder()


@pytest.fixture
def quality_source():

    return {
        "id": 0,
        "title": "noaa.gov",
        "url": "https://example.com/redirect",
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
    }


@pytest.fixture
def normalized_claim():

    return {
        "id": 1,
        "text": "Test claim",
        "category": "fact",
        "priority": "high",
    }


@pytest.fixture
def payload_claim():

    return {
        "claim_id": 1,
        "text": "Test claim",
        "category": "fact",
        "priority": "high",
        "source_ids": [0, 1],
    }


@pytest.fixture
def assessment_claim():

    return {
        "claim_id": 1,
        "status": "supported",
        "confidence": "high",
        "explanation": "Test evidence",
        "corrected_text": None,
        "supporting_source_ids": [0],
        "contradicting_source_ids": [],
        "limitations": [
            "Original source not verified"
        ],
        "script_action": "include",
        "original_text": "Test claim",
        "category": "fact",
        "priority": "high",
    }


@pytest.mark.parametrize(
    "batch_id,source_id,expected",
    [
        (1, 0, "B001-S000"),
        (2, 5, "B002-S005"),
        (4, 36, "B004-S036"),
        (1000, 1001, "B1000-S1001"),
    ],
)
def test_source_namespace(
    builder,
    batch_id,
    source_id,
    expected,
):

    assert builder.namespace_source_id(
        batch_id,
        source_id,
    ) == expected


@pytest.mark.parametrize(
    "batch_id,source_id",
    [
        (0, 0),
        (-1, 0),
        (1, -1),
        (True, 0),
        (1, False),
        ("1", 0),
    ],
)
def test_invalid_namespace(
    builder,
    batch_id,
    source_id,
):

    with pytest.raises(ValueError):

        builder.namespace_source_id(
            batch_id,
            source_id,
        )


@pytest.mark.parametrize(
    "research_id",
    [
        "",
        "../invalid",
        "a" * 31,
        "G" * 32,
        None,
    ],
)
def test_invalid_research_id(
    builder,
    research_id,
):

    with pytest.raises(ValueError):

        builder.validate_research_id(
            research_id
        )


def test_valid_research_id(builder):

    builder.validate_research_id("a" * 32)


def test_read_checkpoint(builder, tmp_path):

    path = tmp_path / "test.json"

    raw = b'{"value": 123}'

    path.write_bytes(raw)

    data, digest = builder.read_checkpoint(path)

    assert data == {"value": 123}

    assert digest == hashlib.sha256(
        raw
    ).hexdigest()


def test_missing_checkpoint(builder, tmp_path):

    with pytest.raises(FileNotFoundError):

        builder.read_checkpoint(
            tmp_path / "missing.json"
        )


def test_invalid_checkpoint_type(
    builder,
    tmp_path,
):

    path = tmp_path / "invalid.json"

    path.write_text("[]")

    with pytest.raises(ValueError):

        builder.read_checkpoint(path)


def test_invalid_checkpoint_json(
    builder,
    tmp_path,
):

    path = tmp_path / "invalid.json"

    path.write_text("{invalid")

    with pytest.raises(json.JSONDecodeError):

        builder.read_checkpoint(path)


def test_build_source(
    builder,
    quality_source,
):

    compact = builder.input_builder.compact_source(
        quality_source
    )

    source = builder.build_source(
        1,
        compact,
        quality_source,
    )

    assert source.source_id == "B001-S000"
    assert source.local_source_id == 0

    assert source.url == quality_source["url"]

    assert source.content_verified is False
    assert source.destination_verified is False


def test_source_metadata_mismatch(
    builder,
    quality_source,
):

    compact = builder.input_builder.compact_source(
        quality_source
    )

    compact["domain"] = "different.example.com"

    with pytest.raises(ValueError):

        builder.build_source(
            1,
            compact,
            quality_source,
        )


def test_source_id_mismatch(
    builder,
    quality_source,
):

    compact = builder.input_builder.compact_source(
        quality_source
    )

    compact["id"] = 99

    with pytest.raises(ValueError):

        builder.build_source(
            1,
            compact,
            quality_source,
        )


def test_build_claim(
    builder,
    assessment_claim,
    payload_claim,
    normalized_claim,
):

    claim = builder.build_claim(
        2,
        assessment_claim,
        payload_claim,
        normalized_claim,
    )

    assert claim.claim_id == 1

    assert claim.supporting_source_ids == [
        "B002-S000"
    ]

    assert claim.script_action == "include"

    assert claim.effective_script_action == "review"

    assert claim.publication_approved is False


def test_exclude_preserved(
    builder,
    assessment_claim,
    payload_claim,
    normalized_claim,
):

    assessment_claim["script_action"] = "exclude"

    claim = builder.build_claim(
        1,
        assessment_claim,
        payload_claim,
        normalized_claim,
    )

    assert claim.effective_script_action == "exclude"


def test_claim_metadata_mismatch(
    builder,
    assessment_claim,
    payload_claim,
    normalized_claim,
):

    assessment_claim["original_text"] = (
        "Modified claim"
    )

    with pytest.raises(ValueError):

        builder.build_claim(
            1,
            assessment_claim,
            payload_claim,
            normalized_claim,
        )


def test_payload_claim_mismatch(
    builder,
    assessment_claim,
    payload_claim,
    normalized_claim,
):

    payload_claim["text"] = "Different claim"

    with pytest.raises(ValueError):

        builder.build_claim(
            1,
            assessment_claim,
            payload_claim,
            normalized_claim,
        )


def test_reference_outside_claim(
    builder,
    assessment_claim,
    payload_claim,
    normalized_claim,
):

    assessment_claim["supporting_source_ids"] = [
        99
    ]

    with pytest.raises(ValueError):

        builder.build_claim(
            1,
            assessment_claim,
            payload_claim,
            normalized_claim,
        )


def test_claim_input_unchanged(
    builder,
    assessment_claim,
    payload_claim,
    normalized_claim,
):

    original = deepcopy(assessment_claim)

    builder.build_claim(
        1,
        assessment_claim,
        payload_claim,
        normalized_claim,
    )

    assert assessment_claim == original


def test_discover_batches(builder, tmp_path):

    builder.root = tmp_path

    directory = (
        tmp_path
        / "assessment"
        / ("a" * 32)
    )

    directory.mkdir(parents=True)

    for batch_id in (3, 1, 2):

        (
            directory
            / f"batch_{batch_id:03d}.json"
        ).write_text("{}")

    assert builder.discover_batches(
        "a" * 32
    ) == [1, 2, 3]


def test_missing_middle_batch(
    builder,
    tmp_path,
):

    builder.root = tmp_path

    directory = (
        tmp_path
        / "assessment"
        / ("a" * 32)
    )

    directory.mkdir(parents=True)

    for batch_id in (1, 3):

        (
            directory
            / f"batch_{batch_id:03d}.json"
        ).write_text("{}")

    with pytest.raises(ValueError):

        builder.discover_batches("a" * 32)


def test_empty_assessment_directory(
    builder,
    tmp_path,
):

    builder.root = tmp_path

    (
        tmp_path
        / "assessment"
        / ("a" * 32)
    ).mkdir(parents=True)

    with pytest.raises(ValueError):

        builder.discover_batches("a" * 32)


def test_missing_assessment_directory(
    builder,
    tmp_path,
):

    builder.root = tmp_path

    with pytest.raises(FileNotFoundError):

        builder.discover_batches("a" * 32)



def test_assessment_hash_canonical_json(builder):

    payload = {
        "topic": "Bí ẩn đại dương",
        "batch_id": 1,
        "claims": [
            {
                "text": "Nhận định khoa học",
                "claim_id": 6,
            }
        ],
    }

    expected = hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    assert (
        builder.assessment_engine.calculate_hash(
            payload
        )
        == expected
    )


def test_assessment_hash_key_order_independent(builder):

    first = {
        "topic": "Đại dương",
        "batch_id": 1,
    }

    second = {
        "batch_id": 1,
        "topic": "Đại dương",
    }

    calculate_hash = (
        builder.assessment_engine.calculate_hash
    )

    assert calculate_hash(first) == calculate_hash(second)


def test_assessment_hash_nested_key_order(builder):

    first = {
        "claims": [
            {
                "id": 1,
                "text": "Nhận định",
            }
        ]
    }

    second = {
        "claims": [
            {
                "text": "Nhận định",
                "id": 1,
            }
        ]
    }

    calculate_hash = (
        builder.assessment_engine.calculate_hash
    )

    assert calculate_hash(first) == calculate_hash(second)


def test_assessment_hash_content_change(builder):

    first = {
        "claim_id": 1,
        "text": "Đại dương",
    }

    second = {
        "claim_id": 1,
        "text": "Đại dương sâu",
    }

    calculate_hash = (
        builder.assessment_engine.calculate_hash
    )

    assert calculate_hash(first) != calculate_hash(second)


def test_assessment_hash_list_order_matters(builder):

    first = {
        "claim_ids": [1, 2, 3],
    }

    second = {
        "claim_ids": [3, 2, 1],
    }

    calculate_hash = (
        builder.assessment_engine.calculate_hash
    )

    assert calculate_hash(first) != calculate_hash(second)
