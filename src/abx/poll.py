"""One polling loop for every long-running workspace operation.

Genie benchmark runs, AI Search index syncs, extraction statements and App
deployments all follow the same shape: fetch a status, stop on success, raise on
a terminal failure, give up at a deadline. ``sleep`` and ``clock`` are injected
so tests run instantly and deterministically.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)


class PollError(RuntimeError):
    """The polled operation reached a terminal failure state."""


class PollTimeoutError(TimeoutError):
    """The polled operation did not finish before the deadline."""


def _never_failed(_: object) -> str | None:
    return None


def poll_until[T](
    fetch: Callable[[], T],
    *,
    done: Callable[[T], bool],
    what: str,
    timeout_s: float,
    poll_s: float,
    failed: Callable[[T], str | None] = _never_failed,
    describe: Callable[[T], str] = repr,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> T:
    """Call ``fetch`` until ``done`` holds; return the last value.

    ``failed`` returns a reason when the value is a terminal failure, which
    raises ``PollError``. Reaching ``timeout_s`` raises ``PollTimeoutError`` naming
    the last state seen.
    """
    deadline = clock() + timeout_s
    while True:
        value = fetch()
        if done(value):
            return value
        reason = failed(value)
        if reason is not None:
            msg = f"{what} failed: {reason}"
            raise PollError(msg)
        state = describe(value)
        if clock() >= deadline:
            msg = f"{what} not done after {timeout_s:g}s (last state: {state})"
            raise PollTimeoutError(msg)
        log.info("waiting for %s: %s", what, state)
        sleep(poll_s)
