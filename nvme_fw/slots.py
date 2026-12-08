"""Persistent firmware slot store shared by all controllers of the device.

Safety invariants enforced here (they hold regardless of what the update
manager does):

* the ACTIVE slot can never be downloaded into, retired, or discarded;
* a bootable slot may never be destroyed while it is the *only* bootable
  slot, so the device always keeps at least one verified image;
* activation is atomic under the store lock: the old ACTIVE becomes STALE
  (kept as the rollback image) and the target becomes ACTIVE in one step.
"""

import threading
from dataclasses import dataclass, field
from enum import Enum

from .errors import DeviceNotBootableError, SlotSafetyError
from .image import sha256_hex


class SlotState(Enum):
    EMPTY = "empty"            # no image
    DOWNLOADING = "downloading"  # partial image, volatile, not bootable
    VALID = "valid"            # complete, checksum-verified, bootable
    ACTIVE = "active"          # currently running image
    STALE = "stale"            # previously active, still verified (rollback)


BOOTABLE_STATES = frozenset(
    (SlotState.VALID, SlotState.ACTIVE, SlotState.STALE)
)


@dataclass
class FirmwareSlot:
    slot_id: int
    state: SlotState = SlotState.EMPTY
    revision: str = None
    checksum: str = None
    buffer: bytearray = field(default_factory=bytearray)

    @property
    def bootable(self):
        return self.state in BOOTABLE_STATES


class SlotStore:
    def __init__(self, num_slots=3):
        if num_slots < 2:
            raise ValueError("safe update requires at least two slots")
        self._slots = {
            slot_id: FirmwareSlot(slot_id=slot_id)
            for slot_id in range(1, num_slots + 1)
        }
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ views
    def slot(self, slot_id):
        return self._slots[slot_id]

    def slots(self):
        with self.lock:
            return [self._slots[k] for k in sorted(self._slots)]

    def bootable_slots(self):
        with self.lock:
            return [s for s in self.slots() if s.bootable]

    def active_slot(self):
        with self.lock:
            for slot in self._slots.values():
                if slot.state is SlotState.ACTIVE:
                    return slot
            return None

    def stale_slots(self):
        with self.lock:
            return [s for s in self.slots() if s.state is SlotState.STALE]

    # --------------------------------------------------------------- mutators
    def load_factory_image(self, revision, payload=b"factory"):
        """Initial manufacturing state: slot 1 runs the factory image."""
        with self.lock:
            slot = self._slots[1]
            slot.state = SlotState.ACTIVE
            slot.revision = revision
            slot.checksum = sha256_hex(payload)
            slot.buffer = bytearray(payload)

    def begin_download(self, slot_id):
        with self.lock:
            slot = self._slots[slot_id]
            if slot.state is SlotState.ACTIVE:
                raise SlotSafetyError(
                    "refusing to overwrite the active slot %d" % slot_id
                )
            if slot.state is SlotState.DOWNLOADING:
                raise SlotSafetyError(
                    "slot %d already has a download in progress" % slot_id
                )
            if slot.bootable and len(self.bootable_slots()) <= 1:
                raise SlotSafetyError(
                    "refusing to overwrite the only usable slot %d" % slot_id
                )
            slot.state = SlotState.DOWNLOADING
            slot.revision = None
            slot.checksum = None
            slot.buffer = bytearray()

    def write_chunk(self, slot_id, data):
        with self.lock:
            slot = self._slots[slot_id]
            if slot.state is not SlotState.DOWNLOADING:
                raise SlotSafetyError(
                    "slot %d is not accepting download data" % slot_id
                )
            slot.buffer.extend(data)

    def finalize_download(self, slot_id, revision, expected_checksum):
        """Verify the downloaded image; a bad image is discarded, never kept."""
        with self.lock:
            slot = self._slots[slot_id]
            if slot.state is not SlotState.DOWNLOADING:
                raise SlotSafetyError(
                    "slot %d has no download to finalize" % slot_id
                )
            actual = sha256_hex(bytes(slot.buffer))
            if actual != expected_checksum:
                self._reset_slot(slot)
                from .errors import ImageVerificationError
                raise ImageVerificationError(
                    "slot %d image checksum mismatch; partial image discarded"
                    % slot_id
                )
            slot.state = SlotState.VALID
            slot.revision = revision
            slot.checksum = actual

    def activate(self, slot_id):
        """Atomically make ``slot_id`` the running image.

        The previously active image is demoted to STALE (never destroyed),
        so a verified rollback image always survives activation.
        """
        with self.lock:
            slot = self._slots[slot_id]
            if slot.state not in (SlotState.VALID, SlotState.STALE):
                raise SlotSafetyError(
                    "cannot activate slot %d in state %s: only verified "
                    "images may be activated" % (slot_id, slot.state.value)
                )
            previous = self.active_slot()
            if previous is not None and previous.slot_id != slot_id:
                previous.state = SlotState.STALE
            slot.state = SlotState.ACTIVE
            return previous

    def discard_download(self, slot_id):
        with self.lock:
            slot = self._slots[slot_id]
            if slot.state is SlotState.DOWNLOADING:
                self._reset_slot(slot)

    def discard_partials(self):
        """Volatile download buffers do not survive a device reset."""
        with self.lock:
            for slot in self._slots.values():
                if slot.state is SlotState.DOWNLOADING:
                    self._reset_slot(slot)

    def retire(self, slot_id):
        """Reclaim a stale/verified slot during cleanup.

        Cleanup may never remove the running image, and may never remove the
        last remaining bootable image.
        """
        with self.lock:
            slot = self._slots[slot_id]
            if slot.state is SlotState.ACTIVE:
                raise SlotSafetyError(
                    "refusing to retire the active slot %d" % slot_id
                )
            if not slot.bootable:
                self._reset_slot(slot)
                return
            if len(self.bootable_slots()) <= 1:
                raise SlotSafetyError(
                    "refusing to retire the only usable slot %d" % slot_id
                )
            self._reset_slot(slot)

    # ---------------------------------------------------------------- helpers
    def require_bootable(self):
        if self.active_slot() is None:
            raise DeviceNotBootableError("no active verified firmware image")

    @staticmethod
    def _reset_slot(slot):
        slot.state = SlotState.EMPTY
        slot.revision = None
        slot.checksum = None
        slot.buffer = bytearray()
