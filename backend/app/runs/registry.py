import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from pydantic_ai import CancellationToken


class RunBusyError(Exception):
    pass


class Runs:
    """One model run at a time per key (a Brand's Learning, a Session's Turn), within this
    process, and a way to stop the running one."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._tokens: dict[str, CancellationToken] = {}

    def busy(self, key: str) -> bool:
        lock = self._locks.get(key)
        return lock is not None and lock.locked()

    def stop(self, key: str) -> bool:
        """Asks the running run to stop. False if none runs."""
        token = self._tokens.get(key)
        if token is None:
            return False
        token.cancel()
        return True

    @asynccontextmanager
    async def start(self, key: str) -> AsyncGenerator[CancellationToken]:
        """Raises `RunBusyError` if a run holds the key."""
        if self.busy(key):
            raise RunBusyError(key)
        async with self._locks.setdefault(key, asyncio.Lock()):
            self._tokens[key] = token = CancellationToken()
            try:
                yield token
            finally:
                del self._tokens[key]
