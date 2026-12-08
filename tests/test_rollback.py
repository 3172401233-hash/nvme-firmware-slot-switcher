"""Rollback: both paths return to the same verified previous version."""

import unittest

from nvme_fw import RollbackUnavailableError, UpdateStatus

from tests.helpers import (
    FACTORY_REVISION,
    NEW_REVISION,
    make_image,
    make_rig,
)


class RollbackTest(unittest.TestCase):
    def test_rollback_restores_factory_revision_on_both_paths(self):
        clock, device, host, manager = make_rig()
        manager.update(make_image())
        result = manager.rollback()

        self.assertEqual(result.status, UpdateStatus.ROLLED_BACK)
        self.assertEqual(result.revision, FACTORY_REVISION)
        self.assertTrue(result.within_window)
        self.assertTrue(host.consistent())
        self.assertEqual(host.active_revision(), FACTORY_REVISION)
        self.assertEqual(host.downtime, 0.0)
        # The superseded new image remains verified for a possible redo.
        self.assertEqual(len(device.store.bootable_slots()), 2)

    def test_rollback_without_prior_update_is_refused(self):
        clock, device, host, manager = make_rig()
        with self.assertRaises(RollbackUnavailableError):
            manager.rollback()
        self.assertEqual(host.active_revision(), FACTORY_REVISION)

    def test_rollback_after_two_updates_returns_to_previous(self):
        clock, device, host, manager = make_rig()
        manager.update(make_image("2.0.0"))
        manager.update(make_image("3.0.0"))
        result = manager.rollback()

        self.assertEqual(result.status, UpdateStatus.ROLLED_BACK)
        self.assertEqual(result.revision, "2.0.0")
        self.assertEqual(host.active_revision(), "2.0.0")
        self.assertTrue(host.consistent())

    def test_update_and_rollback_fit_one_maintenance_window(self):
        clock, device, host, manager = make_rig()
        image = make_image()
        budget = manager.estimate_update_time(image) \
            + manager.estimate_rollback_time()
        start = clock.now

        manager.update(image)
        manager.rollback()

        self.assertLessEqual(clock.now - start, budget)
        self.assertEqual(host.active_revision(), FACTORY_REVISION)
        self.assertEqual(host.downtime, 0.0)


if __name__ == "__main__":
    unittest.main()
