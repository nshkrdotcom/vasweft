#!/usr/bin/env python3
"""Supervise the independent Blood EPMD/handshake fixture (no wire logic here).

All bytes, TCP sockets, authentication checks and teardown observations are in
shunt_fixture. The separately encoded Python wire suite and live OTP remain
mandatory acceptance gates.
"""
import os
import unittest

import native_fixture
from wire import BIN


class ShuntFixture(unittest.TestCase):
    # Reuse process-only helpers, not the NativeFixture test cases.
    start = native_fixture.NativeFixture.start
    ready = native_fixture.NativeFixture.ready
    finish_fixture = native_fixture.NativeFixture.finish_fixture

    def exercise(self, role, scenario, authenticated=False, registered=False, success=False):
        fixture = self.start([str(BIN / "shunt-fixture"), role, scenario])
        port = int(self.ready(fixture, b"ready:").split(b":")[1])
        self.assertTrue(0 < port <= 65535)
        env = {**os.environ, "SHUNT_COOKIE": "fixture-only-cookie",
               "ERL_EPMD_PORT": str(port), "SHUNT_HANDSHAKE_MS": "15000",
               "SHUNT_RECEIVE_MS": "15000", "SHUNT_PROBE_MS": "15000",
               "SHUNT_PROBE_MODE": "describe", "SHUNT_PROBE_COUNT": "1"}
        args = ([str(BIN / "echo"), "echo", "127.0.0.1"] if role == "echo" else
                [str(BIN / "probe"), "probe", "target", "vasweft_info"])
        subject = self.start(args, env)
        self.finish_fixture(fixture, role, scenario)
        out, err = subject.communicate(timeout=6)
        self.assertEqual(subject.returncode, 0 if success else 1, (out, err))
        self.assertEqual(out.count(b"listening:"), int(registered), out)
        self.assertEqual(out.count(b"peer authenticated"), int(authenticated), out)
        self.assertEqual(out.splitlines().count(b"describe: vasweft native 1"), int(success), out)

    def test_echo_rejected_registration(self):
        self.exercise("echo", "rejected")

    def test_echo_bad_registration_tag(self):
        self.exercise("echo", "bad-tag")

    def test_echo_truncated_creation(self):
        self.exercise("echo", "truncated")

    def test_echo_modern_creation_and_registration_eof(self):
        self.exercise("echo", "modern-loss", authenticated=True, registered=True)

    def test_echo_legacy_creation_and_unexpected_registration_data(self):
        self.exercise("echo", "legacy-data", authenticated=True, registered=True)

    def test_echo_bad_cookie_then_reauthenticate(self):
        self.exercise("echo", "bad-cookie", authenticated=True, registered=True)

    def test_probe_lookup_missing(self):
        self.exercise("probe", "missing")

    def test_probe_lookup_bad_status(self):
        self.exercise("probe", "bad-status")

    def test_probe_lookup_zero_port(self):
        self.exercise("probe", "zero-port")

    def test_probe_lookup_wrong_protocol(self):
        self.exercise("probe", "protocol")

    def test_probe_lookup_incompatible_version(self):
        self.exercise("probe", "version")

    def test_probe_lookup_wrong_kind(self):
        self.exercise("probe", "kind")

    def test_probe_lookup_high_version_too_low(self):
        self.exercise("probe", "high-version")

    def test_probe_lookup_wrong_name_length(self):
        self.exercise("probe", "name-length")

    def test_probe_lookup_truncated_name(self):
        self.exercise("probe", "truncated-name")

    def test_probe_lookup_wrong_name(self):
        self.exercise("probe", "wrong-name")

    def test_probe_lookup_truncated_extra(self):
        self.exercise("probe", "truncated-extra")

    def test_probe_registration_loss_during_lookup(self):
        self.exercise("probe", "registration-loss")

    def test_probe_wrong_challenge_identity(self):
        self.exercise("probe", "wrong-node")

    def test_probe_bad_ack_digest(self):
        self.exercise("probe", "bad-ack")

    def test_probe_lookup_authenticate_tick_and_describe(self):
        self.exercise("probe", "success", authenticated=True, success=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
