
import pytest

from engines.evidence_mapping import (
    EvidenceMapper,
)


def test_parse_sections():

    text = (
        "## CLAIM_ID: 6\n"
        "Evidence A\n\n"
        "## CLAIM_ID: 7\n"
        "Evidence B"
    )

    sections = EvidenceMapper().parse_sections(
        text
    )

    assert set(sections) == {6, 7}

    assert sections[6]["text"] == "Evidence A"

    assert sections[7]["text"] == "Evidence B"


def test_duplicate_sections():

    text = (
        "## CLAIM_ID: 6\nA\n"
        "## CLAIM_ID: 6\nB"
    )

    with pytest.raises(ValueError):

        EvidenceMapper().parse_sections(text)


def test_missing_sections():

    with pytest.raises(ValueError):

        EvidenceMapper().parse_sections(
            "No claim headers"
        )


def test_empty_section():

    with pytest.raises(ValueError):

        EvidenceMapper().parse_sections(
            "## CLAIM_ID: 6\n"
        )


def test_deduplicate_sources():

    sources = [
        {
            "id": 0,
            "title": "Source A",
            "url": "https://example.com/a",
        },
        {
            "id": 1,
            "title": "Source B",
            "url": "https://example.com/a",
        },
        {
            "id": 2,
            "title": "Source C",
            "url": "https://example.com/b",
        },
    ]

    unique, mapping = (
        EvidenceMapper().deduplicate_sources(
            sources
        )
    )

    assert len(unique) == 2

    assert mapping == {
        0: 0,
        1: 0,
        2: 1,
    }


def test_duplicate_source_ids():

    source = {
        "id": 0,
        "title": "Source",
        "url": "https://example.com",
    }

    with pytest.raises(ValueError):

        EvidenceMapper().deduplicate_sources(
            [source, source]
        )


def test_utf8_byte_offsets():

    prefix = "Đại dương: "

    target = "Độ sâu 10.935 m"

    text = prefix + target

    start = len(prefix.encode("utf-8"))

    end = len(text.encode("utf-8"))

    result = EvidenceMapper().locate_support(
        text,
        {
            "text": target,
            "start_index": start,
            "end_index": end,
        },
    )

    assert result == (
        len(prefix),
        len(text),
    )


def test_character_offsets():

    text = "Đại dương sâu"

    result = EvidenceMapper().locate_support(
        text,
        {
            "text": "sâu",
            "start_index": 10,
            "end_index": 13,
        },
    )

    assert result == (10, 13)


def test_unique_text_fallback():

    result = EvidenceMapper().locate_support(
        "ABC Evidence XYZ",
        {
            "text": "Evidence",
            "start_index": None,
            "end_index": None,
        },
    )

    assert result == (4, 12)


def test_ambiguous_text():

    result = EvidenceMapper().locate_support(
        "Evidence and Evidence",
        {
            "text": "Evidence",
        },
    )

    assert result is None


def test_missing_text():

    result = EvidenceMapper().locate_support(
        "Ocean",
        {
            "text": "Unknown",
        },
    )

    assert result is None


def make_report():

    return {
        "research_id": "a" * 32,
        "batch_id": 1,
        "topic": "Ocean",
        "claim_ids": [6, 7],
        "claims": [
            {"id": 6, "text": "Claim A"},
            {"id": 7, "text": "Claim B"},
        ],
        "evidence_text": (
            "## CLAIM_ID: 6\n"
            "Evidence A\n\n"
            "## CLAIM_ID: 7\n"
            "Evidence B"
        ),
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
                "text": "Evidence A",
                "source_ids": [0],
            },
            {
                "text": "Evidence B",
                "source_ids": [1],
            },
        ],
    }


def test_map_report():

    result = EvidenceMapper().map_report(
        make_report()
    )

    assert result["statistics"][
        "grounded_claim_count"
    ] == 2

    assert result["statistics"][
        "mapped_support_count"
    ] == 2

    assert result["claims"][0][
        "source_ids"
    ] == [0]

    assert result["claims"][1][
        "source_ids"
    ] == [1]

    assert result["verification_status"] == (
        "pending"
    )


def test_unmapped_support():

    report = make_report()

    report["supports"].append({
        "text": "Unknown evidence",
        "source_ids": [0],
    })

    result = EvidenceMapper().map_report(
        report
    )

    assert result["statistics"][
        "unmapped_support_count"
    ] == 1


def test_invalid_source_reference():

    report = make_report()

    report["supports"][0][
        "source_ids"
    ] = [999]

    result = EvidenceMapper().map_report(
        report
    )

    assert result["statistics"][
        "missing_claim_count"
    ] == 1

    assert result["statistics"][
        "unmapped_support_count"
    ] == 1


def test_duplicate_support():

    report = make_report()

    report["supports"].append(
        report["supports"][0]
    )

    result = EvidenceMapper().map_report(
        report
    )

    assert result["statistics"][
        "duplicate_support_count"
    ] == 1

    assert result["statistics"][
        "mapped_support_count"
    ] == 2


def test_claim_coverage_mismatch():

    report = make_report()

    report["claim_ids"] = [6, 7, 8]

    with pytest.raises(ValueError):

        EvidenceMapper().map_report(report)


def test_cross_section_support():

    report = make_report()

    report["supports"].append({
        "text": (
            "Evidence A\n\n"
            "## CLAIM_ID: 7\n"
            "Evidence B"
        ),
        "source_ids": [0],
    })

    result = EvidenceMapper().map_report(
        report
    )

    assert result["statistics"][
        "unmapped_support_count"
    ] == 1

