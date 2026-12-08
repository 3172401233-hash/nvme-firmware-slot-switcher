"""Deterministic simulated clock used to model maintenance-window budgets."""


class SimulatedClock:
    """A monotonic clock advanced explicitly by simulated operations.

    Listeners are notified on every advance with (start, end) so that
    observers (e.g. the multipath host) can integrate unavailability.
    """

    def __init__(self):
        self._now = 0.0
        self._listeners = []

    @property
    def now(self):
        return self._now

    def add_listener(self, fn):
        self._listeners.append(fn)

    def advance(self, seconds):
        if seconds < 0:
            raise ValueError("cannot move the clock backwards")
        start = self._now
        self._now += seconds
        for fn in list(self._listeners):
            fn(start, self._now)
        return self._now
