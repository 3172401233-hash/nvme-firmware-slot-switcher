# nvme-firmware-slot-switcher

Validate NVMe firmware slot activation and safe rollback behavior.

Simulates a dual-controller NVMe device behind a multipath host and
validates firmware update / rollback under reset faults, with these
guarantees:

- **Consistent cross-controller view** — activation is atomic under the
  device lock: every online controller is synced in the same critical
  section, and offline controllers reload the ACTIVE slot from the shared
  store at boot. Both host paths always report the same revision.
- **At least one verified version always survives** — the slot store
  refuses to overwrite or retire the ACTIVE slot or the only bootable
  slot; activation demotes the previous image to STALE (rollback image)
  instead of destroying it.
- **Zero wrong revision / wrong activation / downtime** — corrupt images
  are rejected at checksum verification and discarded; only verified
  images can be activated; controller resets are staggered so a peer path
  always serves the host.
- **Bounded maintenance window** — update and rollback durations are
  budgeted against a simulated clock; rollback time is reserved before
  activation is committed, and a blown window aborts safely before any
  irreversible step.
- **Failure recovery** — reset faults discard only volatile partial
  downloads; after any failure both paths converge on the same usable
  verified revision. Post-boot cleanup never touches the only usable
  slot.

## Layout

- `nvme_fw/slots.py` — slot store with safety invariants
- `nvme_fw/controller.py` / `nvme_fw/device.py` — controllers and device
- `nvme_fw/host.py` — multipath host view, consistency and downtime
- `nvme_fw/manager.py` — update / rollback / cleanup orchestration
- `nvme_fw/faults.py` — reset and reboot fault-injection hooks
- `tests/` — unittest suite (slot safety, activation, rollback,
  multipath consistency, reset faults, maintenance window)

## Run

Requires Python 3.8.2+ (no third-party dependencies):

```sh
python3 -m unittest discover -s tests -v
```
