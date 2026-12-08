"""Exception hierarchy for firmware update orchestration."""


class FirmwareError(Exception):
    """Base class for all firmware management errors."""


class SlotSafetyError(FirmwareError):
    """A slot operation would destroy the only usable firmware image."""


class ImageVerificationError(FirmwareError):
    """A downloaded image failed checksum verification."""


class ControllerUnavailableError(FirmwareError):
    """A controller is offline and cannot serve requests."""


class InconsistentViewError(FirmwareError):
    """Multipath paths report different firmware revisions."""


class MaintenanceWindowExceeded(FirmwareError):
    """The operation cannot finish inside the maintenance window."""


class NoSlotAvailableError(FirmwareError):
    """No slot can safely accept a new firmware image."""


class RollbackUnavailableError(FirmwareError):
    """No verified previous image exists to roll back to."""


class DeviceNotBootableError(FirmwareError):
    """No slot holds a bootable, verified firmware image."""
