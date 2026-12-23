from config.settings import settings
from providers.llm_providers.base import BaseLLMProvider


def get_llm_provider(
    provider: str | None = None,
) -> BaseLLMProvider:

    provider_name = (
        provider or settings.llm_provider
    ).strip().lower()

    if provider_name == "gemini":
        from providers.llm_providers.gemini import (
            GeminiProvider,
        )

        return GeminiProvider()

    raise ValueError(
        f"Unsupported LLM provider: {provider_name}"
    )