#!/usr/bin/env python3
"""Launch the Blood byte fixture against the real peer, in both directions.

Python only supervises child processes here. Both listeners bind port zero. All
wire bytes, reads, validation and half-closes are in native-fixture/main.blood.
The independent Python socket oracle in wire.py remains a separate gate.
"""
import os
import select
import subprocess
import unittest

from wire import BIN, stop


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
    def env(count, budget):
        return {**os.environ, "VASWEFT_PEER_COUNT": str(count),
                "VASWEFT_PEER_MS": str(budget)}

    def listener_case(self, scenario, count, success, budget=15000):
        peer = self.start([str(BIN / "peer"), "listen", "0"], self.env(count, budget))
        port = int(self.ready(peer, b"ready on loopback:").split(b":")[1])
        self.assertTrue(0 < port <= 65535)
        fixture = self.start([str(BIN / "native-fixture"), "dial", scenario, str(port)])
        self.finish_fixture(fixture, "dial", scenario)
        out, err = peer.communicate(timeout=5)
        self.assertEqual(peer.returncode, 0 if success else 1, (out, err))
        self.assertEqual(out, b"")

    def client_case(self, scenario, success, count=3, budget=15000):
        fixture = self.start([str(BIN / "native-fixture"), "listen", scenario, "0"])
        port = int(self.ready(fixture, b"ready:").split(b":")[1])
        peer = self.start([str(BIN / "peer"), "ping", str(port), "native"], self.env(count, budget))
        self.finish_fixture(fixture, "listen", scenario)
        out, err = peer.communicate(timeout=5)
        self.assertEqual(peer.returncode, 0 if success else 1, (out, err))
        self.assertEqual(out.splitlines(), [b"pong: native"] * (count if success else 1))

    def test_listener_split_and_coalesced_batch(self):
        self.listener_case("batch", 3, True)

    def test_listener_maximum_batch(self):
        self.listener_case("batch32", 32, True)

    def test_listener_total_deadline(self):
        self.listener_case("deadline", 2, False, budget=3000)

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

    def test_client_maximum_ordered_batch(self):
        self.client_case("batch32", True, count=32)

    def test_client_total_deadline(self):
        self.client_case("deadline", False, count=2, budget=3000)

    def test_client_short_length_header(self):
        self.client_case("short-length", False)

    def test_client_empty_length_header(self):
        self.client_case("empty-length", False)

    def test_client_oversize_length_header(self):
        self.client_case("oversize-length", False)

    def test_client_eof_mid_header(self):
        self.client_case("eof-header", False)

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
