#!/usr/bin/env python3
"""Launch the Blood byte fixture against the real peer, in both directions.

Python only supervises child processes and reserves a listener port here. All
wire bytes, reads, validation and half-closes are in native-fixture/main.blood.
The independent Python socket oracle in wire.py remains a separate gate.
"""
import os
import select
import subprocess
import unittest

from wire import BIN, free_port, stop


class NativeFixture(unittest.TestCase):
    def start(self, args, env=None):
        proc = subprocess.Popen(args, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        return proc

    def ready(self, proc, prefix):
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0],
                        "child did not announce readiness")
        line = proc.stdout.readline()
        self.assertTrue(line.startswith(prefix), line)
        return line.strip()

    def finish_fixture(self, proc, mode, scenario):
        out, err = proc.communicate(timeout=6)
        self.assertEqual(proc.returncode, 0, (out, err))
        self.assertEqual(out.splitlines(), [f"PASS: {mode} {scenario}".encode()])

    @staticmethod
    def env(count):
        return {**os.environ, "VASWEFT_PEER_COUNT": str(count),
                "VASWEFT_PEER_MS": "15000"}

    def listener_case(self, scenario, count, success):
        port = free_port()
        peer = self.start([str(BIN / "peer"), "listen", str(port)], self.env(count))
        self.ready(peer, b"ready on loopback:")
        fixture = self.start([str(BIN / "native-fixture"), "dial", scenario, str(port)])
        self.finish_fixture(fixture, "dial", scenario)
        out, err = peer.communicate(timeout=5)
        self.assertEqual(peer.returncode, 0 if success else 1, (out, err))
        self.assertEqual(out, b"")

    def client_case(self, scenario, success):
        fixture = self.start([str(BIN / "native-fixture"), "listen", scenario, "0"])
        port = int(self.ready(fixture, b"ready:").split(b":")[1])
        peer = self.start([str(BIN / "peer"), "ping", str(port), "native"], self.env(3))
        self.finish_fixture(fixture, "listen", scenario)
        out, err = peer.communicate(timeout=5)
        self.assertEqual(peer.returncode, 0 if success else 1, (out, err))
        self.assertEqual(out.splitlines(), [b"pong: native"] * (3 if success else 1))

    def test_listener_split_and_coalesced_batch(self):
        self.listener_case("batch", 3, True)

    def test_listener_maximum_frame(self):
        self.listener_case("maximum", 1, True)

    def test_listener_empty_header(self):
        self.listener_case("empty", 2, False)

    def test_listener_oversize_header(self):
        self.listener_case("oversize", 2, False)

    def test_listener_wrong_opcode(self):
        self.listener_case("opcode", 3, False)

    def test_listener_eof_mid_header(self):
        self.listener_case("eof-header", 2, False)

    def test_listener_eof_mid_body(self):
        self.listener_case("eof-body", 2, False)

    def test_client_batch(self):
        self.client_case("batch", True)

    def test_client_wrong_length_header(self):
        self.client_case("length", False)

    def test_client_same_length_wrong_payload(self):
        self.client_case("payload", False)

    def test_client_same_length_wrong_opcode(self):
        self.client_case("opcode", False)

    def test_client_eof_mid_body(self):
        self.client_case("eof-body", False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
