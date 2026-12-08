"""Dual-controller NVMe device: one shared slot store, N controllers."""

import threading

from .clock import SimulatedClock
from .controller import Controller
from .slots import SlotStore


class NVMeDevice:
    def __init__(self, num_controllers=2, num_slots=3, clock=None):
        if num_controllers < 2:
            raise ValueError("multipath requires at least two controllers")
        self.clock = clock or SimulatedClock()
        self.store = SlotStore(num_slots)
        # Serializes coordinated activation against host reads so a path
        # never observes a half-synced controller set.
        self.lock = threading.RLock()
        self.controllers = [
            Controller("ctrl-%d" % i, self.store, self.clock)
            for i in range(num_controllers)
        ]
        self.reset_count = 0

    @classmethod
    def factory(cls, revision="1.0.0", **kwargs):
        device = cls(**kwargs)
        device.store.load_factory_image(revision)
        for controller in device.controllers:
            controller.boot()
        return device

    def reset_controller(self, index):
        """Reset a single controller; its peer keeps serving the host."""
        self.controllers[index].reset()
        self.reset_count += 1

    def reset_staggered(self):
        """Device reset with redundancy preserved.

        Controllers reset one at a time so at least one path stays online.
        Volatile download buffers do not survive the reset.
        """
        self.store.discard_partials()
        for controller in self.controllers:
            controller.reset()
        self.reset_count += 1

    def bootable(self):
        return self.store.active_slot() is not None

    def online_controllers(self):
        return [c for c in self.controllers if c.online]
