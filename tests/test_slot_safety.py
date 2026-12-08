"""Store-level invariants: the only usable slot is never destroyed."""

import unittest

from nvme_fw import (
    ImageVerificationError,
    SlotSafetyError,
    SlotState,
    SlotStore,
)

from tests.helpers import make_image


class SlotSafetyTest(unittest.TestCase):
    def setUp(self):
        self.store = SlotStore(num_slots=3)
        self.store.load_factory_image("1.0.0")

    def test_cannot_download_into_active_slot(self):
        with self.assertRaises(SlotSafetyError):
            self.store.begin_download(1)

    def test_cannot_overwrite_only_usable_slot(self):
        # Manually craft a store whose single bootable image is not active.
        store = SlotStore(num_slots=2)
        slot = store.slot(1)
        slot.state = SlotState.VALID
        slot.revision = "9.9.9"
        with self.assertRaises(SlotSafetyError):
            store.begin_download(1)

    def test_cannot_retire_active_slot(self):
        with self.assertRaises(SlotSafetyError):
            self.store.retire(1)

    def test_cannot_retire_last_bootable_slot(self):
        store = SlotStore(num_slots=2)
        slot = store.slot(2)
        slot.state = SlotState.STALE
        slot.revision = "0.9.0"
        with self.assertRaises(SlotSafetyError):
            store.retire(2)

    def test_activate_requires_verified_image(self):
        with self.assertRaises(SlotSafetyError):
            self.store.activate(2)  # EMPTY
        self.store.begin_download(2)
        with self.assertRaises(SlotSafetyError):
            self.store.activate(2)  # DOWNLOADING, unverified

    def test_activation_demotes_previous_to_stale(self):
        image = make_image("2.0.0")
        self.store.begin_download(2)
        for chunk in image.iter_chunks():
            self.store.write_chunk(2, chunk)
        self.store.finalize_download(2, image.revision,
                                     image.expected_checksum)
        previous = self.store.activate(2)
        self.assertEqual(previous.slot_id, 1)
        self.assertEqual(self.store.slot(1).state, SlotState.STALE)
        self.assertEqual(self.store.slot(2).state, SlotState.ACTIVE)
        # The rollback image survives activation.
        self.assertEqual(len(self.store.bootable_slots()), 2)

    def test_corrupt_image_is_rejected_and_discarded(self):
        image = make_image("2.0.0", corrupt=True)
        self.store.begin_download(2)
        for chunk in image.iter_chunks():
            self.store.write_chunk(2, chunk)
        with self.assertRaises(ImageVerificationError):
            self.store.finalize_download(2, image.revision,
                                         image.expected_checksum)
        self.assertEqual(self.store.slot(2).state, SlotState.EMPTY)
        # The factory image is untouched and still the only bootable one.
        self.assertEqual(self.store.active_slot().revision, "1.0.0")

    def test_partial_downloads_do_not_survive_reset_cleanup(self):
        self.store.begin_download(2)
        self.store.write_chunk(2, b"partial")
        self.store.discard_partials()
        self.assertEqual(self.store.slot(2).state, SlotState.EMPTY)
        self.assertIsNotNone(self.store.active_slot())


if __name__ == "__main__":
    unittest.main()
