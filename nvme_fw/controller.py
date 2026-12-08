"""A single NVMe controller with a cached firmware view.

Each controller caches the revision it reports to the host. The cache is
refreshed only by :meth:`sync` (driven by the update manager's coordinated
activation) or by :meth:`boot` (after a controller reset). Because every
refresh path reads the shared store's ACTIVE slot, controllers can never
durably disagree about the running revision.
"""

from .errors import ControllerUnavailableError, DeviceNotBootableError


class Controller:
    RESET_TIME = 5.0  # simulated seconds a controller reset takes

    def __init__(self, controller_id, store, clock):
        self.controller_id = controller_id
        self._store = store
        self._clock = clock
        self.online = False
        self._view_slot = None
        self._view_revision = None

    # ------------------------------------------------------------- lifecycle
    def boot(self):
        active = self._store.active_slot()
        if active is None:
            self.online = False
            self._view_slot = None
            self._view_revision = None
            raise DeviceNotBootableError(
                "controller %s cannot boot: no verified active image"
                % self.controller_id
            )
        self._view_slot = active.slot_id
        self._view_revision = active.revision
        self.online = True

    def reset(self):
        """Controller-level reset; the peer controller keeps serving I/O."""
        self.online = False
        self._clock.advance(self.RESET_TIME)
        self.boot()

    # ------------------------------------------------------------------ views
    def sync(self):
        """Refresh the cached view from the shared store (online only)."""
        if not self.online:
            raise ControllerUnavailableError(
                "controller %s is offline" % self.controller_id
            )
        active = self._store.active_slot()
        if active is None:
            raise DeviceNotBootableError("no verified active image")
        self._view_slot = active.slot_id
        self._view_revision = active.revision

    def read_revision(self):
        if not self.online:
            raise ControllerUnavailableError(
                "controller %s is offline" % self.controller_id
            )
        return self._view_revision

    def read_active_slot(self):
        if not self.online:
            raise ControllerUnavailableError(
                "controller %s is offline" % self.controller_id
            )
        return self._view_slot
