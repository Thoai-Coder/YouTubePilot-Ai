from google import genai
from google.genai import types

from config.settings import settings
from core.logger import logger
from core.retry import execute_with_retry
from database.usage import record_llm_usage

from providers.llm_providers.base import (
    BaseLLMProvider,
    LLMResponse,
)
from providers.llm_providers.grounding import (
    GroundedResponse,
    extract_grounding,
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
                retry_options=types.HttpRetryOptions(
                    attempts=1,
                ),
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
        operation: str = "generate",
        video_id: int | None = None,
        thinking_level: str | None = None,
    ) -> LLMResponse:


        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")


        thinking_config = None

        if thinking_level is not None:

            level = thinking_level.strip().upper()

            allowed_levels = {
                "MINIMAL",
                "LOW",
                "MEDIUM",
                "HIGH",
                "XHIGH",
            }

            if level not in allowed_levels:
                raise ValueError(
                    f"Invalid thinking level: {level}"
                )

            thinking_config = types.ThinkingConfig(
                thinking_level=types.ThinkingLevel(level)
            )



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

            thinking_config=thinking_config,
        )


        logger.info(
            "Generation config | "
            "Max tokens: {} | Thinking: {}",
            config.max_output_tokens,
            thinking_level or "DEFAULT",
        )


        logger.info(
            "Generating | Model: {} | Operation: {}",
            self.model,
            operation,
        )

        def request():
            return self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=config,
            )

        response = execute_with_retry(
            operation=request,
            max_attempts=settings.llm_max_retries,
        )

        usage = response.usage_metadata

        finish_reason = None

        if response.candidates:
            reason = response.candidates[0].finish_reason

            if reason is not None:
                finish_reason = str(reason)

        result = LLMResponse(
            text=response.text or "",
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

        usage_id = record_llm_usage(
            response=result,
            operation=operation,
            video_id=video_id,
        )

        logger.info(
            "API usage recorded | ID: {}",
            usage_id,
        )

        if not result.text.strip():
            raise RuntimeError(
                "Gemini returned an empty response"
            )

        logger.success(
            "Generated | Input: {} | Output: {} | "
            "Thinking: {} | Total: {}",
            result.input_tokens,
            result.output_tokens,
            result.thinking_tokens,
            result.total_tokens,
        )

        return result

    def research(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        operation: str = "research",
        video_id: int | None = None,
    ) -> GroundedResponse:

        if not prompt.strip():
            raise ValueError("Research prompt cannot be empty")

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=[
                types.Tool(
                    google_search=types.GoogleSearch()
                )
            ],
            temperature=0.2,
            max_output_tokens=(
                settings.llm_max_tokens
                if max_tokens is None
                else max_tokens
            ),
        )

        logger.info(
            "Grounded research | Model: {}",
            self.model,
        )

        def request():
            return self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=config,
            )

        response = execute_with_retry(
            operation=request,
            max_attempts=settings.llm_max_retries,
        )

        usage = response.usage_metadata

        finish_reason = None

        if response.candidates:
            reason = response.candidates[0].finish_reason

            if reason is not None:
                finish_reason = str(reason)

        result = LLMResponse(
            text=response.text or "",
            provider="gemini",
            model=self.model,
            input_tokens=(
                getattr(usage, "prompt_token_count", 0) or 0
            ),
            output_tokens=(
                getattr(usage, "candidates_token_count", 0) or 0
            ),
            thinking_tokens=(
                getattr(usage, "thoughts_token_count", 0) or 0
            ),
            total_tokens=(
                getattr(usage, "total_token_count", 0) or 0
            ),
            finish_reason=finish_reason,
        )

        usage_id = record_llm_usage(
            response=result,
            operation=operation,
            video_id=video_id,
        )

        grounded = extract_grounding(
            response=response,
            result=result,
        )

        if not grounded.text.strip():
            raise RuntimeError("Empty research response")

        if not grounded.sources:
            raise RuntimeError(
                "Research returned no web sources"
            )

        logger.success(
            "Research completed | Sources: {} | "
            "Supports: {} | Tokens: {} | Usage ID: {}",
            len(grounded.sources),
            len(grounded.supports),
            grounded.total_tokens,
            usage_id,
        )

        return grounded

    def close(self) -> None:
        self.client.close()