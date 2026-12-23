import random
import time

from collections.abc import Callable
from typing import TypeVar

from core.logger import logger


T = TypeVar("T")


def is_retryable_error(exc: Exception) -> bool:
    status_code = getattr(exc, "code", None)

    if status_code is None:
        status_code = getattr(exc, "status_code", None)

    if status_code in {
        408, 429, 500, 502, 503, 504
    }:
        return True

    return isinstance(
        exc,
        (TimeoutError, ConnectionError),
    )


def execute_with_retry(
    operation: Callable[[], T],
    max_attempts: int = 3,
    base_delay: float = 2.0,
    max_delay: float = 60.0,
) -> T:

    if max_attempts < 1:
        raise ValueError(
            "max_attempts must be at least 1"
        )

    for attempt in range(1, max_attempts + 1):

        try:
            return operation()

        except Exception as exc:

            if not is_retryable_error(exc):
                raise

            if attempt >= max_attempts:
                raise

            delay = min(
                max_delay,
                base_delay * (2 ** (attempt - 1))
                + random.uniform(0, 1),
            )

            logger.warning(
                "Attempt {}/{} failed | {} | "
                "Retrying in {:.1f}s",
                attempt,
                max_attempts,
                type(exc).__name__,
                delay,
            )

            time.sleep(delay)

    raise RuntimeError("Retry loop exhausted")