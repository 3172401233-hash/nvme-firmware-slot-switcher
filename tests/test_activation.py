"""Happy-path activation: correct revision, zero downtime, inside window."""

import unittest

from nvme_fw import SlotState, UpdateStatus

from tests.helpers import (
    FACTORY_REVISION,
    NEW_REVISION,
    make_image,
    make_rig,
)


class ActivationTest(unittest.TestCase):
    def test_successful_update(self):
        clock, device, host, manager = make_rig()
        result = manager.update(make_image())

        self.assertEqual(result.status, UpdateStatus.UPDATED)
        self.assertEqual(result.revision, NEW_REVISION)
        self.assertTrue(result.within_window)

        # Both paths report the new revision: zero wrong-revision reads.
        self.assertTrue(host.consistent())
        self.assertEqual(host.active_revision(), NEW_REVISION)
        self.assertEqual(
            set(host.path_revisions().values()), {NEW_REVISION}
        )

        # Zero device unavailability across the whole cycle.
        self.assertEqual(host.downtime, 0.0)

        # The previous verified image survives as the rollback image.
        stales = device.store.stale_slots()
        self.assertEqual(len(stales), 1)
        self.assertEqual(stales[0].revision, FACTORY_REVISION)
        self.assertEqual(
            device.store.active_slot().revision, NEW_REVISION
        )

    def test_update_never_touches_active_slot(self):
        clock, device, host, manager = make_rig()
        active_before = device.store.active_slot().slot_id
        manager.update(make_image())
        # The old active slot was demoted, not overwritten.
        self.assertEqual(
            device.store.slot(active_before).state, SlotState.STALE
        )
        self.assertEqual(
            device.store.slot(active_before).revision, FACTORY_REVISION
        )

    def test_corrupt_image_aborts_without_state_change(self):
        clock, device, host, manager = make_rig()
        result = manager.update(make_image(corrupt=True))

        self.assertEqual(result.status, UpdateStatus.ABORTED)
        self.assertEqual(result.revision, FACTORY_REVISION)
        self.assertEqual(host.active_revision(), FACTORY_REVISION)
        self.assertTrue(host.consistent())
        self.assertEqual(host.downtime, 0.0)
        # No partial or unverified image lingers in any slot.
        for slot in device.store.slots():
            self.assertNotEqual(slot.state, SlotState.DOWNLOADING)
        self.assertEqual(len(device.store.bootable_slots()), 1)

    def test_sequential_updates_keep_one_rollback_image(self):
        clock, device, host, manager = make_rig()
        manager.update(make_image("2.0.0"))
        result = manager.update(make_image("3.0.0"))

        self.assertEqual(result.status, UpdateStatus.UPDATED)
        self.assertEqual(host.active_revision(), "3.0.0")
        stales = device.store.stale_slots()
        self.assertEqual(len(stales), 1)
        self.assertEqual(stales[0].revision, "2.0.0")
        self.assertEqual(host.downtime, 0.0)


if __name__ == "__main__":
    unittest.main()
