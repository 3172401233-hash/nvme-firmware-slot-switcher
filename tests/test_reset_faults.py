"""Reset and reboot fault injection across the whole update cycle.

Acceptance: after any fault, both paths converge on the same usable
verified revision, the device never becomes unbootable, and device
unavailability stays at zero.
"""

import unittest

from nvme_fw import SlotState, UpdateStatus
from nvme_fw.faults import (
    controller_reset_hook,
    device_reset_hook,
    host_reboot_hook,
)

from tests.helpers import (
    FACTORY_REVISION,
    NEW_REVISION,
    make_image,
    make_rig,
)


class ResetFaultTest(unittest.TestCase):
    def assert_healthy(self, device, host, revision):
        self.assertTrue(device.bootable())
        self.assertTrue(host.consistent())
        self.assertEqual(host.active_revision(), revision)
        self.assertEqual(host.downtime, 0.0)
        for slot in device.store.slots():
            self.assertNotEqual(slot.state, SlotState.DOWNLOADING)

    def test_controller_reset_during_download(self):
        clock, device, host, manager = make_rig()
        manager.add_hook("per_chunk", controller_reset_hook(device, 0))
        result = manager.update(make_image())

        # The shared store is unaffected by a single-controller reset, so
        # the update completes and both paths agree.
        self.assertEqual(result.status, UpdateStatus.UPDATED)
        self.assert_healthy(device, host, NEW_REVISION)
        self.assertGreater(device.reset_count, 0)

    def test_device_reset_during_download_aborts_safely(self):
        clock, device, host, manager = make_rig()
        manager.add_hook("per_chunk", device_reset_hook(device))
        result = manager.update(make_image())

        # The volatile download buffer was wiped; both paths stay on the
        # factory revision and no partial image remains.
        self.assertEqual(result.status, UpdateStatus.ABORTED)
        self.assert_healthy(device, host, FACTORY_REVISION)

    def test_device_reset_after_download_before_activation(self):
        clock, device, host, manager = make_rig()
        manager.add_hook("before_activate", device_reset_hook(device))
        result = manager.update(make_image())

        # The verified image persisted in its slot; controllers reboot to
        # the old active image and the update still commits atomically.
        self.assertIn(
            result.status, (UpdateStatus.UPDATED, UpdateStatus.ABORTED)
        )
        self.assert_healthy(device, host, result.revision)

    def test_device_reset_after_activation(self):
        clock, device, host, manager = make_rig()
        manager.add_hook("after_activate", device_reset_hook(device))
        result = manager.update(make_image())

        # Activation is atomic, so the reset cannot split the view: both
        # controllers boot into the newly activated revision.
        self.assertEqual(result.status, UpdateStatus.UPDATED)
        self.assert_healthy(device, host, NEW_REVISION)

    def test_reset_at_every_hook_point_never_breaks_invariants(self):
        for point in FirmwareUpdateManagerHooks():
            clock, device, host, manager = make_rig()
            manager.add_hook(point, device_reset_hook(device))
            result = manager.update(make_image())

            self.assertIn(
                result.status, (UpdateStatus.UPDATED, UpdateStatus.ABORTED)
            )
            # Final revision is either fully old or fully new, never mixed.
            self.assertIn(
                result.revision, (FACTORY_REVISION, NEW_REVISION)
            )
            self.assert_healthy(device, host, result.revision)

    def test_reset_during_rollback_still_converges(self):
        clock, device, host, manager = make_rig()
        manager.update(make_image())
        manager.add_hook("after_activate", device_reset_hook(device))
        result = manager.rollback()

        self.assertEqual(result.status, UpdateStatus.ROLLED_BACK)
        self.assert_healthy(device, host, FACTORY_REVISION)

    def test_host_reboot_mid_update_preserves_only_usable_slot(self):
        # The reported failure: host reboots mid-cycle and cleanup must not
        # destroy the only usable slot.
        clock, device, host, manager = make_rig()
        manager.add_hook("per_chunk", host_reboot_hook(host, cleanup=True))
        result = manager.update(make_image())

        self.assertEqual(result.status, UpdateStatus.ABORTED)
        self.assertEqual(host.reboot_count, 1)
        self.assert_healthy(device, host, FACTORY_REVISION)
        self.assertEqual(len(device.store.bootable_slots()), 1)
        self.assertEqual(
            device.store.active_slot().revision, FACTORY_REVISION
        )

    def test_post_boot_cleanup_keeps_active_and_one_rollback_image(self):
        clock, device, host, manager = make_rig()
        manager.update(make_image("2.0.0"))
        manager.update(make_image("3.0.0"))
        host.reboot()
        manager.post_boot_cleanup()

        self.assertTrue(device.bootable())
        self.assertEqual(host.active_revision(), "3.0.0")
        self.assertEqual(len(device.store.stale_slots()), 1)
        self.assertEqual(host.downtime, 0.0)


def FirmwareUpdateManagerHooks():
    from nvme_fw import FirmwareUpdateManager
    return FirmwareUpdateManager.HOOK_POINTS


if __name__ == "__main__":
    unittest.main()
