
import pytest

from engines.source_quality import (
    SourceQualityEngine,
)


def make_source(
    title="noaa.gov",
    url="https://vertexaisearch.cloud.google.com/redirect",
    source_id=0,
):

    return {
        "id": source_id,
        "title": title,
        "url": url,
    }


@pytest.mark.parametrize(
    "domain,expected",
    [
        ("noaa.gov", "government"),
        ("nature.com", "scientific_publisher"),
        ("frontiersin.org", "scientific_publisher"),
        ("northwestern.edu", "academic"),
        ("ucl.ac.uk", "academic"),
        ("eartharxiv.org", "preprint"),
        ("metals.co", "commercial"),
        ("wikipedia.org", "encyclopedia"),
        ("youtube.com", "user_generated"),
        ("example.com", "unknown"),
    ],
)
def test_classification(domain, expected):

    engine = SourceQualityEngine()

    assert engine.classify_domain(
        domain
    ) == expected


def test_grounding_title():

    result = SourceQualityEngine().assess_source(
        make_source()
    )

    quality = result["quality"]

    assert quality["domain"] == "noaa.gov"

    assert quality["domain_origin"] == (
        "grounding_title"
    )

    assert quality["destination_verified"] is False


def test_direct_url():

    source = make_source(
        title="NOAA",
        url="https://oceanexplorer.noaa.gov/test",
    )

    result = SourceQualityEngine().assess_source(
        source
    )

    assert result["quality"]["category"] == (
        "government"
    )


def test_commercial_flag():

    result = SourceQualityEngine().assess_source(
        make_source(title="metals.co")
    )

    assert "potential_conflict_of_interest" in (
        result["quality"]["flags"]
    )


def test_preprint_flag():

    result = SourceQualityEngine().assess_source(
        make_source(title="eartharxiv.org")
    )

    assert "peer_review_not_confirmed" in (
        result["quality"]["flags"]
    )


def test_fake_domain():

    engine = SourceQualityEngine()

    assert engine.classify_domain(
        "noaa.gov.example.com"
    ) == "unknown"


def test_invalid_scheme():

    result = SourceQualityEngine().assess_source(
        make_source(url="file:///etc/passwd")
    )

    assert result["quality"]["category"] == (
        "unknown"
    )


def test_invalid_grounding_title():

    result = SourceQualityEngine().assess_source(
        make_source(title="Unknown source")
    )

    assert result["quality"]["category"] == (
        "unknown"
    )


def make_report():

    return {
        "research_id": "a" * 32,
        "batch_id": 1,
        "sources": [
            make_source(),
            make_source(
                title="metals.co",
                source_id=1,
            ),
        ],
        "claims": [
            {
                "claim": {
                    "id": 6,
                    "text": "Test claim",
                },
                "source_ids": [0, 1],
                "status": "unverified",
            },
        ],
    }


def test_assess_report():

    result = SourceQualityEngine().assess_report(
        make_report()
    )

    assert result["source_quality"][
        "source_count"
    ] == 2

    profile = result["claims"][0][
        "source_profile"
    ]

    assert profile["source_count"] == 2

    assert profile["priorities"] == {
        "high": 1,
        "review": 1,
    }

    assert result["claims"][0][
        "status"
    ] == "unverified"


def test_unknown_source_id():

    report = make_report()

    report["claims"][0]["source_ids"] = [999]

    with pytest.raises(ValueError):

        SourceQualityEngine().assess_report(
            report
        )


def test_duplicate_source_id():

    report = make_report()

    report["sources"].append(
        report["sources"][0]
    )

    with pytest.raises(ValueError):

        SourceQualityEngine().assess_report(
            report
        )


def test_no_false_verification():

    result = SourceQualityEngine().assess_report(
        make_report()
    )

    assert result["verification_status"] == (
        "pending"
    )

    assert result["source_quality"][
        "content_verified_count"
    ] == 0

    for source in result["sources"]:

        assert source["quality"][
            "content_verified"
        ] is False
