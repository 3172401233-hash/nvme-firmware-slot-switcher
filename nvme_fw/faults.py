"""Fault-injection hook factories for reset and reboot scenarios.

Each factory returns a hook callable ``fn(manager, image)`` suitable for
:meth:`FirmwareUpdateManager.add_hook`.
"""


def controller_reset_hook(device, index=0):
    """Reset one controller; its peer keeps serving the host."""

    def hook(manager, image):
        device.reset_controller(index)

    return hook


def device_reset_hook(device):
    """Staggered device reset; volatile download buffers are lost."""

    def hook(manager, image):
        device.reset_staggered()

    return hook


def host_reboot_hook(host, cleanup=True):
    """Reboot the host, then run post-boot cleanup on the manager."""

    def hook(manager, image):
        host.reboot()
        if cleanup:
            manager.post_boot_cleanup()

    return hook
