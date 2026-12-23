
import hashlib
import json

import pytest

from engines.verification_report_store import (
    VerificationReportStore,
)


RESEARCH_ID = "a" * 32


@pytest.fixture
def store(tmp_path):

    return VerificationReportStore(
        root=tmp_path
    )


@pytest.fixture
def envelope(store):

    data = {
        "research_id": RESEARCH_ID,
        "topic": "Đại dương",
    }

    return {
        "format_version": "1.0",
        "hash_algorithm": "sha256",
        "report_sha256": (
            store.calculate_hash(data)
        ),
        "report": data,
    }


@pytest.mark.parametrize(
    "research_id",
    [
        "",
        "../invalid",
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        None,
        123,
        True,
    ],
)
def test_invalid_research_id(
    store,
    research_id,
):

    with pytest.raises(
        ValueError,
        match="Invalid research ID",
    ):

        store.get_output_path(
            research_id
        )


def test_valid_output_path(
    store,
    tmp_path,
):

    assert store.get_output_path(
        RESEARCH_ID
    ) == (
        tmp_path / f"{RESEARCH_ID}.json"
    )


def test_canonical_json(store):

    data = {
        "b": "Đại dương",
        "a": 1,
    }

    assert store.canonical_json(
        data
    ) == (
        '{"a":1,"b":"Đại dương"}'
        .encode("utf-8")
    )


def test_hash_matches_sha256(store):

    data = {"a": 1}

    expected = hashlib.sha256(
        b'{"a":1}'
    ).hexdigest()

    assert (
        store.calculate_hash(data)
        == expected
    )


def test_hash_key_order_independent(
    store,
):

    assert store.calculate_hash(
        {"a": 1, "b": 2}
    ) == store.calculate_hash(
        {"b": 2, "a": 1}
    )


def test_nested_key_order_independent(
    store,
):

    assert store.calculate_hash(
        {"a": {"x": 1, "y": 2}}
    ) == store.calculate_hash(
        {"a": {"y": 2, "x": 1}}
    )


def test_hash_list_order_matters(store):

    assert store.calculate_hash(
        {"a": [1, 2]}
    ) != store.calculate_hash(
        {"a": [2, 1]}
    )


def test_hash_content_change(store):

    assert store.calculate_hash(
        {"topic": "Đại dương"}
    ) != store.calculate_hash(
        {"topic": "Vũ trụ"}
    )


def test_nonfinite_json_rejected(store):

    with pytest.raises(ValueError):

        store.canonical_json(
            {"value": float("nan")}
        )


def test_invalid_envelope_type(store):

    with pytest.raises(
        ValueError,
        match="Invalid report envelope",
    ):

        store.validate_envelope(
            [],
            RESEARCH_ID,
        )


def test_missing_envelope_field(
    store,
    envelope,
):

    del envelope["report_sha256"]

    with pytest.raises(
        ValueError,
        match="Invalid envelope fields",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_extra_envelope_field(
    store,
    envelope,
):

    envelope["extra"] = True

    with pytest.raises(
        ValueError,
        match="Invalid envelope fields",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_unsupported_format(
    store,
    envelope,
):

    envelope["format_version"] = "2.0"

    with pytest.raises(
        ValueError,
        match="Unsupported report format",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_unsupported_hash_algorithm(
    store,
    envelope,
):

    envelope["hash_algorithm"] = "md5"

    with pytest.raises(
        ValueError,
        match="Unsupported hash algorithm",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


@pytest.mark.parametrize(
    "invalid_hash",
    [
        "",
        "a" * 63,
        "g" * 64,
        None,
    ],
)
def test_invalid_hash(
    store,
    envelope,
    invalid_hash,
):

    envelope["report_sha256"] = invalid_hash

    with pytest.raises(
        ValueError,
        match="Invalid report SHA256",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_invalid_report_payload(
    store,
    envelope,
):

    envelope["report"] = []

    with pytest.raises(
        ValueError,
        match="Invalid report payload",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_modified_report_rejected(
    store,
    envelope,
):

    envelope["report"]["topic"] = (
        "Modified topic"
    )

    with pytest.raises(
        ValueError,
        match="SHA256 mismatch",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_modified_hash_rejected(
    store,
    envelope,
):

    envelope["report_sha256"] = (
        "0" * 64
    )

    with pytest.raises(
        ValueError,
        match="SHA256 mismatch",
    ):

        store.validate_envelope(
            envelope,
            RESEARCH_ID,
        )


def test_missing_report_file(store):

    with pytest.raises(FileNotFoundError):

        store.load_report(RESEARCH_ID)


def test_invalid_json_file(store):

    path = store.get_output_path(
        RESEARCH_ID
    )

    path.write_text(
        "{invalid json",
        encoding="utf-8",
    )

    with pytest.raises(
        json.JSONDecodeError
    ):

        store.load_report(RESEARCH_ID)


def test_invalid_report_type(store):

    with pytest.raises(
        TypeError,
        match="Expected VerificationReport",
    ):

        store.build_envelope({})


def test_directory_sync(
    store,
    tmp_path,
):

    store.sync_directory(tmp_path)
