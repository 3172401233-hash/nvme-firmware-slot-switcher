"""Firmware update orchestration across all controllers of the device.

Guarantees provided by :class:`FirmwareUpdateManager`:

* the active/only-usable slot is never overwritten (target selection plus
  store-level invariants);
* at least one verified image survives every point of the update cycle,
  so the device always boots after a reset;
* activation is atomic across controllers: every online controller is
  synced under the device lock, offline controllers resync from the shared
  store at boot, so both host paths always report the same revision;
* a corrupt image is rejected at verification and discarded, never
  activated;
* update and rollback durations are budgeted against the maintenance
  window, with rollback time reserved before activation is committed;
* after any failure (reset, lost download, blown window) both paths are
  left on the same usable, verified revision.
"""

from dataclasses import dataclass
from enum import Enum

from .errors import (
    FirmwareError,
    ImageVerificationError,
    MaintenanceWindowExceeded,
    NoSlotAvailableError,
    RollbackUnavailableError,
)
from .slots import SlotState


class UpdateStatus(Enum):
    UPDATED = "updated"
    ABORTED = "aborted"        # safe abort; device still on the old revision
    ROLLED_BACK = "rolled_back"


@dataclass
class UpdateResult:
    status: UpdateStatus
    revision: str
    started_at: float
    finished_at: float
    window_seconds: float
    message: str = ""

    @property
    def duration(self):
        return self.finished_at - self.started_at

    @property
    def within_window(self):
        return self.duration <= self.window_seconds


class _DownloadLost(FirmwareError):
    """A reset wiped the volatile download buffer mid-update."""


class FirmwareUpdateManager:
    DOWNLOAD_TIME_PER_CHUNK = 2.0
    VERIFY_TIME = 3.0
    ACTIVATE_TIME = 1.0
    CONSISTENCY_CHECK_TIME = 0.5
    # Reserved before activation so a rollback always fits the window.
    ROLLBACK_RESERVE = ACTIVATE_TIME + CONSISTENCY_CHECK_TIME

    HOOK_POINTS = (
        "before_download",
        "per_chunk",
        "after_download",
        "before_activate",
        "after_activate",
    )

    def __init__(self, device, host, window_seconds, clock=None):
        if window_seconds <= 0:
            raise ValueError("maintenance window must be positive")
        self._device = device
        self._host = host
        self._store = device.store
        self._clock = clock or device.clock
        self.window_seconds = float(window_seconds)
        self._hooks = {point: [] for point in self.HOOK_POINTS}
        self._rollback_stack = []

    # ------------------------------------------------------------------ hooks
    def add_hook(self, point, fn):
        """Register ``fn(manager, image)`` at a lifecycle hook point."""
        if point not in self._hooks:
            raise ValueError("unknown hook point %r" % (point,))
        self._hooks[point].append(fn)

    def _run_hooks(self, point, image):
        for fn in list(self._hooks[point]):
            fn(self, image)

    # ------------------------------------------------------------- estimation
    def estimate_update_time(self, image):
        return (
            image.chunks * self.DOWNLOAD_TIME_PER_CHUNK
            + self.VERIFY_TIME
            + self.ACTIVATE_TIME
            + self.CONSISTENCY_CHECK_TIME
            + self.ROLLBACK_RESERVE
        )

    def estimate_rollback_time(self):
        return self.ACTIVATE_TIME + self.CONSISTENCY_CHECK_TIME

    # ------------------------------------------------------------------ update
    def update(self, image):
        start = self._clock.now
        target = None
        try:
            self._ensure_window(start, self.estimate_update_time(image))
            target = self._select_target_slot()

            self._run_hooks("before_download", image)
            self._store.begin_download(target)
            for chunk in image.iter_chunks():
                self._run_hooks("per_chunk", image)
                self._ensure_download_alive(target)
                self._store.write_chunk(target, chunk)
                self._clock.advance(self.DOWNLOAD_TIME_PER_CHUNK)

            self._run_hooks("after_download", image)
            self._ensure_download_alive(target)
            self._store.finalize_download(
                target, image.revision, image.expected_checksum
            )
            self._clock.advance(self.VERIFY_TIME)

            # Commit only if activation, the consistency check, and a full
            # rollback still fit inside the window.
            self._ensure_window(
                start,
                self.ACTIVATE_TIME
                + self.CONSISTENCY_CHECK_TIME
                + self.ROLLBACK_RESERVE,
            )
            self._run_hooks("before_activate", image)
            previous = self._coordinated_activate(target)
            self._clock.advance(self.ACTIVATE_TIME)
            self._run_hooks("after_activate", image)

            revision = self._verify_consistency(expected=image.revision)
            self._clock.advance(self.CONSISTENCY_CHECK_TIME)
            if previous is not None:
                self._rollback_stack.append(previous.slot_id)
                self._retire_superseded_stales(keep=previous.slot_id)
            return self._result(UpdateStatus.UPDATED, revision, start)
        except MaintenanceWindowExceeded as exc:
            self._safe_abort(target)
            return self._result(
                UpdateStatus.ABORTED, self._current_revision(), start, str(exc)
            )
        except (ImageVerificationError, _DownloadLost) as exc:
            self._safe_abort(target)
            return self._result(
                UpdateStatus.ABORTED, self._current_revision(), start, str(exc)
            )

    # ---------------------------------------------------------------- rollback
    def rollback(self):
        start = self._clock.now
        target_id = self._next_rollback_slot()
        if target_id is None:
            raise RollbackUnavailableError(
                "no verified previous image to roll back to"
            )
        target = self._store.slot(target_id)
        self._ensure_window(start, self.estimate_rollback_time())
        self._run_hooks("before_activate", None)
        self._coordinated_activate(target_id)
        self._clock.advance(self.ACTIVATE_TIME)
        self._run_hooks("after_activate", None)
        revision = self._verify_consistency(expected=target.revision)
        self._clock.advance(self.CONSISTENCY_CHECK_TIME)
        return self._result(UpdateStatus.ROLLED_BACK, revision, start)

    # ---------------------------------------------------------------- cleanup
    def post_boot_cleanup(self):
        """Safe cleanup after a host reboot or device reset.

        Discards volatile partial downloads and retires older rollback
        images, always keeping the ACTIVE image and one STALE rollback
        image. Store invariants make it impossible to remove the only
        usable slot.
        """
        self._store.discard_partials()
        stales = self._store.stale_slots()
        keep = self._rollback_stack[-1] if self._rollback_stack else None
        for slot in stales:
            if keep is None:
                keep = slot.slot_id
                continue
            if slot.slot_id != keep:
                self._store.retire(slot.slot_id)

    # --------------------------------------------------------------- internals
    def _select_target_slot(self):
        slots = self._store.slots()
        for preferred in (SlotState.EMPTY, SlotState.STALE, SlotState.VALID):
            for slot in slots:
                if slot.state is preferred:
                    return slot.slot_id
        raise NoSlotAvailableError(
            "no safe slot available for a new firmware image"
        )

    def _coordinated_activate(self, slot_id):
        """Atomically switch the running image on every controller.

        The store swap and the sync of all online controllers happen under
        the device lock, so no host read can observe a mixed view. Offline
        controllers reload the ACTIVE slot from the shared store when they
        boot, which converges them to the same revision.
        """
        with self._device.lock:
            previous = self._store.activate(slot_id)
            for controller in self._device.controllers:
                if controller.online:
                    controller.sync()
            return previous

    def _ensure_download_alive(self, slot_id):
        if self._store.slot(slot_id).state is not SlotState.DOWNLOADING:
            raise _DownloadLost(
                "download to slot %d was lost (device reset); partial image "
                "discarded" % slot_id
            )

    def _ensure_window(self, start, needed):
        elapsed = self._clock.now - start
        if elapsed + needed > self.window_seconds:
            raise MaintenanceWindowExceeded(
                "need %.1fs more but only %.1fs remain in the maintenance "
                "window" % (needed, self.window_seconds - elapsed)
            )

    def _verify_consistency(self, expected):
        revision = self._host.active_revision()
        if expected is not None and revision != expected:
            raise FirmwareError(
                "post-activation revision %r does not match expected %r"
                % (revision, expected)
            )
        return revision

    def _current_revision(self):
        return self._host.active_revision()

    def _safe_abort(self, target):
        if target is not None:
            self._store.discard_download(target)
        self._store.discard_partials()
        self._store.require_bootable()

    def _next_rollback_slot(self):
        while self._rollback_stack:
            candidate = self._rollback_stack.pop()
            if self._store.slot(candidate).state is SlotState.STALE:
                return candidate
        stales = self._store.stale_slots()
        return stales[0].slot_id if stales else None

    def _retire_superseded_stales(self, keep):
        """Bound slot usage: keep exactly one verified rollback image.

        Older STALE images are retired only after the new image is active
        and verified on every path, so at least one verified version
        (the ACTIVE image) plus one rollback image always survive.
        """
        for slot in self._store.stale_slots():
            if slot.slot_id != keep:
                self._store.retire(slot.slot_id)

    def _result(self, status, revision, start, message=""):
        return UpdateResult(
            status=status,
            revision=revision,
            started_at=start,
            finished_at=self._clock.now,
            window_seconds=self.window_seconds,
            message=message,
        )
