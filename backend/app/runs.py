"""What Learning and Turns share as model runs: one run at a time per key, and model-service
failures worded for the user."""

import asyncio

from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError, UserError


class OneAtATime:
    """One run at a time per key (a Brand's Learning, a Session's Turn), within this process."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def busy(self, key: str) -> bool:
        lock = self._locks.get(key)
        return lock is not None and lock.locked()

    def lock(self, key: str) -> asyncio.Lock:
        return self._locks.setdefault(key, asyncio.Lock())


def model_service_failure(error: Exception) -> str | None:
    match error:
        case UserError():
            return 'The model is not set up (check OPENROUTER_API_KEY); see the server log.'
        case ModelHTTPError(status_code=401 | 402 | 403 as code):
            return f'The model service refused the request ({code}): check the API key and credit.'
        case ModelAPIError():
            return f'The model service failed ({type(error).__name__}); try again later.'
        case _:
            return None
