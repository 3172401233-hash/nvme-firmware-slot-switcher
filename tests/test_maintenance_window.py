"""Maintenance-window budgeting for update and rollback."""

import unittest

from nvme_fw import UpdateStatus

from tests.helpers import (
    FACTORY_REVISION,
    NEW_REVISION,
    make_image,
    make_rig,
)


class MaintenanceWindowTest(unittest.TestCase):
    def test_update_completes_within_window(self):
        clock, device, host, manager = make_rig()
        image = make_image()
        result = manager.update(image)

        self.assertEqual(result.status, UpdateStatus.UPDATED)
        self.assertTrue(result.within_window)
        self.assertLessEqual(
            result.duration, manager.estimate_update_time(image)
        )

    def test_tight_window_aborts_before_any_change(self):
        # Window smaller than the full estimate: refuse up front.
        clock, device, host, manager = make_rig(window=5.0)
        result = manager.update(make_image())

        self.assertEqual(result.status, UpdateStatus.ABORTED)
        self.assertEqual(result.revision, FACTORY_REVISION)
        self.assertLessEqual(result.duration, 5.0)
        self.assertEqual(host.active_revision(), FACTORY_REVISION)
        self.assertEqual(host.downtime, 0.0)

    def test_window_blown_mid_update_aborts_before_activation(self):
        # Enough window to download and verify, but not to also reserve
        # activation + check + rollback: must abort before activating.
        image = make_image()
        download_and_verify = image.chunks * 2.0 + 3.0
        clock, device, host, manager = make_rig(
            window=download_and_verify + 1.0
        )
        result = manager.update(image)

        self.assertEqual(result.status, UpdateStatus.ABORTED)
        self.assertEqual(result.revision, FACTORY_REVISION)
        self.assertEqual(host.active_revision(), FACTORY_REVISION)
        self.assertTrue(host.consistent())
        self.assertEqual(host.downtime, 0.0)

    def test_rollback_time_is_reserved_before_activation(self):
        clock, device, host, manager = make_rig()
        image = make_image()
        result = manager.update(image)
        self.assertEqual(result.status, UpdateStatus.UPDATED)

        rollback = manager.rollback()
        self.assertEqual(rollback.status, UpdateStatus.ROLLED_BACK)
        self.assertTrue(rollback.within_window)
        self.assertLessEqual(
            rollback.duration, manager.estimate_rollback_time()
        )
        self.assertEqual(host.active_revision(), FACTORY_REVISION)

    def test_window_boundary_just_fits(self):
        image = make_image()
        clock, device, host, manager = make_rig()
        exact = manager.estimate_update_time(image)
        clock2, device2, host2, manager2 = make_rig(window=exact)
        result = manager2.update(image)

        self.assertEqual(result.status, UpdateStatus.UPDATED)
        self.assertEqual(result.revision, NEW_REVISION)
        self.assertLessEqual(result.duration, exact)


if __name__ == "__main__":
    unittest.main()
