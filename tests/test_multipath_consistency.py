"""Cross-controller view consistency under multipath access."""

import unittest

from nvme_fw import InconsistentViewError

from tests.helpers import (
    FACTORY_REVISION,
    NEW_REVISION,
    make_image,
    make_rig,
)


class MultipathConsistencyTest(unittest.TestCase):
    def test_paths_agree_before_and_after_update(self):
        clock, device, host, manager = make_rig()
        self.assertEqual(
            set(host.path_revisions().values()), {FACTORY_REVISION}
        )
        manager.update(make_image())
        revisions = host.path_revisions()
        self.assertEqual(len(revisions), 2)
        self.assertEqual(set(revisions.values()), {NEW_REVISION})

    def test_host_detects_desynced_controller_view(self):
        # Reproduce the original bug shape: one controller's cached view
        # was never refreshed after activation. The multipath layer must
        # refuse to report a revision instead of silently picking one.
        clock, device, host, manager = make_rig()
        manager.update(make_image())
        device.controllers[1]._view_revision = FACTORY_REVISION

        self.assertFalse(host.consistent())
        with self.assertRaises(InconsistentViewError):
            host.active_revision()

    def test_reset_controller_converges_to_shared_revision(self):
        clock, device, host, manager = make_rig()
        manager.update(make_image())
        # Corrupt the cached view, then reset: boot reloads from the store.
        device.controllers[0]._view_revision = FACTORY_REVISION
        device.reset_controller(0)

        self.assertTrue(host.consistent())
        self.assertEqual(host.active_revision(), NEW_REVISION)
        self.assertEqual(host.downtime, 0.0)

    def test_io_continues_on_peer_path_during_controller_reset(self):
        clock, device, host, manager = make_rig()
        device.reset_controller(1)
        # The peer path served the host for the entire reset window.
        self.assertEqual(host.downtime, 0.0)
        self.assertTrue(host.available())
        self.assertEqual(host.active_revision(), FACTORY_REVISION)


if __name__ == "__main__":
    unittest.main()
