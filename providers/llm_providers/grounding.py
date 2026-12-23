from dataclasses import dataclass, field

from providers.llm_providers.base import LLMResponse


@dataclass
class GroundingSource:
    id: int
    title: str
    url: str


@dataclass
class GroundingSupport:
    text: str
    source_ids: list[int] = field(default_factory=list)
    start_index: int | None = None
    end_index: int | None = None


@dataclass
class GroundedResponse(LLMResponse):
    search_queries: list[str] = field(default_factory=list)
    sources: list[GroundingSource] = field(default_factory=list)
    supports: list[GroundingSupport] = field(default_factory=list)


def extract_grounding(
    response,
    result: LLMResponse,
) -> GroundedResponse:

    grounded = GroundedResponse(
        text=result.text,
        provider=result.provider,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        thinking_tokens=result.thinking_tokens,
        total_tokens=result.total_tokens,
        finish_reason=result.finish_reason,
    )

    if not response.candidates:
        return grounded

    metadata = response.candidates[0].grounding_metadata

    if metadata is None:
        return grounded

    grounded.search_queries = list(
        metadata.web_search_queries or []
    )

    for index, chunk in enumerate(
        metadata.grounding_chunks or []
    ):
        web = getattr(chunk, "web", None)

        if web and web.uri:
            grounded.sources.append(
                GroundingSource(
                    id=index,
                    title=web.title or "",
                    url=web.uri,
                )
            )

    valid_source_ids = {
        source.id for source in grounded.sources
    }

    for support in metadata.grounding_supports or []:

        segment = support.segment

        if segment is None:
            continue

        source_ids = [
            index
            for index in (
                support.grounding_chunk_indices or []
            )
            if index in valid_source_ids
        ]

        grounded.supports.append(
            GroundingSupport(
                text=segment.text or "",
                source_ids=source_ids,
                start_index=segment.start_index,
                end_index=segment.end_index,
            )
        )

    return grounded