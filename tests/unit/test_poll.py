import pytest

from abx.poll import PollError, PollTimeoutError, poll_until


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.now += s


def test_returns_first_done_value():
    states = iter(["PENDING", "RUNNING", "DONE"])
    clock = FakeClock()
    got = poll_until(
        lambda: next(states),
        done=lambda s: s == "DONE",
        what="op",
        timeout_s=60,
        poll_s=5,
        sleep=clock.sleep,
        clock=clock,
    )
    assert got == "DONE"
    assert clock.now == 10


def test_failure_raises_with_reason():
    with pytest.raises(PollError, match="op failed: boom"):
        poll_until(
            lambda: "FAILED",
            done=lambda s: s == "DONE",
            failed=lambda s: "boom" if s == "FAILED" else None,
            what="op",
            timeout_s=60,
            poll_s=1,
            sleep=lambda _: None,
            clock=lambda: 0.0,
        )


def test_timeout_names_last_state():
    clock = FakeClock()
    with pytest.raises(PollTimeoutError, match=r"op not done after 10s \(last state: RUNNING\)"):
        poll_until(
            lambda: "RUNNING",
            done=lambda s: s == "DONE",
            describe=str,
            what="op",
            timeout_s=10,
            poll_s=4,
            sleep=clock.sleep,
            clock=clock,
        )
