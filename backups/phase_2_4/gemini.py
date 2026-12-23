from google import genai
from google.genai import types

from config.settings import settings
from core.logger import logger

from providers.llm_providers.base import (
    BaseLLMProvider,
    LLMResponse,
)


class GeminiProvider(BaseLLMProvider):

    def __init__(self) -> None:
        api_key = settings.gemini_api_key.get_secret_value()

        if not api_key:
            raise ValueError("GEMINI_API_KEY is missing")

        if not settings.gemini_model:
            raise ValueError("GEMINI_MODEL is missing")

        self.model = settings.gemini_model

        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=settings.llm_timeout * 1000,
            ),
        )

        logger.info(
            "Gemini provider initialized: {}",
            self.model,
        )

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=(
                settings.llm_temperature
                if temperature is None
                else temperature
            ),
            max_output_tokens=(
                settings.llm_max_tokens
                if max_tokens is None
                else max_tokens
            ),
            response_mime_type=(
                "application/json"
                if json_mode
                else "text/plain"
            ),
        )

        logger.info(
            "Generating content with {}",
            self.model,
        )

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=config,
        )

        text = response.text

        if not text or not text.strip():
            raise RuntimeError(
                "Gemini returned an empty response"
            )

        usage = response.usage_metadata

        finish_reason = None

        if response.candidates:
            reason = response.candidates[0].finish_reason

            if reason is not None:
                finish_reason = str(reason)

        result = LLMResponse(
            text=text,
            provider="gemini",
            model=self.model,
            input_tokens=(
                getattr(usage, "prompt_token_count", 0) or 0
            ),
            output_tokens=(
                getattr(usage, "candidates_token_count", 0) or 0
            ),
            total_tokens=(
                getattr(usage, "total_token_count", 0) or 0
            ),
            thinking_tokens=(
                getattr(usage, "thoughts_token_count", 0) or 0
            ),
            finish_reason=finish_reason,
        )

        logger.success(
            "Content generated | Input: {} | Output: {} | Total: {}",
            result.input_tokens,
            result.output_tokens,
            result.total_tokens,
        )

        return result

    def close(self) -> None:
        self.client.close()