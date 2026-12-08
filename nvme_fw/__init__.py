"""Dual-controller NVMe firmware slot management with safe activation/rollback."""

from .clock import SimulatedClock
from .errors import (
    ControllerUnavailableError,
    DeviceNotBootableError,
    FirmwareError,
    ImageVerificationError,
    InconsistentViewError,
    MaintenanceWindowExceeded,
    NoSlotAvailableError,
    RollbackUnavailableError,
    SlotSafetyError,
)
from .image import FirmwareImage
from .slots import FirmwareSlot, SlotState, SlotStore
from .controller import Controller
from .device import NVMeDevice
from .host import MultipathHost
from .manager import FirmwareUpdateManager, UpdateResult, UpdateStatus

__all__ = [
    "SimulatedClock",
    "FirmwareError",
    "SlotSafetyError",
    "ImageVerificationError",
    "ControllerUnavailableError",
    "InconsistentViewError",
    "MaintenanceWindowExceeded",
    "NoSlotAvailableError",
    "RollbackUnavailableError",
    "DeviceNotBootableError",
    "FirmwareImage",
    "FirmwareSlot",
    "SlotState",
    "SlotStore",
    "Controller",
    "NVMeDevice",
    "MultipathHost",
    "FirmwareUpdateManager",
    "UpdateResult",
    "UpdateStatus",
]
