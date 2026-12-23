from types import SimpleNamespace

from providers.llm_providers.base import LLMResponse
from providers.llm_providers.grounding import extract_grounding


def make_result():
    return LLMResponse(
        text="The ocean is deep.",
        provider="gemini",
        model="test-model",
        input_tokens=100,
        output_tokens=50,
        thinking_tokens=20,
        total_tokens=170,
    )


def test_extract_grounding():

    metadata = SimpleNamespace(
        web_search_queries=["ocean depth"],
        grounding_chunks=[
            SimpleNamespace(
                web=SimpleNamespace(
                    title="NOAA",
                    uri="https://example.com/source",
                )
            )
        ],
        grounding_supports=[
            SimpleNamespace(
                segment=SimpleNamespace(
                    text="The ocean is deep.",
                    start_index=0,
                    end_index=18,
                ),
                grounding_chunk_indices=[0],
            )
        ],
    )

    response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=metadata
            )
        ]
    )

    grounded = extract_grounding(
        response,
        make_result(),
    )

    assert grounded.total_tokens == 170
    assert len(grounded.sources) == 1
    assert len(grounded.supports) == 1
    assert grounded.sources[0].id == 0
    assert grounded.sources[0].title == "NOAA"
    assert grounded.supports[0].source_ids == [0]


def test_missing_grounding():

    response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=None
            )
        ]
    )

    grounded = extract_grounding(
        response,
        make_result(),
    )

    assert grounded.sources == []
    assert grounded.supports == []
    assert grounded.search_queries == []


def test_invalid_source_reference():

    metadata = SimpleNamespace(
        web_search_queries=[],
        grounding_chunks=[
            SimpleNamespace(web=None),
            SimpleNamespace(
                web=SimpleNamespace(
                    title="Example",
                    uri="https://example.com",
                )
            ),
        ],
        grounding_supports=[
            SimpleNamespace(
                segment=SimpleNamespace(
                    text="Example fact",
                    start_index=0,
                    end_index=12,
                ),
                grounding_chunk_indices=[0, 1, 99],
            )
        ],
    )

    response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=metadata
            )
        ]
    )

    grounded = extract_grounding(
        response,
        make_result(),
    )

    assert grounded.sources[0].id == 1
    assert grounded.supports[0].source_ids == [1]