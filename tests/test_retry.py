import pytest

from core.retry import execute_with_retry


class FakeAPIError(Exception):

    def __init__(self, code: int):
        self.code = code
        super().__init__(f"API error {code}")


def test_retry_success(monkeypatch):

    monkeypatch.setattr(
        "core.retry.time.sleep",
        lambda seconds: None,
    )

    attempts = 0

    def operation():
        nonlocal attempts
        attempts += 1

        if attempts < 3:
            raise FakeAPIError(503)

        return "success"

    result = execute_with_retry(operation)

    assert result == "success"
    assert attempts == 3


def test_no_retry_for_bad_request():

    attempts = 0

    def operation():
        nonlocal attempts
        attempts += 1
        raise FakeAPIError(400)

    with pytest.raises(FakeAPIError):
        execute_with_retry(operation)

    assert attempts == 1


def test_retry_limit(monkeypatch):

    monkeypatch.setattr(
        "core.retry.time.sleep",
        lambda seconds: None,
    )

    attempts = 0

    def operation():
        nonlocal attempts
        attempts += 1
        raise FakeAPIError(503)

    with pytest.raises(FakeAPIError):
        execute_with_retry(
            operation,
            max_attempts=3,
        )

    assert attempts == 3