
import json

from copy import deepcopy
from unittest.mock import MagicMock

import pytest

import engines.assessment as assessment_module

from engines.assessment import AssessmentEngine
from engines.assessment_models import BatchAssessmentResult

from providers.llm_providers.base import LLMResponse


RESEARCH_ID = "a" * 32


def make_payload():

    return {
        "schema_version": "1.0",
        "research_id": RESEARCH_ID,
        "batch_id": 1,
        "topic": "Đại dương",
        "source_id_scope": "batch",
        "independent_verification": False,
        "evidence_origin": "llm_grounded_summary",
        "claims": [
            {
                "claim_id": 6,
                "text": "Nhận định thử nghiệm A",
                "category": "scientific",
                "priority": "high",
                "source_ids": [0],
                "evidence_text": "Evidence A",
                "supports": [
                    {
                        "text": "Evidence A",
                        "source_ids": [0],
                    },
                ],
            },
            {
                "claim_id": 7,
                "text": "Nhận định thử nghiệm B",
                "category": "scientific",
                "priority": "high",
                "source_ids": [1],
                "evidence_text": "Evidence B",
                "supports": [
                    {
                        "text": "Evidence B",
                        "source_ids": [1],
                    },
                ],
            },
        ],
        "sources": [
            {
                "id": 0,
                "domain": "noaa.gov",
                "content_verified": False,
            },
            {
                "id": 1,
                "domain": "nature.com",
                "content_verified": False,
            },
        ],
    }


def make_result_data():

    return {
        "assessments": [
            {
                "claim_id": claim_id,
                "status": "supported",
                "confidence": "medium",
                "explanation": "Có bằng chứng phù hợp.",
                "corrected_text": None,
                "supporting_source_ids": [source_id],
                "contradicting_source_ids": [],
                "limitations": [
                    "Chưa xác minh tài liệu gốc."
                ],
                "script_action": "include",
            }
            for claim_id, source_id in [
                (6, 0),
                (7, 1),
            ]
        ]
    }


def make_result():

    return BatchAssessmentResult.model_validate(
        make_result_data()
    )


def make_response():

    return LLMResponse(
        text=json.dumps(
            make_result_data(),
            ensure_ascii=False,
        ),
        provider="mock",
        model="mock-model",
        input_tokens=100,
        output_tokens=50,
        thinking_tokens=10,
        total_tokens=160,
        finish_reason="STOP",
    )


@pytest.fixture
def engine():

    return AssessmentEngine()


@pytest.fixture
def mock_provider(monkeypatch):

    provider = MagicMock()

    provider.__enter__.return_value = provider

    provider.generate.return_value = (
        make_response()
    )

    factory = MagicMock(
        return_value=provider
    )

    monkeypatch.setattr(
        assessment_module,
        "get_llm_provider",
        factory,
    )

    return provider


@pytest.fixture
def isolated_storage(monkeypatch, tmp_path):

    monkeypatch.setattr(
        type(assessment_module.settings),
        "storage_dir",
        property(lambda self: tmp_path),
    )

    return tmp_path


def test_valid_identity(engine):

    engine.validate_identity(
        RESEARCH_ID,
        1,
    )


@pytest.mark.parametrize(
    "research_id,batch_id",
    [
        ("invalid", 1),
        ("../escape", 1),
        (RESEARCH_ID, 0),
        (RESEARCH_ID, -1),
        (RESEARCH_ID, True),
    ],
)
def test_invalid_identity(
    engine,
    research_id,
    batch_id,
):

    with pytest.raises(ValueError):

        engine.validate_identity(
            research_id,
            batch_id,
        )


def test_hash_stability(engine):

    payload = make_payload()

    assert engine.calculate_hash(payload) == (
        engine.calculate_hash(deepcopy(payload))
    )


def test_hash_changes(engine):

    payload = make_payload()

    original = engine.calculate_hash(payload)

    payload["topic"] = "New topic"

    assert engine.calculate_hash(payload) != original


def test_valid_result(engine):

    engine.validate_result(
        make_payload(),
        make_result(),
    )


def test_missing_claim(engine):

    data = make_result_data()

    data["assessments"].pop()

    result = (
        BatchAssessmentResult.model_validate(data)
    )

    with pytest.raises(ValueError):

        engine.validate_result(
            make_payload(),
            result,
        )


def test_unknown_claim(engine):

    data = make_result_data()

    data["assessments"][0]["claim_id"] = 999

    result = (
        BatchAssessmentResult.model_validate(data)
    )

    with pytest.raises(ValueError):

        engine.validate_result(
            make_payload(),
            result,
        )


def test_unknown_source(engine):

    data = make_result_data()

    data["assessments"][0][
        "supporting_source_ids"
    ] = [999]

    result = (
        BatchAssessmentResult.model_validate(data)
    )

    with pytest.raises(ValueError):

        engine.validate_result(
            make_payload(),
            result,
        )


def test_cross_claim_source(engine):

    data = make_result_data()

    data["assessments"][0][
        "supporting_source_ids"
    ] = [1]

    result = (
        BatchAssessmentResult.model_validate(data)
    )

    with pytest.raises(ValueError):

        engine.validate_result(
            make_payload(),
            result,
        )


def test_missing_limitations(engine):

    data = make_result_data()

    data["assessments"][0]["limitations"] = []

    result = (
        BatchAssessmentResult.model_validate(data)
    )

    with pytest.raises(ValueError):

        engine.validate_result(
            make_payload(),
            result,
        )


def test_assess_batch(engine, mock_provider):

    result, response = engine.assess_batch(
        make_payload()
    )

    assert len(result.assessments) == 2
    assert response.provider == "mock"

    mock_provider.generate.assert_called_once()


def test_generation_config(
    engine,
    mock_provider,
):

    engine.assess_batch(
        make_payload(),
        video_id=123,
    )

    kwargs = (
        mock_provider.generate.call_args.kwargs
    )

    assert kwargs["json_mode"] is True
    assert kwargs["operation"] == "fact_assessment"
    assert kwargs["video_id"] == 123

    assert kwargs["max_tokens"] == (
        assessment_module.settings
        .assessment_max_tokens
    )

    assert kwargs["thinking_level"] == (
        assessment_module.settings
        .assessment_thinking_level
    )


def test_incomplete_response(
    engine,
    mock_provider,
):

    response = make_response()

    response.finish_reason = "MAX_TOKENS"

    mock_provider.generate.return_value = response

    with pytest.raises(
        ValueError,
        match="Incomplete",
    ):

        engine.assess_batch(make_payload())


def test_empty_response(
    engine,
    mock_provider,
):

    response = make_response()
    response.text = ""

    mock_provider.generate.return_value = response

    with pytest.raises(
        ValueError,
        match="Empty",
    ):

        engine.assess_batch(make_payload())


def test_invalid_json(
    engine,
    mock_provider,
):

    response = make_response()
    response.text = "not valid json"

    mock_provider.generate.return_value = response

    with pytest.raises(ValueError):

        engine.assess_batch(make_payload())


def test_invalid_response_type(
    engine,
    mock_provider,
):

    mock_provider.generate.return_value = {}

    with pytest.raises(TypeError):

        engine.assess_batch(make_payload())


def test_build_report(engine):

    report = engine.build_report(
        make_payload(),
        make_result(),
        make_response(),
    )

    assert report["statistics"]["claim_count"] == 2

    assert report["statistics"]["statuses"] == {
        "supported": 2
    }

    assert report["statistics"]["script_actions"] == {
        "include": 2
    }

    assert report["usage"]["total_tokens"] == 160

    assert len(report["input_sha256"]) == 64

    assert report["assessments"][0][
        "original_text"
    ] == "Nhận định thử nghiệm A"


def test_no_false_verification(engine):

    report = engine.build_report(
        make_payload(),
        make_result(),
        make_response(),
    )

    assert report["assessment_status"] == "completed"
    assert report["verification_status"] == "pending"

    assert report["independent_verification"] is False
    assert report["publication_approved"] is False


def test_save_report(
    engine,
    isolated_storage,
):

    report = engine.build_report(
        make_payload(),
        make_result(),
        make_response(),
    )

    path = engine.save_report(report)

    assert path.is_file()

    saved = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert saved == report

    assert not list(
        path.parent.glob("*.tmp")
    )


def test_no_overwrite(
    engine,
    isolated_storage,
):

    report = engine.build_report(
        make_payload(),
        make_result(),
        make_response(),
    )

    path = engine.save_report(report)

    original = path.read_bytes()

    with pytest.raises(FileExistsError):

        engine.save_report(report)

    assert path.read_bytes() == original


def test_missing_input(
    engine,
    isolated_storage,
):

    with pytest.raises(FileNotFoundError):

        engine.load_input(
            RESEARCH_ID,
            1,
        )


def test_input_checkpoint_mismatch(
    engine,
    isolated_storage,
    monkeypatch,
):

    payload = make_payload()

    path = (
        isolated_storage
        / "verification"
        / "assessment_input"
        / RESEARCH_ID
        / "batch_001.json"
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    builder = MagicMock()

    builder.build_payload.return_value = {
        "different": True
    }

    monkeypatch.setattr(
        assessment_module,
        "AssessmentInputBuilder",
        lambda: builder,
    )

    with pytest.raises(
        ValueError,
        match="checkpoint mismatch",
    ):

        engine.load_input(
            RESEARCH_ID,
            1,
        )


def test_run(
    engine,
    mock_provider,
    isolated_storage,
    monkeypatch,
):

    monkeypatch.setattr(
        engine,
        "load_input",
        lambda *args: make_payload(),
    )

    path = engine.run(
        RESEARCH_ID,
        1,
    )

    assert path.is_file()

    mock_provider.generate.assert_called_once()


def test_run_existing_checkpoint(
    engine,
    mock_provider,
    isolated_storage,
):

    path = engine.get_output_path(
        RESEARCH_ID,
        1,
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        "{}",
        encoding="utf-8",
    )

    with pytest.raises(FileExistsError):

        engine.run(
            RESEARCH_ID,
            1,
        )

    mock_provider.generate.assert_not_called()


def test_failed_assessment_no_checkpoint(
    engine,
    mock_provider,
    isolated_storage,
    monkeypatch,
):

    monkeypatch.setattr(
        engine,
        "load_input",
        lambda *args: make_payload(),
    )

    response = make_response()

    response.finish_reason = "MAX_TOKENS"

    mock_provider.generate.return_value = response

    with pytest.raises(ValueError):

        engine.run(
            RESEARCH_ID,
            1,
        )

    path = engine.get_output_path(
        RESEARCH_ID,
        1,
    )

    assert not path.exists()
