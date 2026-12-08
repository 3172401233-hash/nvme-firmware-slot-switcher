"""Firmware image description handed to the update manager."""

import hashlib


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


class FirmwareImage:
    """A candidate firmware payload plus its expected checksum.

    ``expected_checksum`` defaults to the checksum of ``payload``; passing a
    mismatched value models a corrupted/tampered image that must be rejected
    at verification time.
    """

    def __init__(self, revision, payload, expected_checksum=None, chunks=4):
        if chunks < 1:
            raise ValueError("an image has at least one chunk")
        self.revision = revision
        self.payload = bytes(payload)
        self.expected_checksum = expected_checksum or sha256_hex(self.payload)
        self.chunks = chunks

    def iter_chunks(self):
        size = max(1, (len(self.payload) + self.chunks - 1) // self.chunks)
        for offset in range(0, max(1, len(self.payload)), size):
            yield self.payload[offset:offset + size]
