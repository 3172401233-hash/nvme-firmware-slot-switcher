"""Shared fixtures for the firmware slot test suite."""

from nvme_fw import (
    FirmwareImage,
    FirmwareUpdateManager,
    MultipathHost,
    NVMeDevice,
    SimulatedClock,
)

FACTORY_REVISION = "1.0.0"
NEW_REVISION = "2.0.0"
WINDOW = 60.0


def make_image(revision=NEW_REVISION, chunks=4, corrupt=False):
    payload = ("payload-%s" % revision).encode("ascii")
    checksum = "0" * 64 if corrupt else None
    return FirmwareImage(revision, payload, expected_checksum=checksum,
                         chunks=chunks)


def make_rig(window=WINDOW, factory_revision=FACTORY_REVISION):
    clock = SimulatedClock()
    device = NVMeDevice.factory(revision=factory_revision, clock=clock)
    host = MultipathHost(device, clock)
    manager = FirmwareUpdateManager(device, host, window, clock)
    return clock, device, host, manager
