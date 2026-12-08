"""Multipath host view over the device's controllers.

The host tracks device unavailability (time with no usable path) via a clock
listener, and exposes consistency checks across all online paths.
"""

from .errors import ControllerUnavailableError, InconsistentViewError


class MultipathHost:
    HOST_REBOOT_TIME = 20.0  # simulated seconds; device stays up throughout

    def __init__(self, device, clock=None):
        self._device = device
        self._clock = clock or device.clock
        self.downtime = 0.0
        self.reboot_count = 0
        self._clock.add_listener(self._on_clock_advance)

    # ------------------------------------------------------------- downtime
    def _on_clock_advance(self, start, end):
        if not self.available():
            self.downtime += end - start

    def available(self):
        return self._device.bootable() and bool(
            self._device.online_controllers()
        )

    # ------------------------------------------------------------------ views
    def path_revisions(self):
        """Revision reported by each currently online path."""
        with self._device.lock:
            return {
                c.controller_id: c.read_revision()
                for c in self._device.controllers
                if c.online
            }

    def consistent(self):
        return len(set(self.path_revisions().values())) <= 1

    def active_revision(self):
        """The single revision every path agrees on, else raise."""
        with self._device.lock:
            revisions = set(self.path_revisions().values())
            if not revisions:
                raise ControllerUnavailableError("no online path to device")
            if len(revisions) > 1:
                raise InconsistentViewError(
                    "paths disagree on firmware revision: %s"
                    % sorted(revisions)
                )
            return revisions.pop()

    # ----------------------------------------------------------------- faults
    def reboot(self):
        """Host reboot: the device is untouched and remains available."""
        self._clock.advance(self.HOST_REBOOT_TIME)
        self.reboot_count += 1
