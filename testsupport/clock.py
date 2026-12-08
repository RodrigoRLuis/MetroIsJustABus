"""A clock tests set and move by hand, so no test reads the real clock or sleeps."""

from datetime import datetime, timedelta


class FixedClock:
    def __init__(self, now: datetime):
        if now.tzinfo is None:
            raise ValueError("FixedClock needs an aware UTC instant")
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class TickingClock(FixedClock):
    """Each reading is one millisecond after the previous one, as a real clock moves on while
    concurrent requests wait for each other's locks."""

    def __call__(self) -> datetime:
        self.now += timedelta(milliseconds=1)
        return self.now
