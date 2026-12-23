from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    thinking_tokens: int = 0
    finish_reason: str | None = None


class BaseLLMProvider(ABC):


    @abstractmethod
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

        raise NotImplementedError


    @abstractmethod

    def research(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        operation: str = "research",
        video_id: int | None = None,
    ) -> LLMResponse:
        raise NotImplementedError(
            "This provider does not support web research"
        )

    def close(self) -> None:
        raise NotImplementedError

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):
        self.close()