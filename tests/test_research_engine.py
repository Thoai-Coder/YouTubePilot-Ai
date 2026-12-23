
import json

import pytest

from config.settings import settings
from engines.research import ResearchEngine

from providers.llm_providers.grounding import (
    GroundedResponse,
    GroundingSource,
    GroundingSupport,
)


@pytest.fixture
def engine(tmp_path, monkeypatch):

    monkeypatch.setattr(
        type(settings),
        "storage_dir",
        property(lambda self: tmp_path),
    )

    return ResearchEngine()


def make_response():

    return GroundedResponse(
        text="Nội dung nghiên cứu thử nghiệm.",
        provider="gemini",
        model="test-model",
        input_tokens=100,
        output_tokens=200,
        thinking_tokens=50,
        total_tokens=350,
        finish_reason="FinishReason.STOP",
        search_queries=["ocean research"],
        sources=[
            GroundingSource(
                id=0,
                title="Test source",
                url="https://example.com",
            )
        ],
        supports=[
            GroundingSupport(
                text="Nội dung nghiên cứu thử nghiệm.",
                source_ids=[0],
            )
        ],
    )


def test_valid_input(engine):

    engine.validate_input(
        "Bí ẩn đại dương",
        600,
    )


def test_empty_topic(engine):

    with pytest.raises(ValueError):
        engine.validate_input("", 600)


@pytest.mark.parametrize(
    "duration",
    [0, 100, 901, 1200],
)
def test_invalid_duration(engine, duration):

    with pytest.raises(ValueError):
        engine.validate_input(
            "Test topic",
            duration,
        )


def test_build_report(engine):

    report = engine.build_report(
        topic="Bí ẩn đại dương",
        target_duration=600,
        result=make_response(),
    )

    assert report["target_duration"] == 600
    assert report["statistics"]["source_count"] == 1
    assert report["statistics"]["support_count"] == 1
    assert report["usage"]["total_tokens"] == 350
    assert report["verification_status"] == "pending"


def test_missing_sources(engine):

    result = make_response()
    result.sources = []

    with pytest.raises(ValueError):
        engine.build_report(
            "Test topic",
            600,
            result,
        )


def test_invalid_support(engine):

    result = make_response()
    result.supports[0].source_ids = [99]

    with pytest.raises(ValueError):
        engine.build_report(
            "Test topic",
            600,
            result,
        )


def test_incomplete_response(engine):

    result = make_response()
    result.finish_reason = "FinishReason.MAX_TOKENS"

    with pytest.raises(ValueError):
        engine.build_report(
            "Test topic",
            600,
            result,
        )


def test_save_report(engine):

    report = engine.build_report(
        "Bí ẩn đại dương",
        600,
        make_response(),
    )

    path = engine.save_report(report)

    assert path.exists()

    with path.open(encoding="utf-8") as file:
        saved = json.load(file)

    assert saved == report
    assert not path.with_suffix(".tmp").exists()
