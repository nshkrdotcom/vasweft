#!/usr/bin/env python3
"""Independent socket-level oracle. No OTP needed; this is NOT an OTP compatibility test.

Starts the compiled Blood executables and drives the protocol with Python's socket,
struct and hashlib libraries. The synthetic EPMD is deliberately tiny; it is not a daemon.
"""
import hashlib
import os
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("VASWEFT_BIN_DIR", ROOT / "build"))
FLAGS = 0x407070F94
CREATION = 2026
REMOTE_CREATION = 314159
ETF_TERM_BUDGET = 65536
REMOTE = b"probe@127.0.0.1"
LOCAL = b"shunt_echo@127.0.0.1"


def u16(n): return struct.pack(">H", n)
def u32(n): return struct.pack(">I", n)
def u64(n): return struct.pack(">Q", n)


def exact(sock, n):
    out = bytearray()
    while len(out) < n:
        chunk = sock.recv(n - len(out))
        if not chunk:
            raise EOFError(f"connection closed after {len(out)} of {n} bytes")
        out.extend(chunk)
    return bytes(out)


def frame(data, width):
    return len(data).to_bytes(width, "big") + data


def recv_frame(sock, width):
    n = int.from_bytes(exact(sock, width), "big")
    if n > 1048576:
        raise ValueError("unexpected large frame")
    return exact(sock, n)


def atom(s):
    if isinstance(s, str): s = s.encode()
    return b"w" + bytes([len(s)]) + s


def small(n): return b"a" + bytes([n])
def binary(data): return b"m" + u32(len(data)) + data
def tup(*items): return b"h" + bytes([len(items)]) + b"".join(items)
def wide_nil_tuple(count):
    return b"i" + u32(count) + b"j" * count


def pid(n=42, node=REMOTE, creation=REMOTE_CREATION, serial=0):
    return b"X" + atom(node) + u32(n) + u32(serial) + u32(creation)


def reg(name, payload, sender=None):
    sender = pid() if sender is None else sender
    return b"p\x83" + tup(small(6), sender, atom(""), atom(name)) + b"\x83" + payload


def response(payload, sender=None):
    sender = pid() if sender is None else sender
    return b"p\x83" + tup(small(2), atom(""), sender) + b"\x83" + payload


def cookie_digest(cookie, challenge):
    return hashlib.md5(cookie.encode() + str(challenge).encode()).digest()


def connect(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=3)
    sock.settimeout(3)
    return sock


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
    if proc.stdout: proc.stdout.close()
    if proc.stderr: proc.stderr.close()


def assert_socket_closed(case, sock):
    """EOF or a reset is valid on teardown; a timeout or data is not."""
    try:
        case.assertEqual(sock.recv(1), b"")
    except ConnectionResetError:
        pass


class Registration(unittest.TestCase):
    """Drive ALIVE2 independently, including before readiness is published."""
    def setUp(self):
        self.epmd = socket.socket()
        self.addCleanup(self.epmd.close)
        self.epmd.bind(("127.0.0.1", 0))
        self.epmd.listen()
        self.epmd.settimeout(5)
        env = {**os.environ, "SHUNT_COOKIE": secrets.token_hex(16),
               "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
               "SHUNT_HANDSHAKE_MS": "6000", "SHUNT_RECEIVE_MS": "120000"}
        self.proc = subprocess.Popen([str(BIN / "echo"), "shunt_echo", "127.0.0.1"],
                                     env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, self.proc)
        self.registration, _ = self.epmd.accept()
        self.addCleanup(self.registration.close)
        self.registration.settimeout(3)
        request = recv_frame(self.registration, 2)
        self.assertEqual(request[0], 120)
        self.port = int.from_bytes(request[1:3], "big")
        self.assertEqual(request[3:], b"H\x00\x00\x06\x00\x06" + u16(10) + b"shunt_echo" + u16(0))

    def assert_startup_failed(self, timeout=8):
        out, err = self.proc.communicate(timeout=timeout)
        self.assertGreater(self.proc.returncode, 0, err)
        self.assertNotIn(b"listening:", out)
        assert_socket_closed(self, self.registration)
        with self.assertRaises(ConnectionRefusedError):
            with connect(self.port):
                pass

    def test_registration_no_response_has_deadline(self):
        self.assert_startup_failed()

    def test_registration_partial_response_does_not_reset_deadline(self):
        self.registration.sendall(b"v\x00")
        # 6s total response budget. At 4s, send one more byte; the
        # process must exit by 8s, not at 10s with a restarted budget.
        # Two seconds of margin on each side allow for process teardown.
        time.sleep(4)
        self.assertIsNone(self.proc.poll())
        self.registration.sendall(b"\x00")  # still missing 3 creation bytes
        self.assert_startup_failed(timeout=4)

    def test_registration_rejected_before_readiness(self):
        self.registration.sendall(b"v\x01")
        self.assert_startup_failed()

    def test_registration_truncated_creation_eof(self):
        self.registration.sendall(b"v\x00\x00")
        self.registration.shutdown(socket.SHUT_WR)
        self.assert_startup_failed()

    def test_legacy_registration_stays_live_beyond_startup_budget(self):
        import select
        self.registration.sendall(b"y\x00" + u16(CREATION))
        self.assertTrue(select.select([self.proc.stdout], [], [], 3)[0])
        self.assertIn(b"listening:", self.proc.stdout.readline())
        # A successful registration is held indefinitely, not subject to
        # the startup budget. No application traffic or EPMD heartbeat.
        time.sleep(6.4)
        self.assertIsNone(self.proc.poll())
        self.registration.shutdown(socket.SHUT_WR)
        self.assertGreater(self.proc.wait(timeout=3), 0)
        assert_socket_closed(self, self.registration)
        with self.assertRaises(ConnectionRefusedError):
            with connect(self.port):
                pass


class EchoFixture(unittest.TestCase):
    HANDSHAKE_MS = "1500"
    RECEIVE_MS = "2000"

    def setUp(self):
        self.cookie = secrets.token_hex(16)
        self.epmd = socket.socket()
        self.addCleanup(self.epmd.close)
        self.epmd.bind(("127.0.0.1", 0))
        self.epmd.listen()
        self.epmd.settimeout(5)
        env = {**os.environ, "SHUNT_COOKIE": self.cookie,
               "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
               "SHUNT_HANDSHAKE_MS": self.HANDSHAKE_MS,
               "SHUNT_RECEIVE_MS": self.RECEIVE_MS}
        self.proc = subprocess.Popen([str(BIN / "echo"), "shunt_echo", "127.0.0.1"],
                                     env=env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE)
        self.addCleanup(stop, self.proc)
        self.registration, _ = self.epmd.accept()
        self.addCleanup(self.registration.close)
        self.registration.settimeout(3)
        packet = recv_frame(self.registration, 2)
        self.assertEqual(packet[0], 120)
        self.port = int.from_bytes(packet[1:3], "big")
        self.assertEqual(packet[3:], b"H\x00\x00\x06\x00\x06" + u16(10) + b"shunt_echo" + u16(0))
        # Exercise fragmented EPMD response (32-bit creation).
        for chunk in [b"v", b"\x00", u32(CREATION)]:
            self.registration.sendall(chunk)

    def send_name(self, sock, remote=REMOTE, flags=FLAGS, extra=b""):
        name = b"N" + u64(flags) + u32(REMOTE_CREATION) + u16(len(remote)) + remote + extra
        # Bytewise fragmentation on real TCP.
        for byte in frame(name, 2):
            sock.sendall(bytes([byte]))

    def new_socket(self):
        sock = connect(self.port)
        self.addCleanup(sock.close)
        return sock

    def finish_handshake(self, sock, wrong_cookie=False):
        self.assertEqual(recv_frame(sock, 2), b"sok")
        challenge = recv_frame(sock, 2)
        self.assertEqual(challenge[0:1], b"N")
        self.assertEqual(int.from_bytes(challenge[1:9], "big"), FLAGS)
        ch = int.from_bytes(challenge[9:13], "big")
        self.assertEqual(challenge[13:17], u32(CREATION))
        self.assertEqual(challenge[17:], u16(len(LOCAL)) + LOCAL)
        ours = 0xDEADBEEF
        cookie = "bad" if wrong_cookie else self.cookie
        sock.sendall(frame(b"r" + u32(ours) + cookie_digest(cookie, ch), 2))
        if wrong_cookie:
            self.assertEqual(sock.recv(1), b"")
        else:
            self.assertEqual(recv_frame(sock, 2), b"a" + cookie_digest(self.cookie, ours))
        return sock

    def handshake(self, wrong_cookie=False, flags=FLAGS, remote=REMOTE):
        sock = self.new_socket()
        self.send_name(sock, remote, flags)
        if not flags:
            self.assertEqual(sock.recv(1), b"")
            return sock
        return self.finish_handshake(sock, wrong_cookie)

    def ping(self, sock, remote=REMOTE):
        sender = pid(node=remote)
        payload = tup(atom("shunt"), atom("ping"), sender)
        sock.sendall(frame(reg("echo", payload, sender=sender), 4))
        self.assertEqual(recv_frame(sock, 4), response(tup(atom("shunt"), atom("pong")), sender))


class Wire(EchoFixture):
    def test_concurrent_distinct_peers_and_isolated_failure(self):
        other = b"second@127.0.0.1"
        with self.handshake() as a, self.handshake(remote=other) as b:
            self.ping(a)
            self.ping(b, other)
            a.sendall(u32(1048577))
            self.assertEqual(a.recv(1), b"")
            self.ping(b, other)
            with self.handshake() as replacement:
                self.ping(replacement)
                self.ping(b, other)

    def test_duplicate_name_cannot_displace_authenticated_peer(self):
        with self.handshake() as original, self.new_socket() as duplicate:
            self.send_name(duplicate)
            self.assertEqual(duplicate.recv(1), b"")
            self.ping(original)
            # Wait for server-side EOF processing, not merely local close.
            original.shutdown(socket.SHUT_WR)
            self.assertEqual(original.recv(1), b"")
        with self.handshake() as replacement:
            self.ping(replacement)

    def test_stalled_name_does_not_block_other_peer(self):
        with self.new_socket() as stalled:
            stalled.sendall(b"\x00")  # incomplete length header
            with self.handshake() as healthy:
                self.ping(healthy)
                self.assertEqual(stalled.recv(1), b"")
                self.ping(healthy)

    def test_stalled_challenge_releases_name(self):
        with self.new_socket() as stalled:
            self.send_name(stalled)
            self.assertEqual(recv_frame(stalled, 2), b"sok")
            self.assertEqual(recv_frame(stalled, 2)[0:1], b"N")
            with self.new_socket() as duplicate:
                self.send_name(duplicate)
                self.assertEqual(duplicate.recv(1), b"")
            self.assertEqual(stalled.recv(1), b"")
        with self.handshake() as replacement:
            self.ping(replacement)

    def test_partial_connected_frame_deadline_releases_name(self):
        with self.handshake() as stalled:
            stalled.sendall(u32(100) + b"p")
            # A second chunk within the budget must not restart the deadline.
            time.sleep(1.3)
            stalled.sendall(b"\x83")
            stalled.settimeout(1.4)
            self.assertEqual(stalled.recv(1), b"")
        with self.handshake() as replacement:
            self.ping(replacement)

    def test_four_slots_then_admit_waiting_peer(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            active = []
            for i in range(4):
                name = f"slot{i}@127.0.0.1".encode()
                active.append(stack.enter_context(self.handshake(remote=name)))
            fifth = b"waiting@127.0.0.1"
            waiting = stack.enter_context(self.new_socket())
            self.send_name(waiting, fifth)
            waiting.settimeout(0.15)
            with self.assertRaises(socket.timeout):
                waiting.recv(1)
            waiting.settimeout(3)
            active[0].close()
            self.finish_handshake(waiting)
            self.ping(waiting, fifth)
            for i in range(1, 4):
                self.ping(active[i], f"slot{i}@127.0.0.1".encode())

    def test_trailing_name_extensions_ignored(self):
        with self.new_socket() as sock:
            self.send_name(sock, extra=b"extension")
            self.finish_handshake(sock)
            self.ping(sock)

    def test_repeated_slot_reuse_while_peer_remains_connected(self):
        other = b"steady@127.0.0.1"
        with self.handshake(remote=other) as steady:
            for _ in range(40):
                with self.handshake() as transient:
                    self.ping(transient)
                    transient.sendall(u32(1048577))
                    self.assertEqual(transient.recv(1), b"")
                self.ping(steady, other)

    def test_wire_ping_echo_and_tick(self):
        with self.handshake() as sock:
            ping = reg("echo", tup(atom("shunt"), atom("ping"), pid()))
            self.assertEqual(self.proc.poll(), None)
            # Unknown registered destination should not affect the real request.
            rex = reg("rex", tup(pid(), atom("features_request")))
            sock.sendall(frame(rex, 4) + frame(ping, 4) + frame(b"", 4))
            self.assertEqual(recv_frame(sock, 4), response(tup(atom("shunt"), atom("pong"))))
            self.assertEqual(recv_frame(sock, 4), b"")
            # Nested map/list/float/ref/bit binary, preserving exact payload bytes.
            ref = b"Z" + u16(3) + atom(REMOTE) + u32(REMOTE_CREATION) + u32(1) + u32(2) + u32(3)
            nested = b"t" + u32(2) + atom("hello") + binary(b"world") + atom("seq") + b"l" + u32(4) + small(7) + b"F" + struct.pack(">d", 3.5) + ref + b"M" + u32(1) + b"\x03\xa0" + b"j"
            sock.sendall(frame(reg("echo", tup(atom("shunt"), atom("echo"), pid(), nested)), 4))
            self.assertEqual(recv_frame(sock, 4), response(tup(atom("shunt"), atom("echo_reply"), nested)))

    def test_two_application_protocols_share_one_session(self):
        with self.handshake() as sock:
            # Bare atom, no embedded reply PID, and a different registered name.
            describe = reg("vasweft_info", atom("describe"))
            ping = reg("echo", tup(atom("shunt"), atom("ping"), pid()))
            sock.sendall(frame(describe, 4) + frame(ping, 4))
            self.assertEqual(recv_frame(sock, 4), response(tup(atom("vasweft"), atom("native"), small(1))))
            self.assertEqual(recv_frame(sock, 4), response(tup(atom("shunt"), atom("pong"))))

    def test_new_handler_cannot_be_reached_with_stale_creation(self):
        stale = pid(creation=REMOTE_CREATION - 1)
        with self.handshake() as sock:
            sock.sendall(frame(reg("vasweft_info", atom("describe"), stale), 4))
            self.assertEqual(sock.recv(1), b"")

    def test_handler_rejects_trailing_terms_and_wrong_operation(self):
        for payload in (atom("describe") + small(1), atom("unknown"), b"m" + u32(100)):
            with self.handshake() as sock:
                sock.sendall(frame(reg("vasweft_info", payload), 4))
                self.assertEqual(sock.recv(1), b"")
        with self.handshake() as sock:
            sock.sendall(frame(reg("vasweft_info", atom("describe")), 4))
            self.assertEqual(recv_frame(sock, 4), response(tup(atom("vasweft"), atom("native"), small(1))))

    def test_reject_bad_cookie_then_reconnect(self):
        with self.handshake(wrong_cookie=True): pass
        with self.handshake() as sock:
            sock.sendall(frame(b"", 4))
            self.assertEqual(recv_frame(sock, 4), b"")

    def test_reject_missing_required_flags(self):
        with self.handshake(flags=0): pass
        with self.handshake(): pass

    def test_reject_oversize_without_body(self):
        with self.handshake() as sock:
            sock.sendall(u32(1048577))
            self.assertEqual(sock.recv(1), b"")
        with self.handshake(): pass

    def test_reject_truncated_term_and_wrong_reply_pid(self):
        with self.handshake() as sock:
            payload = tup(atom("shunt"), atom("echo"), pid(), b"m" + u32(10))
            sock.sendall(frame(reg("echo", payload), 4))
            self.assertEqual(sock.recv(1), b"")
        with self.handshake() as sock:
            payload = tup(atom("shunt"), atom("ping"), pid(n=43))
            sock.sendall(frame(reg("echo", payload), 4))
            self.assertEqual(sock.recv(1), b"")
        with self.handshake(): pass

    def test_reject_foreign_control_pid(self):
        foreign = pid(node=b"other@127.0.0.1")
        with self.handshake() as sock:
            payload = tup(atom("shunt"), atom("ping"), foreign)
            sock.sendall(frame(reg("echo", payload, sender=foreign), 4))
            self.assertEqual(sock.recv(1), b"")
        with self.handshake(): pass

    def test_blood_probe_to_blood_echo(self):
        self.blood_probe_to_echo(1)

    def test_blood_probe_batch_to_blood_echo(self):
        self.blood_probe_to_echo(32)

    def blood_probe_to_echo(self, count):
        env = {**os.environ, "SHUNT_COOKIE": self.cookie,
               "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
               "SHUNT_PROBE_MS": "5000", "SHUNT_PROBE_COUNT": str(count)}
        client = subprocess.Popen([str(BIN / "probe"), "native_probe", "shunt_echo", "echo", "two-blood-nodes"],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, client)
        with self.epmd.accept()[0] as registered:
            registered.settimeout(3)
            packet = recv_frame(registered, 2)
            self.assertEqual(packet[0], 120)
            self.assertTrue(packet.endswith(b"native_probe" + u16(0)))
            registered.sendall(b"v\x00" + u32(9876))
            with self.epmd.accept()[0] as lookup:
                lookup.settimeout(3)
                self.assertEqual(recv_frame(lookup, 2), b"zshunt_echo")
                lookup.sendall(b"w\x00" + u16(self.port) + b"H\x00\x00\x06\x00\x06" + u16(10) + b"shunt_echo" + u16(0))
            out, err = client.communicate(timeout=5)
            self.assertEqual(client.returncode, 0, err)
            self.assertEqual(out.splitlines().count(b"echo: two-blood-nodes"), count)
            self.assertEqual(out.count(b"peer authenticated:"), 1)
            self.assertEqual(registered.recv(1), b"")

    def test_epmd_socket_closed_on_termination(self):
        with self.handshake() as sock:
            self.proc.terminate()
            self.proc.wait(timeout=3)
            self.assertEqual(sock.recv(1), b"")
            self.assertEqual(self.registration.recv(1), b"")


class FixedHandshakeLength(EchoFixture):
    # The 3s peer read timeout must not be mistaken for the 15s server
    # handshake deadline. Keep the socket open and withhold the entire body.
    HANDSHAKE_MS = "15000"

    def test_impossible_name_length_rejected_before_body(self):
        with self.new_socket() as sock:
            sock.sendall(u16(17))  # 15-byte prefix + at most two name bytes
            assert_socket_closed(self, sock)
        with self.handshake() as replacement:
            self.ping(replacement)

    def test_maximum_name_frame_preserves_extensions(self):
        with self.new_socket() as sock:
            packet = b"N" + u64(FLAGS) + u32(REMOTE_CREATION) + u16(len(REMOTE)) + REMOTE
            packet += b"x" * (65535 - len(packet))
            sock.sendall(frame(packet, 2))
            self.finish_handshake(sock)
            self.ping(sock)

    def test_wrong_challenge_reply_length_releases_name_before_body(self):
        with self.new_socket() as sock:
            self.send_name(sock)
            self.assertEqual(recv_frame(sock, 2), b"sok")
            self.assertEqual(recv_frame(sock, 2)[0:1], b"N")
            sock.sendall(u16(22))
            assert_socket_closed(self, sock)
        with self.handshake() as replacement:
            self.ping(replacement)


class BudgetWire(EchoFixture):
    # A rejected term must close within the socket's 3s read timeout, not
    # simply be ignored until the normal receive deadline expires.
    RECEIVE_MS = "15000"

    # The echo request wrapper has four dispatches (tuple, two atoms, PID).
    # The reply wrapper has three. The budget is per complete ETF term, not
    # per aggregate, frame, socket, or byte of an opaque binary/string.
    def assert_echo_term(self, sock, term, remote=REMOTE):
        sender = pid(node=remote)
        body = reg("echo", tup(atom("shunt"), atom("echo"), sender, term), sender)
        self.assertLess(len(body), 1048576)
        sock.sendall(frame(body, 4))
        self.assertEqual(recv_frame(sock, 4), response(tup(atom("shunt"), atom("echo_reply"), term), sender))

    def reject_echo_term(self, sock, term):
        body = reg("echo", tup(atom("shunt"), atom("echo"), pid(), term))
        self.assertLess(len(body), 1048576)
        sock.sendall(frame(body, 4))
        assert_socket_closed(self, sock)

    def test_etf_total_budget_exact_siblings_and_reset(self):
        half = ETF_TERM_BUDGET // 2
        # 4 wrapper + 3 container nodes + (half-3)+(half-4) leaves.
        exact_term = tup(wide_nil_tuple(half - 3), wide_nil_tuple(half - 4))
        with self.handshake() as sock:
            self.assert_echo_term(sock, exact_term)
            self.assert_echo_term(sock, exact_term)
            self.ping(sock)

    def test_etf_total_budget_over_siblings_isolates_failure(self):
        half = ETF_TERM_BUDGET // 2
        # Individually legal arities; together exactly one dispatch over.
        over = tup(wide_nil_tuple(half - 3), wide_nil_tuple(half - 3))
        other = b"budget_steady@127.0.0.1"
        with self.handshake(remote=other) as steady:
            self.ping(steady, other)
            with self.handshake() as sock:
                self.reject_echo_term(sock, over)
            self.ping(steady, other)
            with self.handshake() as recovered:
                self.ping(recovered)

    def test_etf_total_budget_includes_list_tail(self):
        count = ETF_TERM_BUDGET - 6  # wrapper + list root + NIL tail
        with self.handshake() as sock:
            self.assert_echo_term(sock, b"l" + u32(count) + b"j" * count + b"j")
            count += 1
            self.reject_echo_term(sock, b"l" + u32(count) + b"j" * count + b"j")

    def test_etf_total_budget_includes_map_keys_values_and_children(self):
        pairs = ETF_TERM_BUDGET // 2 - 3
        # Distinct INTEGER_EXT keys; the first value is an empty tuple at
        # zero children. One child makes exactly the limit, two make limit+1.
        def make_map(children):
            return (b"t" + u32(pairs) + b"b" + u32(0) + tup(*([b"j"] * children))
                    + b"".join(b"b" + u32(i) + b"j" for i in range(1, pairs)))
        with self.handshake() as sock:
            self.assert_echo_term(sock, make_map(1))
            self.reject_echo_term(sock, make_map(2))

    def test_etf_total_budget_not_opaque_byte_count(self):
        with self.handshake() as sock:
            self.assert_echo_term(sock, binary(b"j" * (ETF_TERM_BUDGET * 2)))
            self.ping(sock)


class RegistrationLoss(EchoFixture):
    # Long session budgets ensure a 3s shutdown cannot be explained by a
    # stalled handshake/frame timing out independently of the watcher.
    HANDSHAKE_MS = "10000"
    RECEIVE_MS = "120000"

    def assert_registration_loss(self):
        self.assertGreater(self.proc.wait(timeout=3), 0)
        if self.registration.fileno() != -1:
            assert_socket_closed(self, self.registration)
        with self.assertRaises(ConnectionRefusedError):
            with connect(self.port):
                pass

    def test_registration_eof_with_idle_acceptors(self):
        # Establish readiness and then leave all workers idle.
        with self.handshake() as sock:
            self.ping(sock)
        self.registration.shutdown(socket.SHUT_WR)
        self.assert_registration_loss()

    def test_registration_eof_cancels_all_slots(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            a = stack.enter_context(self.handshake())
            b = stack.enter_context(self.handshake(remote=b"second@127.0.0.1"))
            c = stack.enter_context(self.new_socket())
            d = stack.enter_context(self.new_socket())
            self.ping(a)
            self.ping(b, b"second@127.0.0.1")
            # Verify both additional workers have accepted their sockets
            # and reached the challenge stage (not merely the OS backlog).
            for sock, remote in ((c, b"pending1@127.0.0.1"),
                                 (d, b"pending2@127.0.0.1")):
                self.send_name(sock, remote=remote)
                self.assertEqual(recv_frame(sock, 2), b"sok")
                self.assertEqual(recv_frame(sock, 2)[0:1], b"N")
            a.sendall(u32(100) + b"p")  # incomplete connected frame
            c.sendall(b"\x00")  # incomplete challenge-reply frame length
            self.registration.shutdown(socket.SHUT_WR)
            self.assert_registration_loss()
            for sock in (a, b, c, d):
                assert_socket_closed(self, sock)

    def test_registration_unexpected_data_cancels_session(self):
        with self.handshake() as sock:
            self.ping(sock)
            self.registration.sendall(b"!")
            self.assert_registration_loss()
            assert_socket_closed(self, sock)

    def test_registration_reset_cancels_session(self):
        with self.handshake() as sock:
            self.ping(sock)
            # Linux target: force a TCP RST instead of a normal FIN.
            self.registration.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                                         struct.pack("ii", 1, 0))
            self.registration.close()
            self.assert_registration_loss()
            assert_socket_closed(self, sock)


class Outbound(unittest.TestCase):
    """Independent EPMD and acceptor for the initiating Blood executable."""
    LOCAL = b"native_probe@127.0.0.1"
    PEER = b"otp_peer@127.0.0.1"
    TEXT = "outbound-λ"

    def listener(self):
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        sock.settimeout(4)
        return sock

    def setUp(self):
        self.cookie = secrets.token_hex(16)
        self.epmd = self.listener()
        self.dist = self.listener()

    def start_probe(self, budget=2500, count=1, mode="echo"):
        env = {**os.environ, "SHUNT_COOKIE": self.cookie,
               "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
               "SHUNT_PROBE_MS": str(budget), "SHUNT_PROBE_COUNT": str(count),
               "SHUNT_PROBE_MODE": mode}
        self.mode = mode
        args = [str(BIN / "probe"), "native_probe", "otp_peer"]
        args += ["vasweft_info"] if mode == "describe" else ["echo", self.TEXT]
        self.proc = subprocess.Popen(args,
                                     env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, self.proc)
        self.registration, _ = self.epmd.accept()
        self.addCleanup(self.registration.close)
        self.registration.settimeout(4)
        packet = recv_frame(self.registration, 2)
        self.assertEqual(packet[0], 120)
        self.local_port = int.from_bytes(packet[1:3], "big")
        self.assertGreater(self.local_port, 0)
        self.assertEqual(packet[3:], b"H\x00\x00\x06\x00\x06" + u16(12) + b"native_probe" + u16(0))
        self.registration.sendall(b"v\x00" + u32(CREATION))
        query, _ = self.epmd.accept()
        self.addCleanup(query.close)
        query.settimeout(4)
        self.assertEqual(recv_frame(query, 2), b"zotp_peer")
        return query

    def port_response(self, query, *, name=b"otp_peer", high=6, low=6, keep_open=False):
        packet = (b"w\x00" + u16(self.dist.getsockname()[1]) + b"M\x00"
                  + u16(high) + u16(low) + u16(len(name)) + name + u16(3) + b"ext")
        # Rejecting clients may close as soon as a bad header/name is read.
        # Fragment only the valid response, whose full body must be consumed.
        if name == b"otp_peer" and high == 6 and low == 6:
            for byte in packet:
                query.sendall(bytes([byte]))
        else:
            query.sendall(packet)
        if not keep_open:
            query.close()

    def accept_name(self, query):
        self.port_response(query)
        sock, _ = self.dist.accept()
        self.addCleanup(sock.close)
        sock.settimeout(4)
        self.assertEqual(recv_frame(sock, 2), b"N" + u64(FLAGS) + u32(CREATION) + u16(len(self.LOCAL)) + self.LOCAL)
        return sock

    def challenge(self, sock, *, name=None, flags=FLAGS):
        name = self.PEER if name is None else name
        self.challenge_value = 0xC0FFEE
        packet = b"N" + u64(flags) + u32(self.challenge_value) + u32(REMOTE_CREATION) + u16(len(name)) + name + b"future-extension"
        sock.sendall(frame(b"sok", 2) + frame(packet, 2))

    def handshake(self, sock, *, bad_ack=False):
        self.challenge(sock)
        reply = recv_frame(sock, 2)
        self.assertEqual(len(reply), 21)
        self.assertEqual(reply[0:1], b"r")
        self.assertEqual(reply[5:], cookie_digest(self.cookie, self.challenge_value))
        their_challenge = int.from_bytes(reply[1:5], "big")
        ack = b"a" + cookie_digest("wrong" if bad_ack else self.cookie, their_challenge)
        sock.sendall(frame(ack, 2))

    def request(self, sock, request_id=1):
        sender = pid(request_id, self.LOCAL, CREATION)
        if self.mode == "describe":
            expected = reg("vasweft_info", atom("describe"), sender)
        else:
            expected = reg("echo", tup(atom("shunt"), atom("echo"), sender, binary(self.TEXT.encode())), sender)
        self.assertEqual(recv_frame(sock, 4), expected)
        return sender

    def finish(self, success, completed=None, timeout=6, registration_open=True):
        out, err = self.proc.communicate(timeout=timeout)
        if success:
            self.assertEqual(self.proc.returncode, 0, err)
        else:
            self.assertNotEqual(self.proc.returncode, 0, (out, err))
        if completed is None:
            completed = 1 if success else 0
        line = b"describe: vasweft native 1" if self.mode == "describe" else f"echo: {self.TEXT}".encode()
        self.assertEqual(out.splitlines().count(line), completed, out)
        if completed:
            self.assertEqual(out.count(b"peer authenticated:"), 1, out)
        if registration_open:
            assert_socket_closed(self, self.registration)

    def echo_reply(self, sender, text=None):
        payload = self.TEXT.encode() if text is None else text
        return frame(response(tup(atom("shunt"), atom("echo_reply"), binary(payload)), sender), 4)

    def tick_barrier(self, sock, *irrelevant):
        # TCP ordering: a premature next request (or close) instead of the
        # tick response proves the current exchange accepted unrelated data.
        sock.sendall(b"".join(irrelevant) + frame(b"", 4))
        self.assertEqual(recv_frame(sock, 4), b"")

    def description(self, sender, payload=None):
        if payload is None:
            payload = tup(atom("vasweft"), atom("native"), small(1))
        return frame(response(payload, sender), 4)

    def assert_listener_closed(self):
        with self.assertRaises(ConnectionRefusedError):
            with connect(self.local_port):
                pass

    def test_registration_loss_during_lookup(self):
        query = self.start_probe(budget=20000)
        # Hold lookup open with an incomplete valid PORT2 prefix. Ordinary
        # timeout is 20s; registration loss must wake the blocked query now.
        query.sendall(b"w\x00")
        self.registration.shutdown(socket.SHUT_WR)
        self.finish(False, timeout=4)
        assert_socket_closed(self, query)
        self.assert_listener_closed()
        import select
        self.assertFalse(select.select([self.dist], [], [], 0)[0])

    def test_registration_loss_during_handshake(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        self.registration.shutdown(socket.SHUT_WR)
        self.finish(False, timeout=4)
        assert_socket_closed(self, sock)
        self.assert_listener_closed()

    def test_registration_reset_during_first_reply(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        self.handshake(sock)
        self.request(sock)
        self.registration.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.registration.close()
        self.finish(False, timeout=4, registration_open=False)
        assert_socket_closed(self, sock)
        self.assert_listener_closed()

    def test_registration_loss_stops_echo_batch(self):
        sock = self.accept_name(self.start_probe(budget=20000, count=3))
        self.handshake(sock)
        first = self.request(sock, 1)
        sock.sendall(self.echo_reply(first))
        self.request(sock, 2)
        # The exchange is still pending after a stale reply and a tick.
        self.tick_barrier(sock, self.echo_reply(first))
        self.registration.shutdown(socket.SHUT_WR)
        self.finish(False, completed=1, timeout=4)
        assert_socket_closed(self, sock)
        self.assert_listener_closed()

    def test_registration_unexpected_data_stops_description_batch(self):
        sock = self.accept_name(self.start_probe(budget=20000, count=3, mode="describe"))
        self.handshake(sock)
        sock.sendall(self.description(self.request(sock, 1)))
        self.request(sock, 2)
        self.registration.sendall(b"!")
        self.finish(False, completed=1, timeout=4)
        assert_socket_closed(self, sock)
        self.assert_listener_closed()

    def test_lookup_released_before_authentication_and_normal_watcher_cancel(self):
        query = self.start_probe(budget=20000)
        # A nonconforming test daemon deliberately leaves PORT2 open. A
        # completed query is owned independently of the lifetime socket.
        self.port_response(query, keep_open=True)
        assert_socket_closed(self, query)
        sock, _ = self.dist.accept()
        self.addCleanup(sock.close)
        sock.settimeout(4)
        self.assertEqual(recv_frame(sock, 2), b"N" + u64(FLAGS) + u32(CREATION) + u16(len(self.LOCAL)) + self.LOCAL)
        self.handshake(sock)
        sock.sendall(self.echo_reply(self.request(sock)))
        # Registration remains live until the client itself exits. Waiting
        # for the watcher or 20s deadline would fail the normal path.
        self.finish(True, timeout=4)
        assert_socket_closed(self, sock)
        self.assert_listener_closed()

    def test_description_batch_correlates_and_accepts_alternate_encoding(self):
        sock = self.accept_name(self.start_probe(count=3, mode="describe"))
        self.handshake(sock)
        first = self.request(sock, 1)
        self.tick_barrier(sock, self.description(pid(2, self.LOCAL, CREATION)))
        sock.sendall(self.description(first))
        second = self.request(sock, 2)
        self.tick_barrier(sock, self.description(first), self.description(first),
                          self.description(pid(2, self.LOCAL, CREATION - 1)),
                          self.description(pid(2, self.LOCAL, CREATION, serial=1)))
        # Large tuple, long UTF-8 atom and INTEGER_EXT, not bytewise equality.
        alternate = b"i" + u32(3) + b"v" + u16(7) + b"vasweft" + atom("native") + b"b" + u32(1)
        sock.sendall(self.description(second, alternate))
        third = self.request(sock, 3)
        self.tick_barrier(sock, self.description(second))
        sock.sendall(self.description(third))
        self.finish(True, completed=3)
        self.assertEqual(sock.recv(1), b"")

    def test_description_wrong_version_stops_batch(self):
        sock = self.accept_name(self.start_probe(count=3, mode="describe"))
        self.handshake(sock)
        sock.sendall(self.description(self.request(sock, 1)))
        second = self.request(sock, 2)
        sock.sendall(self.description(second, tup(atom("vasweft"), atom("native"), small(2))))
        self.finish(False, completed=1)
        self.assertEqual(sock.recv(1), b"")

    def test_description_matching_trailing_term_rejected(self):
        sock = self.accept_name(self.start_probe(mode="describe"))
        self.handshake(sock)
        sender = self.request(sock)
        sock.sendall(self.description(sender, tup(atom("vasweft"), atom("native"), small(1)) + b"j"))
        self.finish(False)
        self.assertEqual(sock.recv(1), b"")

    def test_description_matching_unsupported_term_rejected(self):
        sock = self.accept_name(self.start_probe(mode="describe"))
        self.handshake(sock)
        sender = self.request(sock)
        sock.sendall(self.description(sender, b"P"))
        self.finish(False)
        self.assertEqual(sock.recv(1), b"")

    def test_description_matching_echo_protocol_rejected(self):
        sock = self.accept_name(self.start_probe(mode="describe"))
        self.handshake(sock)
        sender = self.request(sock)
        sock.sendall(self.echo_reply(sender))
        self.finish(False)
        self.assertEqual(sock.recv(1), b"")

    def test_probe_mode_and_description_args_rejected_before_network(self):
        import select
        for mode, extra in (("invalid", []), ("describe", ["ignored"])):
            with self.subTest(mode=mode):
                env = {**os.environ, "SHUNT_COOKIE": self.cookie,
                       "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
                       "SHUNT_PROBE_MODE": mode}
                proc = subprocess.run([str(BIN / "probe"), "native_probe", "otp_peer",
                                       "vasweft_info", *extra], env=env, capture_output=True, timeout=3)
                self.assertNotEqual(proc.returncode, 0)
                self.assertNotIn(b"peer authenticated:", proc.stdout)
                self.assertFalse(select.select([self.epmd], [], [], 0)[0])

    def test_batch_distinct_pids_ignore_duplicate_and_wrong_replies(self):
        sock = self.accept_name(self.start_probe(count=3))
        self.handshake(sock)
        first = self.request(sock, 1)
        self.tick_barrier(sock, self.echo_reply(pid(2, self.LOCAL, CREATION)))
        sock.sendall(self.echo_reply(first))
        second = self.request(sock, 2)
        self.tick_barrier(sock, self.echo_reply(first), self.echo_reply(first),
                          self.echo_reply(pid(2, self.LOCAL, CREATION - 1)),
                          self.echo_reply(pid(2, self.LOCAL, CREATION, serial=1)),
                          self.echo_reply(pid(2, b"other@127.0.0.1", CREATION)))
        sock.sendall(self.echo_reply(second))
        third = self.request(sock, 3)
        self.tick_barrier(sock, self.echo_reply(second))
        sock.sendall(self.echo_reply(third))
        self.finish(True, completed=3)
        self.assertEqual(sock.recv(1), b"")

    def test_batch_matching_bad_reply_stops_before_third_request(self):
        sock = self.accept_name(self.start_probe(count=3))
        self.handshake(sock)
        sock.sendall(self.echo_reply(self.request(sock, 1)))
        second = self.request(sock, 2)
        sock.sendall(self.echo_reply(second, b"wrong"))
        self.finish(False, completed=1)
        self.assertEqual(sock.recv(1), b"")

    def test_batch_all_32_ids_on_one_socket(self):
        sock = self.accept_name(self.start_probe(budget=5000, count=32))
        self.handshake(sock)
        for request_id in range(1, 33):
            sender = self.request(sock, request_id)
            sock.sendall(self.echo_reply(sender))
        self.finish(True, completed=32)
        self.assertEqual(sock.recv(1), b"")

    def test_batch_matching_trailing_term_rejected(self):
        sock = self.accept_name(self.start_probe(count=2))
        self.handshake(sock)
        sock.sendall(self.echo_reply(self.request(sock, 1)))
        sender = self.request(sock, 2)
        payload = tup(atom("shunt"), atom("echo_reply"), binary(self.TEXT.encode()))
        sock.sendall(frame(response(payload + b"j", sender), 4))
        self.finish(False, completed=1)
        self.assertEqual(sock.recv(1), b"")

    def test_batch_eof_stops_and_unregisters(self):
        sock = self.accept_name(self.start_probe(count=3))
        self.handshake(sock)
        sock.sendall(self.echo_reply(self.request(sock, 1)))
        self.request(sock, 2)
        sock.close()
        self.finish(False, completed=1)

    def test_batch_total_deadline_not_reset_after_first_reply(self):
        sock = self.accept_name(self.start_probe(budget=6000, count=2))
        self.handshake(sock)
        first = self.request(sock, 1)
        # Spend more than half the overall budget on the first exchange.
        # A fresh 6 s budget on request 2 would fail the 4.8 s wait below.
        time.sleep(3.6)
        sock.sendall(self.echo_reply(first))
        self.request(sock, 2)
        self.tick_barrier(sock, self.echo_reply(first))
        self.finish(False, completed=1, timeout=4.8)
        self.assertEqual(sock.recv(1), b"")

    def test_batch_count_bounds_before_network(self):
        for count in ("0", "33", "not-a-number"):
            with self.subTest(count=count):
                env = {**os.environ, "SHUNT_COOKIE": self.cookie,
                       "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
                       "SHUNT_PROBE_COUNT": count, "SHUNT_PROBE_MS": "2500",
                       "SHUNT_PROBE_MODE": "echo"}
                proc = subprocess.run([str(BIN / "probe"), "native_probe",
                                       "otp_peer", "echo", self.TEXT],
                                      env=env, capture_output=True, timeout=3)
                self.assertNotEqual(proc.returncode, 0)
                self.assertNotIn(b"peer authenticated:", proc.stdout)
                # Invalid input must not even connect to EPMD.
                import select
                self.assertFalse(select.select([self.epmd], [], [], 0)[0])

    def test_initiator_authenticates_and_exchanges(self):
        sock = self.accept_name(self.start_probe())
        self.handshake(sock)
        sender = self.request(sock)
        # A tick and unrelated control traffic do not consume the expected reply.
        sock.sendall(frame(b"", 4) + frame(reg("rex", tup(atom("noise"))), 4))
        self.assertEqual(recv_frame(sock, 4), b"")
        wrong_pid = pid(2, self.LOCAL, CREATION)
        sock.sendall(frame(response(tup(atom("shunt"), atom("echo_reply"), binary(self.TEXT.encode())), wrong_pid), 4))
        # Same PID with the two-byte UTF-8 atom length encoding.
        equivalent = b"Xv" + u16(len(self.LOCAL)) + self.LOCAL + u32(1) + u32(0) + u32(CREATION)
        sock.sendall(frame(response(tup(atom("shunt"), atom("echo_reply"), binary(self.TEXT.encode())), equivalent), 4))
        self.finish(True)

    def test_epmd_missing_node(self):
        query = self.start_probe()
        query.sendall(b"w\x01")
        query.close()
        self.finish(False)

    def test_epmd_wrong_name(self):
        self.port_response(self.start_probe(), name=b"bad_peer")
        self.finish(False)

    def test_epmd_unsupported_version(self):
        self.port_response(self.start_probe(), high=5, low=5)
        self.finish(False)

    def test_remote_wrong_identity(self):
        sock = self.accept_name(self.start_probe())
        self.challenge(sock, name=b"other@127.0.0.1")
        self.assertEqual(sock.recv(1), b"")
        self.finish(False)

    def test_remote_missing_flags(self):
        sock = self.accept_name(self.start_probe())
        self.challenge(sock, flags=0)
        self.assertEqual(sock.recv(1), b"")
        self.finish(False)

    def test_status_length_rejected_before_body(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        sock.sendall(u16(4))
        assert_socket_closed(self, sock)
        self.finish(False, timeout=4)
        self.assert_listener_closed()

    def test_impossible_challenge_length_rejected_before_body(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        sock.sendall(frame(b"sok", 2) + u16(21))  # 19-byte prefix + at most two name bytes
        assert_socket_closed(self, sock)
        self.finish(False, timeout=4)
        self.assert_listener_closed()

    def test_maximum_challenge_frame_preserves_extensions(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        challenge = 0xC0FFEE
        packet = (b"N" + u64(FLAGS) + u32(challenge) + u32(REMOTE_CREATION)
                  + u16(len(self.PEER)) + self.PEER)
        packet += b"x" * (65535 - len(packet))
        sock.sendall(frame(b"sok", 2) + frame(packet, 2))
        reply = recv_frame(sock, 2)
        self.assertEqual(len(reply), 21)
        self.assertEqual(reply[:1], b"r")
        self.assertEqual(reply[5:], cookie_digest(self.cookie, challenge))
        sock.sendall(frame(b"a" + cookie_digest(self.cookie, int.from_bytes(reply[1:5], "big")), 2))
        sock.sendall(self.echo_reply(self.request(sock)))
        self.finish(True, timeout=4)
        self.assert_listener_closed()

    def test_ack_length_rejected_before_body(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        self.challenge(sock)
        reply = recv_frame(sock, 2)
        self.assertEqual(len(reply), 21)
        self.assertEqual(reply[0:1], b"r")
        self.assertEqual(reply[5:], cookie_digest(self.cookie, self.challenge_value))
        sock.sendall(u16(18))
        assert_socket_closed(self, sock)
        self.finish(False, timeout=4)
        self.assert_listener_closed()

    def test_remote_bad_ack(self):
        sock = self.accept_name(self.start_probe())
        self.handshake(sock, bad_ack=True)
        self.assertEqual(sock.recv(1), b"")
        self.finish(False)

    def test_status_refused(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        sock.sendall(frame(b"snot_allowed", 2))
        # Early length rejection can close with unread body bytes: Linux may
        # send a reset instead of EOF. Neither data nor timeout is a pass.
        assert_socket_closed(self, sock)
        self.finish(False, timeout=4)
        self.assert_listener_closed()

    def test_status_wrong_payload_same_length(self):
        sock = self.accept_name(self.start_probe(budget=20000))
        # A matching length is necessary, not sufficient: only sok is accepted.
        sock.sendall(frame(b"sno", 2))
        assert_socket_closed(self, sock)
        self.finish(False, timeout=4)
        self.assert_listener_closed()

    def test_reply_wrong_payload(self):
        sock = self.accept_name(self.start_probe())
        self.handshake(sock)
        sender = self.request(sock)
        sock.sendall(frame(response(tup(atom("shunt"), atom("echo_reply"), binary(b"wrong")), sender), 4))
        self.finish(False)

    def test_deadline_not_extended_by_ticks(self):
        sock = self.accept_name(self.start_probe(budget=800))
        self.handshake(sock)
        self.request(sock)
        # Keep sending traffic without providing the reply. The entire request
        # still times out, not one independent timeout per received packet.
        start = time.monotonic()
        for _ in range(20):
            try:
                sock.sendall(frame(b"", 4))
                if sock.recv(4) == b"": break
            except (BrokenPipeError, ConnectionResetError):
                break
            time.sleep(.05)
        self.finish(False)
        self.assertLess(time.monotonic() - start, 2.5)

    def test_lookup_deadline_and_registration_cleanup(self):
        self.start_probe(budget=500)
        self.finish(False)


class NativePeer(unittest.TestCase):
    @staticmethod
    def env(count=None, budget=None):
        env = os.environ.copy()
        for key, value in (("VASWEFT_PEER_COUNT", count), ("VASWEFT_PEER_MS", budget)):
            env.pop(key, None)
            if value is not None:
                env[key] = str(value)
        return env

    def listener(self, count=None, budget=None):
        port = free_port()
        proc = subprocess.Popen([str(BIN / "peer"), "listen", str(port)],
                                env=self.env(count, budget),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        # Wait for actual readiness without consuming the accepted connection.
        import select
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        self.assertIn(b"ready", proc.stdout.readline())
        return proc, port

    def client(self, count=None, budget=None):
        # An independent Python listener, not a Blood protocol oracle.
        server = socket.socket()
        self.addCleanup(server.close)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(5)
        proc = subprocess.Popen([str(BIN / "peer"), "ping", str(server.getsockname()[1]), "native"],
                                env=self.env(count, budget),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        sock, _ = server.accept()
        self.addCleanup(sock.close)
        sock.settimeout(3)
        return proc, sock

    def test_blood_to_blood(self):
        listener, port = self.listener()
        client = subprocess.run([str(BIN / "peer"), "ping", str(port), "vasweft-native"],
                                env=self.env(), capture_output=True, timeout=5)
        self.assertEqual(client.returncode, 0, client.stderr)
        self.assertIn(b"pong: vasweft-native", client.stdout)
        self.assertEqual(listener.wait(timeout=5), 0)

    def test_native_ephemeral_listener_reports_bound_port(self):
        proc = subprocess.Popen([str(BIN / "peer"), "listen", "0"],
                                env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        import select
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        line = proc.stdout.readline().strip()
        self.assertTrue(line.startswith(b"ready on loopback:"), line)
        port = int(line.split(b":")[1])
        self.assertTrue(0 < port <= 65535)
        with connect(port) as sock:
            sock.sendall(frame(b"\x01ephemeral", 4))
            self.assertEqual(recv_frame(sock, 4), b"\x02ephemeral")
            assert_socket_closed(self, sock)
        self.assertEqual(proc.wait(timeout=3), 0)

    def test_native_client_zero_port_rejected(self):
        proc = subprocess.run([str(BIN / "peer"), "ping", "0"],
                              env=self.env(), capture_output=True, timeout=3)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, b"")

    def test_native_batch_blood_to_blood(self):
        listener, port = self.listener(count=32)
        client = subprocess.run([str(BIN / "peer"), "ping", str(port), "vasweft-native"],
                                env=self.env(32), capture_output=True, timeout=8)
        self.assertEqual(client.returncode, 0, client.stderr)
        self.assertEqual(client.stdout.splitlines(), [b"pong: vasweft-native"] * 32)
        self.assertEqual(listener.wait(timeout=5), 0)

    def test_native_batch_listener_split_and_coalesced_frames(self):
        proc, port = self.listener(count=3, budget=15000)
        with connect(port) as sock:
            first = frame(b"\x01\x00\xff", 4)
            sock.sendall(first[:2])
            sock.sendall(first[2:] + frame(b"\x01", 4) + frame(b"\x01last", 4))
            self.assertEqual([recv_frame(sock, 4) for _ in range(3)],
                             [b"\x02\x00\xff", b"\x02", b"\x02last"])
            assert_socket_closed(self, sock)
        self.assertEqual(proc.wait(timeout=3), 0)

    def test_native_batch_listener_rejects_invalid_second_request(self):
        proc, port = self.listener(count=3, budget=15000)
        with connect(port) as sock:
            sock.sendall(frame(b"\x01ok", 4))
            self.assertEqual(recv_frame(sock, 4), b"\x02ok")
            # Queued third request must not be handled after the invalid frame.
            sock.sendall(frame(b"\x02bad", 4) + frame(b"\x01later", 4))
            assert_socket_closed(self, sock)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_batch_listener_rejects_early_eof(self):
        proc, port = self.listener(count=2, budget=15000)
        with connect(port) as sock:
            sock.sendall(frame(b"\x01ok", 4))
            self.assertEqual(recv_frame(sock, 4), b"\x02ok")
            sock.sendall(u32(4) + b"\x01")
            sock.shutdown(socket.SHUT_WR)
            assert_socket_closed(self, sock)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_batch_listener_rejects_empty_request(self):
        proc, port = self.listener(count=2, budget=15000)
        with connect(port) as sock:
            sock.sendall(frame(b"\x01ok", 4))
            self.assertEqual(recv_frame(sock, 4), b"\x02ok")
            # The native request requires at least its opcode; a queued
            # valid frame must not rescue the invalid second request.
            sock.sendall(frame(b"", 4) + frame(b"\x01later", 4))
            assert_socket_closed(self, sock)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_batch_listener_rejects_oversize_before_body(self):
        proc, port = self.listener(count=2, budget=15000)
        with connect(port) as sock:
            sock.sendall(frame(b"\x01ok", 4))
            self.assertEqual(recv_frame(sock, 4), b"\x02ok")
            sock.sendall(u32(1048577))
            assert_socket_closed(self, sock)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_batch_client_ordered_requests(self):
        proc, sock = self.client(count=3, budget=15000)
        for _ in range(3):
            self.assertEqual(recv_frame(sock, 4), b"\x01native")
            # No next request before a reply, even with a ready socket.
            import select
            self.assertFalse(select.select([sock], [], [], 0.1)[0])
            reply = frame(b"\x02native", 4)
            sock.sendall(reply[:5]); sock.sendall(reply[5:])
        assert_socket_closed(self, sock)
        out, err = proc.communicate(timeout=3)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(out.splitlines(), [b"pong: native"] * 3)

    def test_native_batch_client_wrong_reply_stops_before_third(self):
        proc, sock = self.client(count=3, budget=15000)
        self.assertEqual(recv_frame(sock, 4), b"\x01native")
        sock.sendall(frame(b"\x02native", 4))
        self.assertEqual(recv_frame(sock, 4), b"\x01native")
        sock.sendall(frame(b"\x02native!", 4))
        assert_socket_closed(self, sock)
        out, _ = proc.communicate(timeout=3)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(out.splitlines(), [b"pong: native"])

    def test_native_client_rejects_wrong_reply_length_before_body(self):
        proc, sock = self.client(count=3, budget=15000)
        self.assertEqual(recv_frame(sock, 4), b"\x01native")
        sock.sendall(frame(b"\x02native", 4))
        self.assertEqual(recv_frame(sock, 4), b"\x01native")
        sock.sendall(u32(8))  # expected 7; body deliberately withheld
        assert_socket_closed(self, sock)
        out, _ = proc.communicate(timeout=3)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(out.splitlines(), [b"pong: native"])

    def test_native_listener_accept_deadline(self):
        proc, _ = self.listener(count=2, budget=500)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_listener_total_deadline_includes_completed_exchange(self):
        proc, port = self.listener(count=2, budget=3000)
        with connect(port) as sock:
            # A fresh deadline after the first reply would last past the
            # following socket timeout; the original total deadline would not.
            time.sleep(1.8)
            sock.sendall(frame(b"\x01ok", 4))
            self.assertEqual(recv_frame(sock, 4), b"\x02ok")
            sock.settimeout(1.8)
            assert_socket_closed(self, sock)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_client_total_deadline_includes_completed_exchange(self):
        proc, sock = self.client(count=2, budget=3000)
        self.assertEqual(recv_frame(sock, 4), b"\x01native")
        time.sleep(1.8)
        sock.sendall(frame(b"\x02native", 4))
        self.assertEqual(recv_frame(sock, 4), b"\x01native")
        sock.settimeout(1.8)
        assert_socket_closed(self, sock)
        self.assertNotEqual(proc.wait(timeout=3), 0)

    def test_native_invalid_count_and_budget_before_network(self):
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            for count, budget in ((0, 5000), (33, 5000), (1, 49), (1, 600001)):
                for mode in ("ping", "listen"):
                    with self.subTest(count=count, budget=budget, mode=mode):
                        proc = subprocess.run([str(BIN / "peer"), mode, str(port)],
                                              env=self.env(count, budget),
                                              capture_output=True, timeout=3)
                        self.assertEqual(proc.returncode, 2, proc.stderr)
                        self.assertNotIn(b"ready", proc.stdout)
            import select
            self.assertFalse(select.select([server], [], [], 0.1)[0])


class RuntimeEnvelope(unittest.TestCase):
    """Independent v2 bytes against the actual generic node listener."""

    def oracle_listener(self):
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        return listener

    def oracle_session(self, listener, delay=0):
        sock, _ = listener.accept()
        self.addCleanup(sock.close)
        sock.settimeout(3)
        hello = recv_frame(sock, 4)
        self.assertEqual(hello[:4], b"VW\x02\x01")
        if delay:
            time.sleep(delay)
        sock.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(11) + b"oracle-node", 4))
        return sock

    def oracle_reply(self, sock, req, status=0, generation=0, payload=b""):
        sock.sendall(frame(b"VW\x02\x05" + req[4:12] + bytes([status]) + u64(generation) + payload, 4))

    def runtime_hello(self, sock, peer):
        sock.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
        hello = recv_frame(sock, 4)
        self.assertEqual(hello[:4], b"VW\x02\x01")
        self.assertEqual(hello[20:], u16(len(peer)) + peer)
        return hello[4:20]

    def runtime_request(self, incarnation, kind, ident, name, generation=0, payload=b"", budget=10000):
        return frame(b"VW\x02" + bytes([kind]) + u64(ident) + incarnation +
                     u64(generation) + u64(budget) + u16(len(name)) + name + payload, 4)

    def runtime_resolve(self, sock, incarnation, ident, name):
        sock.sendall(self.runtime_request(incarnation, 3, ident, name))
        response = recv_frame(sock, 4)
        self.assertEqual(response[:13], b"VW\x02\x05" + u64(ident) + b"\x00")
        self.assertEqual(len(response), 21)
        generation = int.from_bytes(response[13:21], "big")
        self.assertGreater(generation, 0)
        return generation

    def runtime_host(self, binary, *args):
        import select
        proc = subprocess.Popen([str(BIN / binary), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        ready = proc.stdout.readline()
        self.assertTrue(ready.startswith(b"ready:"), ready)
        return proc, int(ready.split(b":", 1)[1])

    def test_bounded_live_feed_with_separate_producer_and_consumer(self):
        import select
        _, port = self.runtime_host("cluster-example", "host-services", "feed", "127.0.0.1:0",
                                    "feed-offer,feed-next")
        with socket.create_connection(("127.0.0.1", port), timeout=4) as producer, \
             socket.create_connection(("127.0.0.1", port), timeout=4) as consumer:
            owner = self.runtime_hello(producer, b"feed")
            self.assertEqual(self.runtime_hello(consumer, b"feed"), owner)
            offer = self.runtime_resolve(producer, owner, 1, b"feed-offer")
            pull = self.runtime_resolve(consumer, owner, 1, b"feed-next")

            def send(sock, ident, name, generation, data):
                sock.sendall(self.runtime_request(owner, 4, ident, name, generation, data))

            def expect(sock, ident, status, generation, data):
                self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(ident) + bytes([status]) +
                                 u64(generation) + data)

            # Consumer pulls before data exists. An independent producer
            # supplies it without opening another connection or polling.
            send(consumer, 2, b"feed-next", pull, b"")
            self.assertFalse(select.select([consumer], [], [], 0.1)[0])
            send(producer, 2, b"feed-offer", offer, b"\x00\xff\x01")
            expect(producer, 2, 0, offer, b"queued")
            expect(consumer, 2, 0, pull, b"\x00\xff\x01")
            # Producer can run ahead, but only by the selected channel capacity.
            for i in range(16):
                send(producer, i + 3, b"feed-offer", offer, bytes([i]) * 4096)
                expect(producer, i + 3, 0, offer, b"queued")
            send(producer, 19, b"feed-offer", offer, b"overflow")
            expect(producer, 19, 1, offer, b"feed full")
            for i in range(16):
                send(consumer, i + 3, b"feed-next", pull, b"")
                expect(consumer, i + 3, 0, pull, bytes([i]) * 4096)
            send(consumer, 19, b"feed-next", pull, b"")
            expect(consumer, 19, 1, pull, b"feed empty")
            send(producer, 20, b"feed-offer", offer, b"x" * 4097)
            expect(producer, 20, 1, offer, b"invalid feed value")
            # The same sessions continue after full and empty observations.
            send(producer, 21, b"feed-offer", offer, b"again")
            expect(producer, 21, 0, offer, b"queued")
            send(consumer, 20, b"feed-next", pull, b"")
            expect(consumer, 20, 0, pull, b"again")

    def test_local_socket_pipeline_with_tcp_workers(self):
        import select
        import stat
        import tempfile

        # Real local IPC uses the same RPC framing, session and gateway as
        # TCP, without a second transport implementation or proxy process.
        _, ap = self.runtime_host("cluster-example", "host-services", "alpha", "127.0.0.1:0", "analyze")
        _, bp = self.runtime_host("cluster-example", "host-services", "beta", "127.0.0.1:0", "ledger")
        directory = tempfile.TemporaryDirectory(prefix="vw-", dir="/tmp")
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "gateway.sock"
        route = "unix:" + str(path)
        command = [str(BIN / "cluster-example"), "host-services", "gamma", route, "route",
                   "alpha", f"127.0.0.1:{ap}", "beta", f"127.0.0.1:{bp}"]
        gateway = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, gateway)
        self.assertTrue(select.select([gateway.stdout], [], [], 8)[0])
        self.assertEqual(gateway.stdout.readline(), f"ready:{route}\n".encode())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertTrue(stat.S_ISSOCK(path.stat().st_mode))

        # Independent raw-byte client proves the same native envelope and
        # opaque payload through the Unix socket and the remote TCP analyzer.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(4)
            sock.connect(str(path))
            incarnation = self.runtime_hello(sock, b"gamma")
            generation = self.runtime_resolve(sock, incarnation, 1, b"route")
            sock.sendall(self.runtime_request(incarnation, 4, 2, b"route", generation,
                                              b"analyze \x00\xff\x01"))
            self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(2) + b"\x00" +
                             u64(generation) + b"bytes=3 sum=256 zeros=1")

        # Native producer crosses the same two transports, over a full batch
        # and a partial batch, and the independent TCP read confirms storage.
        payload = bytes(range(256)) * 512 + b"\x00\xff\x01"
        expected = f"bytes={len(payload)} sum={sum(payload)} zeros={payload.count(0)}"
        pipeline = subprocess.run([str(BIN / "cluster-example"), "process", "caller", "gamma", route, "local"],
                                  input=payload, capture_output=True, timeout=15)
        self.assertEqual(pipeline.returncode, 0, pipeline.stderr)
        self.assertEqual(pipeline.stdout.decode().splitlines(), [
            "processed bytes=131072 sum=16711680 zeros=512", "processed " + expected, "ok " + expected])
        ledger = subprocess.run([str(BIN / "native-call"), "call", "reader", "beta", f"127.0.0.1:{bp}",
                                 "ledger", "get local"], capture_output=True, timeout=8)
        self.assertEqual(ledger.returncode, 0, ledger.stderr)
        self.assertEqual(ledger.stdout.decode(), "ok " + expected + "\n")

    def test_dedicated_ingress_checks_claim_before_disclosure_and_reuses_slot(self):
        import select
        env = dict(os.environ, VASWEFT_RPC_EXPECTED_CALLER="oracle")
        # Invalid selection and non-loopback bind fail before readiness.
        for name, address in [("", "127.0.0.1:0"), ("oracle", "0.0.0.0:0")]:
            refused = subprocess.run([str(BIN / "stateless-service"), "target", address],
                                     env=dict(env, VASWEFT_RPC_EXPECTED_CALLER=name),
                                     capture_output=True, timeout=3)
            self.assertEqual(refused.returncode, 2, refused.stderr)
            self.assertNotIn(b"ready:", refused.stdout)
        proc = subprocess.Popen([str(BIN / "stateless-service"), "target", "127.0.0.1:0", "1", "4", "1000"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        port = int(proc.stdout.readline().split(b":", 1)[1])
        # Obtain a valid exact reference, then close the sole connection.
        with connect(port) as first:
            inc = self.runtime_hello(first, b"target")
            generation = self.runtime_resolve(first, inc, 1, b"echo")
        # A valid-looking exact invocation pipelined behind the wrong claim
        # must not get a hello, resolution or application response.
        with connect(port) as wrong:
            wrong.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(5) + b"other", 4) +
                          self.runtime_request(inc, 4, 1, b"echo", generation, b"wrong"))
            assert_socket_closed(self, wrong)
            # Slot reclaimed even though the refusing caller socket stays open.
            with connect(port) as good:
                self.assertEqual(self.runtime_hello(good, b"target"), inc)
                good.sendall(self.runtime_request(inc, 4, 1, b"echo", generation, b"right"))
                self.assertEqual(recv_frame(good, 4), b"VW\x02\x05" + u64(1) + b"\x00" + u64(generation) + b"right")
        # The matching claim is accepted directly on plaintext; the preceding
        # checks are NOT proof of authentication. Only an external protected
        # route and inaccessible backend can provide that property.

    def test_idle_stream_population_preserves_application_and_control_progress(self):
        # Keep six complete handshaken streams open. A default server's
        # configured call concurrency is not a reason to occupy eight
        # carrier threads on each stream before it has submitted a call.
        # The same test can be run under a process-local carrier constraint.
        proc, port = self.runtime_host("cluster-example", "host-services", "idle-pressure", "127.0.0.1:0", "echo")
        streams = []
        for _ in range(6):
            sock = connect(port)
            self.addCleanup(sock.close)
            inc = self.runtime_hello(sock, b"idle-pressure")
            streams.append((sock, inc))
        for sock, inc in streams:
            gen = self.runtime_resolve(sock, inc, 1, b"echo")
            sock.sendall(self.runtime_request(inc, 4, 2, b"echo", gen, b"progress"))
            self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(gen) + b"progress")
        self.assertIsNone(proc.poll())

    def test_local_quiescence_withdraws_catalog_and_drains_admitted_call(self):
        import select
        proc = subprocess.Popen([str(BIN / "cluster-example"), "host-drain", "draining", "127.0.0.1:0", "ledger,wait,echo", "50"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        self.addCleanup(stop, proc)
        self.addCleanup(proc.stdin.close)

        def event(expected):
            self.assertTrue(select.select([proc.stdout], [], [], 5)[0], expected)
            self.assertEqual(proc.stdout.readline(), expected)

        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        ready = proc.stdout.readline()
        self.assertTrue(ready.startswith(b"ready:"), ready)
        port = int(ready.split(b":", 1)[1])
        with connect(port) as active, connect(port) as observer:
            inc = self.runtime_hello(active, b"draining")
            self.assertEqual(self.runtime_hello(observer, b"draining"), inc)
            generation = self.runtime_resolve(active, inc, 1, b"wait")
            echo = self.runtime_resolve(observer, inc, 1, b"echo")
            observer.sendall(self.runtime_request(inc, 7, 2, b"catalog"))
            catalog = recv_frame(observer, 4)
            self.assertEqual(catalog[:25], b"VW\x02\x05" + u64(2) + b"\x00" + u64(0) + b"VW\x02\x08")
            revision = int.from_bytes(catalog[25:33], "big")
            self.assertEqual(int.from_bytes(catalog[33:35], "big"), 3)
            observer.sendall(self.runtime_request(inc, 9, 3, b"catalog", payload=u64(revision) + u32(4000)))
            active.sendall(self.runtime_request(inc, 4, 2, b"wait", generation, b"1800", budget=5000))
            event(b"admitted wait\n")
            proc.stdin.write(b"quiesce\n")
            event(b"quiescing\n")
            event(b"drain-pending\n")
            empty = b"VW\x02\x08" + u64(revision + 3) + u16(0)
            self.assertEqual(recv_frame(observer, 4), b"VW\x02\x05" + u64(3) + b"\x00" + u64(0) + empty)
            # Both short controls and exact admission are still responsive.
            observer.sendall(self.runtime_request(inc, 3, 4, b"echo"))
            self.assertEqual(recv_frame(observer, 4), b"VW\x02\x05" + u64(4) + b"\x02" + u64(0))
            observer.sendall(self.runtime_request(inc, 4, 5, b"echo", echo, b"must-not-enter"))
            self.assertEqual(recv_frame(observer, 4), b"VW\x02\x05" + u64(5) + b"\x02" + u64(0))
            self.assertEqual(recv_frame(active, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(generation) + b"waited")
            proc.stdin.write(b"quiesce\n")
            event(b"quiescing\n")
            event(b"drained\n")
            observer.sendall(self.runtime_request(inc, 7, 6, b"catalog"))
            self.assertEqual(recv_frame(observer, 4), b"VW\x02\x05" + u64(6) + b"\x00" + u64(0) + empty)
            proc.stdin.write(b"stop\n")
            event(b"stopped\n")
            self.assertEqual(proc.wait(timeout=5), 0)
            assert_socket_closed(self, active)
            assert_socket_closed(self, observer)

    def test_registration_admission_isolates_sibling_and_reclaims_permit(self):
        import select
        proc, port = self.runtime_host("cluster-example", "host-services", "limited", "127.0.0.1:0", "limited-wait,echo")
        with connect(port) as first, connect(port) as second:
            inc = self.runtime_hello(first, b"limited")
            self.assertEqual(self.runtime_hello(second, b"limited"), inc)
            gen = self.runtime_resolve(first, inc, 1, b"limited-wait")
            first.sendall(self.runtime_request(inc, 4, 2, b"limited-wait", gen, b"8000", budget=2500))
            self.assertTrue(select.select([proc.stdout], [], [], 2)[0])
            self.assertEqual(proc.stdout.readline(), b"admitted wait\n")
            self.assertEqual(self.runtime_resolve(second, inc, 3, b"limited-wait"), gen)
            second.sendall(self.runtime_request(inc, 4, 4, b"limited-wait", gen, b"0"))
            self.assertEqual(recv_frame(second, 4), b"VW\x02\x05" + u64(4) + b"\x04" + u64(0))
            echo = self.runtime_resolve(second, inc, 5, b"echo")
            second.sendall(self.runtime_request(inc, 4, 6, b"echo", echo, b"sibling"))
            self.assertEqual(recv_frame(second, 4), b"VW\x02\x05" + u64(6) + b"\x00" + u64(echo) + b"sibling")
            second.sendall(self.runtime_request(inc, 7, 7, b"catalog"))
            catalog = recv_frame(second, 4)
            self.assertEqual(catalog[:25], b"VW\x02\x05" + u64(7) + b"\x00" + u64(0) + b"VW\x02\x08")
            self.assertFalse(select.select([proc.stdout], [], [], 0)[0], "rejected handler entered")
            self.assertEqual(recv_frame(first, 4), b"VW\x02\x05" + u64(2) + b"\x05" + u64(0))
            second.sendall(self.runtime_request(inc, 4, 8, b"limited-wait", gen, b"0"))
            self.assertEqual(recv_frame(second, 4), b"VW\x02\x05" + u64(8) + b"\x00" + u64(gen) + b"waited")
            self.assertTrue(select.select([proc.stdout], [], [], 2)[0])
            self.assertEqual(proc.stdout.readline(), b"admitted wait\n")

    def test_short_controls_progress_while_call_workers_busy(self):
        import select
        proc, port = self.runtime_host("cluster-example", "host-services", "pressure", "127.0.0.1:0", "wait,echo")
        with connect(port) as sock:
            incarnation = self.runtime_hello(sock, b"pressure")
            generation = self.runtime_resolve(sock, incarnation, 1, b"wait")
            # All eight application workers must be inside real handlers;
            # stdout is the admission gate, not a guessed scheduling delay.
            sock.sendall(b"".join(self.runtime_request(incarnation, 4, i, b"wait", generation, b"8000") for i in range(2, 10)))
            deadline = time.monotonic() + 4
            admitted = b""
            while admitted.count(b"admitted wait\n") < 8:
                self.assertGreater(deadline - time.monotonic(), 0)
                self.assertTrue(select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))[0])
                chunk = os.read(proc.stdout.fileno(), 1024)
                self.assertTrue(chunk)
                admitted += chunk
            sock.sendall(self.runtime_request(incarnation, 3, 10, b"echo") +
                         self.runtime_request(incarnation, 7, 11, b"catalog"))
            replies = {int.from_bytes(r[4:12], "big"): r for r in (recv_frame(sock, 4), recv_frame(sock, 4))}
            self.assertEqual(set(replies), {10, 11})
            self.assertEqual(replies[10][:13], b"VW\x02\x05" + u64(10) + b"\x00")
            self.assertGreater(int.from_bytes(replies[10][13:21], "big"), 0)
            self.assertEqual(replies[11][:21], b"VW\x02\x05" + u64(11) + b"\x00" + u64(0))
            self.assertEqual(replies[11][21:25], b"VW\x02\x08")
        # The old session is cancelled on EOF. A new peer remains usable.
        with connect(port) as sibling:
            incarnation = self.runtime_hello(sibling, b"pressure")
            generation = self.runtime_resolve(sibling, incarnation, 1, b"echo")
            sibling.sendall(self.runtime_request(incarnation, 4, 2, b"echo", generation, b"alive"))
            self.assertEqual(recv_frame(sibling, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(generation) + b"alive")

    def test_watch_lane_saturation_preserves_short_controls_and_calls(self):
        _, port = self.runtime_host("cluster-example", "host-services", "watch-pressure", "127.0.0.1:0", "echo")
        with connect(port) as sock, connect(port) as sibling:
            inc = self.runtime_hello(sock, b"watch-pressure")
            gen = self.runtime_resolve(sock, inc, 1, b"echo")
            sock.sendall(self.runtime_request(inc, 7, 2, b"catalog"))
            catalog = recv_frame(sock, 4)
            self.assertEqual(catalog[:25], b"VW\x02\x05" + u64(2) + b"\x00" + u64(0) + b"VW\x02\x08")
            revision = int.from_bytes(catalog[25:33], "big")
            # A single active watch and one queued watch are the only long
            # control slots. Six equal-revision watches cannot all enter.
            watch = u64(revision) + struct.pack(">I", 4000)
            sock.sendall(b"".join(self.runtime_request(inc, 9, i, b"catalog", payload=watch) for i in range(3, 9)) +
                         self.runtime_request(inc, 3, 9, b"echo") +
                         self.runtime_request(inc, 7, 10, b"catalog") +
                         self.runtime_request(inc, 4, 11, b"echo", gen, b"during-watch-pressure"))
            # Keep the sibling independently useful while the watches wait.
            other_inc = self.runtime_hello(sibling, b"watch-pressure")
            other_gen = self.runtime_resolve(sibling, other_inc, 1, b"echo")
            sibling.sendall(self.runtime_request(other_inc, 4, 2, b"echo", other_gen, b"sibling"))
            self.assertEqual(recv_frame(sibling, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(other_gen) + b"sibling")
            busy, controls = set(), set()
            until = time.monotonic() + 3
            while len(busy) < 4 or controls != {9, 10, 11}:
                remaining = until - time.monotonic()
                self.assertGreater(remaining, 0)
                sock.settimeout(remaining)
                reply = recv_frame(sock, 4)
                ident = int.from_bytes(reply[4:12], "big")
                if 3 <= ident < 9:
                    self.assertEqual(reply, b"VW\x02\x05" + u64(ident) + b"\x04" + u64(0))
                    self.assertNotIn(ident, busy)
                    busy.add(ident)
                else:
                    expected = {9: b"VW\x02\x05" + u64(9) + b"\x00" + u64(gen),
                                10: b"VW\x02\x05" + u64(10) + b"\x00" + u64(0) + catalog[21:],
                                11: b"VW\x02\x05" + u64(11) + b"\x00" + u64(gen) + b"during-watch-pressure"}
                    self.assertIn(ident, expected)
                    self.assertNotIn(ident, controls)
                    self.assertEqual(reply, expected[ident])
                    controls.add(ident)
        # Closing the flooded session must not leave the listener unusable.
        with connect(port) as replacement:
            new_inc = self.runtime_hello(replacement, b"watch-pressure")
            replacement.sendall(self.runtime_request(new_inc, 9, 1, b"catalog", payload=u64(revision) + struct.pack(">I", 50)))
            self.assertEqual(recv_frame(replacement, 4), b"VW\x02\x05" + u64(1) + b"\x00" + u64(0) + b"VW\x02\x0a" + u64(revision))

    def test_slow_reader_shed_reuses_owned_connection_slot(self):
        # Two server slots: keep an independent sibling alive throughout.
        # A third handshake cannot complete until the non-reader is retired.
        # The independent oracle never reads its flooded stream after resolve.
        proc, port = self.runtime_host("stateless-service", "pressure", "127.0.0.1:0", "2", "2", "600")
        with socket.socket() as stalled, connect(port) as sibling:
            stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            stalled.settimeout(3)
            stalled.connect(("127.0.0.1", port))
            slow_inc = self.runtime_hello(stalled, b"pressure")
            slow_gen = self.runtime_resolve(stalled, slow_inc, 1, b"echo")
            inc = self.runtime_hello(sibling, b"pressure")
            gen = self.runtime_resolve(sibling, inc, 1, b"echo")
            data = bytes(range(256)) * 256
            # Bounded adversarial flood. OS buffering is not the pass
            # criterion: actual new handshake while the unread socket and
            # sibling are still open establishes server slot reclamation.
            started = time.monotonic()
            sent = 0
            try:
                for ident in range(2, 98):
                    stalled.sendall(self.runtime_request(slow_inc, 4, ident, b"echo", slow_gen, data))
                    sent += 1
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
            self.assertGreater(sent, 0)
            sibling.sendall(self.runtime_request(inc, 4, 2, b"echo", gen, b"sibling"))
            self.assertEqual(recv_frame(sibling, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(gen) + b"sibling")
            with connect(port) as replacement:
                new_inc = self.runtime_hello(replacement, b"pressure")
                new_gen = self.runtime_resolve(replacement, new_inc, 1, b"echo")
                replacement.sendall(self.runtime_request(new_inc, 4, 2, b"echo", new_gen, b"reused"))
                self.assertEqual(recv_frame(replacement, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(new_gen) + b"reused")
            self.assertLess(time.monotonic() - started, 7)
            self.assertIsNone(proc.poll())

    def test_direct_one_shot_exact_fence_and_uncertainty(self):
        import select
        for scenario in ("success", "wrong-resolution-id", "lost-call", "wrong-generation"):
            with self.subTest(scenario=scenario):
                listener = self.oracle_listener()
                env = {**os.environ, "VASWEFT_RPC_READ_MS": "600",
                       "VASWEFT_RPC_WRITE_MS": "1000", "VASWEFT_RPC_IN_FLIGHT_MS": "1000"}
                proc = subprocess.Popen([str(BIN / "native-call"), "direct", "caller", "oracle-node",
                                         f"127.0.0.1:{listener.getsockname()[1]}", "echo", "value"],
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(stop, proc)
                inc = bytes(range(16))
                with self.oracle_session(listener) as sock:
                    req = recv_frame(sock, 4)
                    self.assertEqual(req[:36] + req[44:], b"VW\x02\x03" + u64(1) + inc + u64(0) + u16(4) + b"echo")
                    self.assertTrue(0 < int.from_bytes(req[36:44], "big") <= 600)
                    if scenario == "wrong-resolution-id":
                        sock.sendall(frame(b"VW\x02\x05" + u64(99) + b"\x00" + u64(7), 4))
                    else:
                        self.oracle_reply(sock, req, generation=7)
                        req = recv_frame(sock, 4)
                        self.assertEqual(req[:36] + req[44:], b"VW\x02\x04" + u64(2) + inc + u64(7) + u16(4) + b"echo" + b"value")
                        self.assertTrue(0 < int.from_bytes(req[36:44], "big") <= 600)
                        if scenario != "lost-call":
                            self.oracle_reply(sock, req, generation=8 if scenario == "wrong-generation" else 7, payload=b"value")
                    assert_socket_closed(self, sock)
                out, err = proc.communicate(timeout=3)
                self.assertEqual(proc.returncode, 0, err)
                self.assertEqual(out, {"success": b"ok value\n", "wrong-resolution-id": b"rejected \n"}.get(scenario, b"unknown \n"))
                self.assertFalse(select.select([listener], [], [], 0)[0], "unexpected replay connection")

    def test_typed_group_correlates_distinct_names_and_arrivals(self):
        for finish in (True, False):
            with self.subTest(finish=finish):
                listener = self.oracle_listener()
                proc = subprocess.Popen([str(BIN / "native-call"), "arrivals", "caller", "oracle-node",
                                         f"127.0.0.1:{listener.getsockname()[1]}", "echo", "first", "other", "second"],
                                        env={**os.environ, "VASWEFT_RPC_CALL_MS": "10000" if finish else "1500"},
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(stop, proc)
                with self.oracle_session(listener) as sock:
                    resolves = [recv_frame(sock, 4) for _ in range(2)]
                    self.assertEqual([r[:4] for r in resolves], [b"VW\x02\x03"] * 2)
                    self.assertEqual([r[44:] for r in resolves], [u16(4) + b"echo", u16(5) + b"other"])
                    self.oracle_reply(sock, resolves[1], generation=11)
                    self.oracle_reply(sock, resolves[0], generation=7)
                    calls = [recv_frame(sock, 4) for _ in range(2)]
                    self.assertEqual([r[:4] for r in calls], [b"VW\x02\x04"] * 2)
                    self.assertEqual([r[28:36] + r[44:] for r in calls],
                                     [u64(7) + u16(4) + b"echofirst", u64(11) + u16(5) + b"othersecond"])
                    self.oracle_reply(sock, calls[1], generation=11, payload=b"second")
                    # Do not send the first reply until the second has reached the
                    # application. This is a causal gate, not a timing comparison.
                    import select
                    self.assertTrue(select.select([proc.stdout], [], [], 3)[0], "completion withheld until group finished")
                    self.assertEqual(proc.stdout.readline(), b"1 ok second\n")
                    self.assertIsNone(proc.poll())
                    if finish:
                        self.oracle_reply(sock, calls[0], generation=7, payload=b"first")
                    assert_socket_closed(self, sock)
                out, err = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, err)
                self.assertEqual(out, b"0 ok first\n" if finish else b"0 unknown \n")

    def test_v2_rejects_old_hello_and_invalid_duration(self):
        _, port = self.runtime_host("stateless-service", "version", "127.0.0.1:0")
        with connect(port) as old:
            old.sendall(frame(b"VW\x01\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
            assert_socket_closed(self, old)
        for duration in (0, 2**64 - 1):
            with connect(port) as sock:
                inc = self.runtime_hello(sock, b"version")
                sock.sendall(self.runtime_request(inc, 3, 1, b"echo", budget=duration))
                assert_socket_closed(self, sock)
        with connect(port) as sock:
            inc = self.runtime_hello(sock, b"version")
            gen = self.runtime_resolve(sock, inc, 1, b"echo")
            sock.sendall(self.runtime_request(inc, 4, 2, b"echo", gen, b"valid"))
            self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(2) + b"\x00" + u64(gen) + b"valid")

    def test_one_shot_remaining_duration_not_renewed(self):
        import select
        for expire in (False, True):
            with self.subTest(expire=expire):
                listener = self.oracle_listener()
                budget = 750 if expire else 2000
                env = {**os.environ, "VASWEFT_RPC_CALL_MS": str(budget)}
                proc = subprocess.Popen([str(BIN / "native-call"), "direct", "caller", "oracle-node",
                                         f"127.0.0.1:{listener.getsockname()[1]}", "echo", "value"],
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(stop, proc)
                with self.oracle_session(listener, delay=0.3) as sock:
                    first = recv_frame(sock, 4)
                    self.assertEqual(first[:4], b"VW\x02\x03")
                    remaining = int.from_bytes(first[36:44], "big")
                    self.assertTrue(0 < remaining <= budget - 250, remaining)
                    if not expire:
                        time.sleep(0.35)
                        self.oracle_reply(sock, first, generation=7)
                        call = recv_frame(sock, 4)
                        self.assertEqual(call[:4], b"VW\x02\x04")
                        self.assertTrue(0 < int.from_bytes(call[36:44], "big") <= remaining - 300)
                        self.oracle_reply(sock, call, generation=7, payload=b"value")
                    # An expired resolution must not send an invocation.
                    assert_socket_closed(self, sock)
                out, err = proc.communicate(timeout=3)
                self.assertEqual(proc.returncode, 0, err)
                self.assertEqual(out, b"deadline \n" if expire else b"ok value\n")
                self.assertFalse(select.select([listener], [], [], 0)[0])

    def test_queue_residence_and_admitted_timeout_distinct(self):
        import select
        proc, port = self.runtime_host("cluster-example", "host-services", "deadline-host", "127.0.0.1:0", "wait,echo")
        with connect(port) as sock:
            sock.settimeout(5)
            inc = self.runtime_hello(sock, b"deadline-host")
            gen = self.runtime_resolve(sock, inc, 1, b"wait")
            sock.sendall(b"".join(self.runtime_request(inc, 4, i, b"wait", gen, b"2500", budget=5000) for i in range(2, 10)))
            admitted = b""
            end = time.monotonic() + 2
            while admitted.count(b"admitted wait\n") < 8:
                self.assertTrue(select.select([proc.stdout], [], [], max(0, end - time.monotonic()))[0])
                chunk = os.read(proc.stdout.fileno(), 1024)
                self.assertTrue(chunk)
                admitted += chunk
            self.assertEqual(admitted, b"admitted wait\n" * 8)
            sock.sendall(self.runtime_request(inc, 4, 10, b"wait", gen, b"0", budget=100) +
                         self.runtime_request(inc, 3, 11, b"echo"))
            replies = {int.from_bytes(r[4:12], "big"): r for r in (recv_frame(sock, 4) for _ in range(10))}
            self.assertEqual(set(replies), set(range(2, 12)))
            self.assertEqual(replies[10], b"VW\x02\x05" + u64(10) + b"\x06" + u64(0))
            for ident in range(2, 10):
                self.assertEqual(replies[ident], b"VW\x02\x05" + u64(ident) + b"\x00" + u64(gen) + b"waited")
            self.assertFalse(select.select([proc.stdout], [], [], 0)[0], "expired queued handler ran")
            sock.sendall(self.runtime_request(inc, 4, 12, b"wait", gen, b"8000", budget=500))
            self.assertTrue(select.select([proc.stdout], [], [], 2)[0])
            self.assertEqual(os.read(proc.stdout.fileno(), 1024), b"admitted wait\n")
            self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(12) + b"\x05" + u64(0))
            echo = int.from_bytes(replies[11][13:21], "big")
            sock.sendall(self.runtime_request(inc, 4, 13, b"echo", echo, b"alive"))
            self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(13) + b"\x00" + u64(echo) + b"alive")

    def test_forwarded_deadline_across_two_real_hosts(self):
        import select
        listener = self.oracle_listener()
        middle = subprocess.Popen([str(BIN / "cluster-example"), "host-services", "middle", "127.0.0.1:0", "route",
                                   "oracle-node", f"127.0.0.1:{listener.getsockname()[1]}"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, middle)
        with self.oracle_session(listener) as observation:
            catalog = recv_frame(observation, 4)
            self.assertEqual(catalog[:4], b"VW\x02\x07")
            self.oracle_reply(observation, catalog, payload=b"VW\x02\x08" + u64(7) + u16(1) + u16(4) + b"echo" + u64(7))

            # Keep the independent observation stream valid during both host
            # startups. Otherwise its 3s budget can expire before the call,
            # and its reconnect can be mistaken for the invocation stream.
            def confirm_watch():
                watch = recv_frame(observation, 4)
                self.assertEqual(watch[:4], b"VW\x02\x09")
                self.oracle_reply(observation, watch, payload=b"VW\x02\x0a" + u64(7))

            def ready_port(proc):
                end = time.monotonic() + 5
                while True:
                    readable = select.select([proc.stdout, observation], [], [], max(0, end - time.monotonic()))[0]
                    self.assertTrue(readable, "host did not publish readiness")
                    if proc.stdout in readable:
                        ready = proc.stdout.readline()
                        self.assertTrue(ready.startswith(b"ready:"), ready)
                        return int(ready.split(b":", 1)[1])
                    confirm_watch()
                    self.assertGreater(end - time.monotonic(), 0)

            port = ready_port(middle)
            outer_proc = subprocess.Popen([str(BIN / "cluster-example"), "host-services", "outer", "127.0.0.1:0", "relay",
                                           "middle", f"127.0.0.1:{port}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(stop, outer_proc)
            outer = ready_port(outer_proc)
            with connect(outer) as sock:
                inc = self.runtime_hello(sock, b"outer")
                gen = self.runtime_resolve(sock, inc, 1, b"relay")
                # Explicit watch progress just before submission; the entire
                # 2400ms call now fits within the next 3000ms watch budget.
                confirm_watch()
                # Repeated routed calls share the already-observed stream;
                # watches and calls retain their own correlation IDs.
                for outer_id, payload in ((2, b"value"), (3, b"\x00\xffnext \x80"), (4, b"lost")):
                    sock.sendall(self.runtime_request(inc, 4, outer_id, b"relay", gen, b"route echo " + payload, budget=2400))
                    while True:
                        readable = select.select([observation, listener], [], [], 4)[0]
                        self.assertTrue(readable, "forwarded call did not arrive")
                        self.assertNotIn(listener, readable, "forwarding dialed instead of reusing observation")
                        req = recv_frame(observation, 4)
                        if req[:4] == b"VW\x02\x09":
                            self.oracle_reply(observation, req, payload=b"VW\x02\x0a" + u64(7))
                            continue
                        break
                    self.assertEqual(req[:4] + req[12:36] + req[44:], b"VW\x02\x04" + bytes(range(16)) + u64(7) + u16(4) + b"echo" + payload)
                    self.assertGreater(int.from_bytes(req[4:12], "big"), 1)
                    remaining = int.from_bytes(req[36:44], "big")
                    self.assertTrue(0 < remaining <= 2400, remaining)
                    if payload == b"lost":
                        # The oracle received an invocation. EOF cannot prove
                        # it did not execute. A replacement may observe but
                        # must not replay this request.
                        observation.shutdown(socket.SHUT_RDWR)
                        self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(outer_id) + b"\x05" + u64(0))
                        with self.oracle_session(listener) as replacement:
                            request = recv_frame(replacement, 4)
                            self.assertEqual(request[:4], b"VW\x02\x07")
                        break
                    self.oracle_reply(observation, req, generation=7, payload=payload)
                    self.assertEqual(recv_frame(sock, 4), b"VW\x02\x05" + u64(outer_id) + b"\x00" + u64(gen) + payload)
                    self.assertFalse(select.select([listener], [], [], 0)[0])
                print(f"forwarded remaining duration: 2400 -> {remaining} ms; retained observation stream", flush=True)

    def test_client_retires_lost_reply_and_partial_frame(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                listener = self.oracle_listener()
                env = {**os.environ, "VASWEFT_RPC_READ_MS": "600" if partial else "5000",
                       "VASWEFT_RPC_WRITE_MS": "1000", "VASWEFT_RPC_IN_FLIGHT_MS": "4000" if partial else "800"}
                proc = subprocess.Popen([str(BIN / "native-call"), "call", "caller", "oracle-node",
                                         f"127.0.0.1:{listener.getsockname()[1]}", "echo", "one", "echo", "two"],
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(stop, proc)
                with self.oracle_session(listener) as sock:
                    for _ in range(2):
                        req = recv_frame(sock, 4)
                        self.assertEqual(req[:4], b"VW\x02\x03")
                        self.oracle_reply(sock, req, generation=1)
                    calls = [recv_frame(sock, 4) for _ in range(2)]
                    self.assertEqual({req[-3:] for req in calls}, {b"one", b"two"})
                    for req in calls:
                        self.assertEqual(req[:4], b"VW\x02\x04")
                    started = time.monotonic()
                    if partial:
                        sock.sendall(b"\x00\x00")  # stall within the frame header
                    else:
                        one = next(req for req in calls if req.endswith(b"one"))
                        self.oracle_reply(sock, one, generation=1, payload=b"one")
                    # Neither the 10-second caller ticket nor a per-read reset
                    # is the liveness policy. Peer remains open, sends no EOF.
                    assert_socket_closed(self, sock)
                    self.assertLess(time.monotonic() - started, 2.8)
                out, err = proc.communicate(timeout=3)
                self.assertEqual(proc.returncode, 0, err)
                self.assertEqual(out, b"unknown \nunknown \n" if partial else b"ok one\nunknown \n")

    def test_reconnected_contradictory_catalog_withdraws_route(self):
        # A catalog from the same incarnation at the same revision cannot
        # contradict its previously confirmed entry set. The exact same
        # bytes in a different enumeration order are fine. All three
        # connections below come from a real continuous observer.
        listener = self.oracle_listener()
        addr = f"127.0.0.1:{listener.getsockname()[1]}"
        proc = subprocess.Popen([str(BIN / "cluster-example"), "host-services", "router",
                                 "127.0.0.1:0", "route", "oracle-node", addr],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        import select
        original = b"VW\x02\x08" + u64(2) + u16(2) + u16(4) + b"echo" + u64(1) + u16(5) + b"other" + u64(2)
        contradictory = b"VW\x02\x08" + u64(2) + u16(1) + u16(5) + b"other" + u64(2)
        reordered = b"VW\x02\x08" + u64(2) + u16(2) + u16(5) + b"other" + u64(2) + u16(4) + b"echo" + u64(1)
        with self.oracle_session(listener) as first:
            req = recv_frame(first, 4)
            self.assertEqual(req[:4], b"VW\x02\x07")
            self.oracle_reply(first, req, payload=original)
            watch = recv_frame(first, 4)
            self.assertEqual(watch[:4], b"VW\x02\x09")
            self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
            port = int(proc.stdout.readline().split(b":", 1)[1])
            self.oracle_reply(first, watch, status=4)
            assert_socket_closed(self, first)
        with self.oracle_session(listener) as bad:
            req = recv_frame(bad, 4)
            self.assertEqual(req[:4], b"VW\x02\x07")
            self.oracle_reply(bad, req, payload=contradictory)
            # A contradicted observation must retire the observing stream,
            # not publish reachability and start a watch on the new contents.
            assert_socket_closed(self, bad)
        # Hold the next reconnect before its catalog response. This gates the
        # unavailable interval; no racing sleep or assumed retry duration.
        with self.oracle_session(listener) as repaired, connect(port) as caller:
            req = recv_frame(repaired, 4)
            self.assertEqual(req[:4], b"VW\x02\x07")
            inc = self.runtime_hello(caller, b"router")
            gen = self.runtime_resolve(caller, inc, 1, b"route")
            caller.sendall(self.runtime_request(inc, 4, 2, b"route", gen, b"echo no", budget=1000))
            response = recv_frame(caller, 4)
            self.assertEqual(response, b"VW\x02\x05" + u64(2) + b"\x01" + u64(gen) + b"forward echo route unavailable")
            self.assertFalse(select.select([listener], [], [], 0)[0], "unavailable route dialed")
            self.oracle_reply(repaired, req, payload=reordered)
            watch = recv_frame(repaired, 4)
            self.assertEqual(watch[:4], b"VW\x02\x09")
            caller.sendall(self.runtime_request(inc, 4, 3, b"route", gen, b"echo recovered", budget=2000))
            request = recv_frame(repaired, 4)
            self.assertEqual(request[:4], b"VW\x02\x04")
            self.assertEqual(request[12:36], bytes(range(16)) + u64(1))
            self.assertTrue(request.endswith(b"echo" + b"recovered"))
            self.oracle_reply(repaired, request, generation=1, payload=b"recovered")
            self.assertFalse(select.select([listener], [], [], 0)[0], "repaired route opened a separate stream")
            self.assertEqual(recv_frame(caller, 4), b"VW\x02\x05" + u64(3) + b"\x00" + u64(gen) + b"recovered")

    def test_one_shot_discovery_is_fenced_and_spends_route_deadline(self):
        import select
        catalog = b"VW\x02\x08" + u64(1) + u16(1) + u16(4) + b"echo" + u64(1)
        for corrupt in (True, False):
            with self.subTest(corrupt=corrupt):
                listener = self.oracle_listener()
                proc = subprocess.Popen([str(BIN / "cluster-example"), "route", "caller", "echo", "payload",
                                         "oracle-node", f"127.0.0.1:{listener.getsockname()[1]}"],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(stop, proc)
                with self.oracle_session(listener) as discovery:
                    req = recv_frame(discovery, 4)
                    self.assertEqual(req[:12], b"VW\x02\x07" + u64(1))
                    self.assertLessEqual(int.from_bytes(req[36:44], "big"), 3000)
                    # This delay consumes the existing discovery cap and the
                    # overall route budget; it must not grant fresh call time.
                    if not corrupt:
                        time.sleep(0.45)
                    self.oracle_reply(discovery, req, payload=catalog + (b"\x00" if corrupt else b""))
                    assert_socket_closed(self, discovery)
                if corrupt:
                    out, err = proc.communicate(timeout=3)
                    self.assertEqual(proc.returncode, 0, err)
                    self.assertEqual(out, b"incomplete\n")
                    self.assertFalse(select.select([listener], [], [], 0)[0], "invalid catalog caused invocation")
                else:
                    with self.oracle_session(listener) as invocation:
                        req = recv_frame(invocation, 4)
                        self.assertEqual(req[:12], b"VW\x02\x04" + u64(1))
                        self.assertEqual(req[12:36], bytes(range(16)) + u64(1))
                        remaining = int.from_bytes(req[36:44], "big")
                        self.assertGreater(remaining, 0)
                        print(f"discovery route budget remaining: {remaining} ms (initial 5000 ms)", flush=True)
                        self.assertLessEqual(remaining, 4550)
                        self.oracle_reply(invocation, req, generation=1, payload=b"payload")
                        assert_socket_closed(self, invocation)
                    out, err = proc.communicate(timeout=3)
                    self.assertEqual(proc.returncode, 0, err)
                    self.assertEqual(out, b"ok payload\n")

    def test_observer_backoff_requires_watch_progress(self):
        listener = self.oracle_listener()
        proc = subprocess.Popen([str(BIN / "cluster-example"), "watch", "caller", "oracle-node",
                                 f"127.0.0.1:{listener.getsockname()[1]}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        catalog = b"VW\x02\x08" + u64(1) + u16(1) + u16(4) + b"echo" + u64(1)
        previous = None
        for attempt in range(7):
            sock = self.oracle_session(listener)
            now = time.monotonic()
            if previous is not None:
                # Backoff grows through successful handshakes/catalogs followed
                # by Busy or dropped watches. After stable progress it resets.
                minimum = (0.1, 0.2, 0.4, 0.8, 1.6, 0.1)[attempt - 1]
                self.assertGreaterEqual(now - previous, minimum - 0.025)
                if attempt == 6:
                    self.assertLess(now - previous, 1.4)
            with sock:
                req = recv_frame(sock, 4)
                self.assertEqual(req[:4], b"VW\x02\x07")
                self.oracle_reply(sock, req, payload=catalog)
                watch = recv_frame(sock, 4)
                self.assertEqual(watch[:4], b"VW\x02\x09")
                if attempt == 6:
                    break
                if attempt == 5:
                    time.sleep(1.15)
                    self.oracle_reply(sock, watch, payload=b"VW\x02\x0a" + u64(1))
                    watch = recv_frame(sock, 4)
                    self.assertEqual(watch[:4], b"VW\x02\x09")
                previous = time.monotonic()
                if attempt % 2 == 0 or attempt == 5:
                    self.oracle_reply(sock, watch, status=4)
                    assert_socket_closed(self, sock)
                # Odd attempts close before a watch response.
        self.assertIsNone(proc.poll())

    def test_binary_correlation_and_stale_incarnation(self):
        proc = subprocess.Popen([str(BIN / "cluster-example"), "host-services", "oracle-node", "127.0.0.1:0", "echo,analyze"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        import select
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        ready = proc.stdout.readline()
        self.assertTrue(ready.startswith(b"ready:"), ready)
        port = int(ready.split(b":", 1)[1])
        sock = connect(port)
        self.addCleanup(sock.close)
        sock.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
        hello = recv_frame(sock, 4)
        self.assertEqual(hello[:4], b"VW\x02\x01")
        self.assertEqual(hello[20:], u16(11) + b"oracle-node")
        inc = hello[4:20]

        def request(kind, ident, name, generation, payload=b"", incarnation=inc, budget=10000):
            return frame(b"VW\x02" + bytes([kind]) + u64(ident) + incarnation +
                         u64(generation) + u64(budget) + u16(len(name)) + name + payload, 4)

        def response(ident, status, generation, payload=b""):
            return b"VW\x02\x05" + u64(ident) + bytes([status]) + u64(generation) + payload

        sock.sendall(request(3, 1, b"echo", 0))
        resolved = recv_frame(sock, 4)
        self.assertEqual(len(resolved), 21)
        generation = struct.unpack(">Q", resolved[13:21])[0]
        self.assertGreater(generation, 0)
        self.assertEqual(resolved, response(1, 0, generation))
        binary_data = bytes(range(256)) * 256
        obsolete = bytes([inc[0] ^ 1]) + inc[1:]
        # No wave delimiters: coalesced independent calls, arbitrary bytes,
        # maximum payload, stale reference and unregistered endpoint.
        sock.sendall(request(4, 2, b"echo", generation, binary_data) +
                     request(4, 3, b"echo", generation, b"stale", obsolete) +
                     request(3, 4, b"unregistered", 0))
        actual = {recv_frame(sock, 4) for _ in range(3)}
        self.assertEqual(actual, {response(2, 0, generation, binary_data),
                                  response(3, 3, 0), response(4, 2, 0)})
        # Independently decode the catalog: no production codec, and all
        # advertised generations must correspond to the actual registry.
        sock.sendall(request(7, 5, b"catalog", 0))
        catalog = recv_frame(sock, 4)
        self.assertEqual(catalog[:21], response(5, 0, 0))
        self.assertEqual(catalog[21:25], b"VW\x02\x08")
        revision, count = struct.unpack_from(">QH", catalog, 25)
        offset = 35
        entries = {}
        for _ in range(count):
            size = struct.unpack_from(">H", catalog, offset)[0]
            offset += 2
            name = catalog[offset:offset + size]
            offset += size
            gen = struct.unpack_from(">Q", catalog, offset)[0]
            offset += 8
            self.assertNotIn(name, entries)
            entries[name] = gen
        self.assertEqual(offset, len(catalog))
        self.assertEqual(revision, 2)
        self.assertEqual(set(entries), {b"echo", b"analyze"})
        self.assertEqual(entries[b"echo"], generation)
        self.assertEqual(set(entries.values()), set(range(1, 3)))
        sock.sendall(request(7, 6, b"catalog", 0, incarnation=obsolete))
        self.assertEqual(recv_frame(sock, 4), response(6, 3, 0))
        # Revision watches use a separate control lane, not an RPC worker.
        # A watch from an older revision returns the current full catalog.
        sock.sendall(request(9, 7, b"catalog", 0, u64(revision - 1) + struct.pack(">I", 1000)))
        self.assertEqual(recv_frame(sock, 4), response(7, 0, 0, catalog[21:]))
        # The equal-revision wait must not delay a subsequent call.
        sock.settimeout(5)
        sock.sendall(request(9, 8, b"catalog", 0, u64(revision) + struct.pack(">I", 2000)) +
                     request(4, 9, b"echo", generation, b"during-watch"))
        self.assertEqual(recv_frame(sock, 4), response(9, 0, generation, b"during-watch"))
        self.assertEqual(recv_frame(sock, 4), response(8, 0, 0, b"VW\x02\x0a" + u64(revision)))
        # A duplicate request id is a protocol violation, not re-execution.
        sock.sendall(request(4, 9, b"echo", generation, b"duplicate"))
        assert_socket_closed(self, sock)

    def test_direct_service_without_catalog_and_partial_frame_isolation(self):
        proc = subprocess.Popen([str(BIN / "stateless-service"), "oracle-node", "127.0.0.1:0"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, proc)
        import select
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        port = int(proc.stdout.readline().split(b":", 1)[1])

        def session():
            sock = connect(port)
            self.addCleanup(sock.close)
            sock.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
            hello = recv_frame(sock, 4)
            self.assertEqual(hello[:4], b"VW\x02\x01")
            self.assertEqual(hello[20:], u16(11) + b"oracle-node")
            return sock, hello[4:20]

        def request(kind, ident, inc, name, generation=0, payload=b"", budget=10000):
            return frame(b"VW\x02" + bytes([kind]) + u64(ident) + inc + u64(generation) + u64(budget) + u16(len(name)) + name + payload, 4)

        def response(ident, status, generation=0, payload=b""):
            return b"VW\x02\x05" + u64(ident) + bytes([status]) + u64(generation) + payload

        healthy, inc = session()
        # Disabled disclosure is a rejection, not an authoritative empty view.
        healthy.sendall(request(7, 1, inc, b"catalog") +
                        request(9, 2, inc, b"catalog", payload=u64(0) + struct.pack(">I", 1000)))
        self.assertEqual({recv_frame(healthy, 4), recv_frame(healthy, 4)},
                         {response(1, 2), response(2, 2)})
        healthy.sendall(request(3, 3, inc, b"analyze"))
        reply = recv_frame(healthy, 4)
        gen = int.from_bytes(reply[13:21], "big")
        self.assertGreater(gen, 0)
        self.assertEqual(reply, response(3, 0, gen))

        # End one session midway through a call frame. A partial request
        # cannot be executed and the other session remains available.
        broken, broken_inc = session()
        self.assertEqual(broken_inc, inc)
        partial = request(4, 1, inc, b"analyze", gen, b"truncated")
        broken.sendall(partial[:-3])
        broken.shutdown(socket.SHUT_WR)
        assert_socket_closed(self, broken)
        healthy.sendall(request(4, 4, inc, b"analyze", gen, b"a\x00b"))
        self.assertEqual(recv_frame(healthy, 4), response(4, 0, gen, b"bytes=3 sum=195 zeros=1"))


class ProjectionFixture(EchoFixture):
    def start_projection(self, host_args):
        import select
        self.cookie = secrets.token_hex(16)
        self.epmd = socket.socket()
        self.addCleanup(self.epmd.close)
        self.epmd.bind(("127.0.0.1", 0))
        self.epmd.listen()
        self.epmd.settimeout(5)
        env = {**os.environ, "SHUNT_COOKIE": self.cookie,
               "ERL_EPMD_PORT": str(self.epmd.getsockname()[1])}
        self.proc = subprocess.Popen([str(BIN / "federated-worker"), *host_args,
                                      "shunt_echo", "127.0.0.1"], env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        self.addCleanup(stop, self.proc)
        self.addCleanup(self.proc.stdin.close)
        self.registration, _ = self.epmd.accept()
        self.addCleanup(self.registration.close)
        self.registration.settimeout(3)
        packet = recv_frame(self.registration, 2)
        self.port = int.from_bytes(packet[1:3], "big")
        self.assertEqual(packet, b"x" + u16(self.port) + b"H\x00\x00\x06\x00\x06" + u16(10) + b"shunt_echo" + u16(0))
        self.registration.sendall(b"v\x00" + u32(CREATION))
        self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0])
        self.native_port = int(self.proc.stdout.readline().split(b":", 1)[1])
        self.assertEqual(self.proc.stdout.readline(), b"shunt:shunt_echo@127.0.0.1\n")


class FederatedRuntime(ProjectionFixture):
    """Independent pooled entities and exact references through two real listeners."""
    def setUp(self):
        self.start_projection(["federated", "127.0.0.1:0"])

    def test_committed_mutation_lost_reply_is_uncertain(self):
        import select
        # Relay the actual bytes of a one-shot client to a real worker host.
        # Withhold only the completed mutation response, not its execution.
        with socket.socket() as listener, connect(self.native_port) as target, connect(self.native_port) as observer:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(3)
            env = {**os.environ, "VASWEFT_RPC_CALL_MS": "1500"}
            proc = subprocess.Popen([str(BIN / "native-call"), "direct", "caller", "federated",
                                     f"127.0.0.1:{listener.getsockname()[1]}", "ledger", "put lost committed"],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(stop, proc)
            peer, _ = listener.accept()
            with peer:
                peer.settimeout(3)
                target.sendall(frame(recv_frame(peer, 4), 4))
                hello = recv_frame(target, 4)
                self.assertEqual(hello[:4], b"VW\x02\x01")
                peer.sendall(frame(hello, 4))
                inc = hello[4:20]
                target.sendall(frame(recv_frame(peer, 4), 4))
                resolution = recv_frame(target, 4)
                self.assertEqual(resolution[:13], b"VW\x02\x05" + u64(1) + b"\x00")
                gen = resolution[13:21]
                peer.sendall(frame(resolution, 4))
                call = recv_frame(peer, 4)
                self.assertEqual(call[:36] + call[44:], b"VW\x02\x04" + u64(2) + inc + gen + u16(6) + b"ledgerput lost committed")
                target.sendall(frame(call, 4))
                self.assertEqual(recv_frame(target, 4), b"VW\x02\x05" + u64(2) + b"\x00" + gen + b"stored")
                # A separate connection observes the real state change while
                # the original caller is still waiting without its response.
                observer.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
                self.assertEqual(recv_frame(observer, 4)[4:20], inc)
                observer.sendall(frame(b"VW\x02\x04" + u64(1) + inc + gen + u64(1000) + u16(6) + b"ledgerget lost", 4))
                self.assertEqual(recv_frame(observer, 4), b"VW\x02\x05" + u64(1) + b"\x00" + gen + b"committed")
                assert_socket_closed(self, peer)
            out, err = proc.communicate(timeout=3)
            self.assertEqual(proc.returncode, 0, err)
            self.assertEqual(out, b"unknown \n")
            self.assertFalse(select.select([listener], [], [], 0)[0], "mutation replay")

    def test_shared_state_exact_reference_and_projection_isolation(self):
        with self.handshake() as beam, connect(self.native_port) as native:
            native.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
            hello = recv_frame(native, 4)
            self.assertEqual(hello[20:], u16(9) + b"federated")
            inc = hello[4:20]
            def request(kind, ident, generation, data=b"", name=b"ledger", budget=10000):
                return frame(b"VW\x02" + bytes([kind]) + u64(ident) + inc + u64(generation) + u64(budget) + u16(len(name)) + name + data, 4)
            def native_reply(ident, generation, data):
                return b"VW\x02\x05" + u64(ident) + b"\x00" + u64(generation) + data
            def projected(verb, tag, *args):
                msg = tup(atom("vasweft"), atom(verb), pid(), binary(tag), *(binary(a) for a in args))
                beam.sendall(frame(reg("vasweft", msg), 4))
                return recv_frame(beam, 4)
            def projected_reply(tag, status, data=b""):
                return response(tup(atom("vasweft"), binary(tag), atom(status), binary(data)))
            native.sendall(request(3, 1, 0))
            found = recv_frame(native, 4)
            gen = int.from_bytes(found[13:21], "big")
            self.assertGreater(gen, 0)
            self.assertEqual(found, native_reply(1, gen, b""))
            ref = b"VW\x01\x06" + inc + u16(9) + b"federated" + u16(6) + b"ledger" + u64(gen)
            self.assertEqual(projected("resolve", b"a", b"ledger"), projected_reply(b"a", "resolved", ref))
            # Exercise opaque binary values (including invalid UTF-8) through
            # the same typed state, in both projection directions.
            projected_value = bytes(range(256)) * 16
            native_value = b"\x00\xff \n\x80native"
            self.assertEqual(projected("call", b"b", ref, b"put cross " + projected_value), projected_reply(b"b", "ok", b"stored"))
            native.sendall(request(4, 2, gen, b"get cross"))
            self.assertEqual(recv_frame(native, 4), native_reply(2, gen, projected_value))
            reader = subprocess.run([str(BIN / "native-call"), "call", "reader", "federated",
                                     f"127.0.0.1:{self.native_port}", "ledger", "get cross"],
                                    capture_output=True, timeout=8)
            self.assertEqual(reader.returncode, 0, reader.stderr)
            self.assertEqual(reader.stdout, b"ok " + projected_value + b"\n")
            native.sendall(request(4, 3, gen, b"put cross " + native_value))
            self.assertEqual(recv_frame(native, 4), native_reply(3, gen, b"stored"))
            self.assertEqual(projected("call", b"c", ref, b"get cross"), projected_reply(b"c", "ok", native_value))
            self.assertEqual(projected("call", b"oversize", ref, b"put cross " + projected_value + b"x"),
                             projected_reply(b"oversize", "application_error", b"invalid value"))
            stale = ref[:4] + bytes([ref[4] ^ 1]) + ref[5:]
            self.assertEqual(projected("call", b"d", stale, b"delete cross"), projected_reply(b"d", "stale"))
            self.assertEqual(projected("resolve", b"e", b"absent"), projected_reply(b"e", "rejected"))
            # Select a different pooled state using the same two protocols.
            native.sendall(request(3, 4, 0, name=b"staging"))
            sibling = recv_frame(native, 4)
            sibling_gen = int.from_bytes(sibling[13:21], "big")
            self.assertGreater(sibling_gen, 0)
            self.assertNotEqual(sibling_gen, gen)
            self.assertEqual(sibling, native_reply(4, sibling_gen, b""))
            sibling_ref = b"VW\x01\x06" + inc + u16(9) + b"federated" + u16(7) + b"staging" + u64(sibling_gen)
            self.assertEqual(projected("resolve", b"f", b"staging"), projected_reply(b"f", "resolved", sibling_ref))
            self.assertEqual(projected("call", b"g", sibling_ref, b"get cross"), projected_reply(b"g", "application_error", b"not found"))
            self.assertEqual(projected("call", b"h", sibling_ref, b"put cross sibling"), projected_reply(b"h", "ok", b"stored"))
            native.sendall(request(4, 5, sibling_gen, b"get cross", b"staging"))
            self.assertEqual(recv_frame(native, 4), native_reply(5, sibling_gen, b"sibling"))
            # A generation belonging to the other entity is not a valid binding.
            native.sendall(request(4, 6, sibling_gen, b"delete cross"))
            self.assertEqual(recv_frame(native, 4), b"VW\x02\x05" + u64(6) + b"\x03" + u64(0))
            self.registration.shutdown(socket.SHUT_WR)
            assert_socket_closed(self, beam)
            # The projection reports its failure only after its owned
            # listener/registration have closed. A parked listener is not
            # a retired projection, even if no acceptor remains.
            import select
            self.assertTrue(select.select([self.proc.stdout], [], [], 3)[0])
            self.assertTrue(self.proc.stdout.readline().startswith(b"shunt projection stopped"))
            with self.assertRaises(ConnectionRefusedError):
                with connect(self.port):
                    pass
            assert_socket_closed(self, self.registration)
            native.sendall(request(4, 7, gen, b"get cross"))
            self.assertEqual(recv_frame(native, 4), native_reply(7, gen, native_value))
            native.sendall(request(4, 8, sibling_gen, b"get cross", b"staging"))
            self.assertEqual(recv_frame(native, 4), native_reply(8, sibling_gen, b"sibling"))


class ControlledFederation(ProjectionFixture):
    def setUp(self):
        self.start_projection(["--control", "50", "federated", "127.0.0.1:0"])

    def command(self, text, *events):
        import select
        self.proc.stdin.write(text + b"\n")
        for expected in events:
            self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0], expected)
            self.assertEqual(self.proc.stdout.readline(), expected + b"\n")

    def native(self, sock, kind, ident, inc, generation=0, data=b"", name=b"ledger"):
        sock.sendall(frame(b"VW\x02" + bytes([kind]) + u64(ident) + inc + u64(generation) + u64(5000) + u16(len(name)) + name + data, 4))
        return recv_frame(sock, 4)

    def projected(self, beam, verb, tag, *args):
        beam.sendall(frame(reg("vasweft", tup(atom("vasweft"), atom(verb), pid(), binary(tag), *(binary(a) for a in args))), 4))
        return recv_frame(beam, 4)

    def outcome(self, tag, status, data=b""):
        return response(tup(atom("vasweft"), binary(tag), atom(status), binary(data)))

    def endpoints(self, native, beam):
        native.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
        hello = recv_frame(native, 4)
        self.assertEqual(hello[20:], u16(9) + b"federated")
        inc = hello[4:20]
        found = self.native(native, 3, 1, inc)
        gen = int.from_bytes(found[13:21], "big")
        self.assertGreater(gen, 0)
        self.assertEqual(found, b"VW\x02\x05" + u64(1) + b"\x00" + u64(gen))
        ref = b"VW\x01\x06" + inc + u16(9) + b"federated" + u16(6) + b"ledger" + u64(gen)
        self.assertEqual(self.projected(beam, "resolve", b"r", b"ledger"), self.outcome(b"r", "resolved", ref))
        return inc, gen, ref

    def refused_listener(self, port):
        with self.assertRaises(ConnectionRefusedError):
            with connect(port):
                pass

    def wait_status(self, native, shunt, ended, last):
        # The observer executes after descriptor cleanup; EOF can precede
        # its bounded update. Observe the actual count instead of sleeping
        # for an assumed callback order or racing the status command.
        import select
        expected = f"native:{native} shunt:{shunt} native-ended:{ended} native-last:{last}\n".encode()
        until = time.monotonic() + 3
        while time.monotonic() < until:
            self.proc.stdin.write(b"status\n")
            self.assertTrue(select.select([self.proc.stdout], [], [], max(0, until - time.monotonic()))[0])
            observed = self.proc.stdout.readline()
            if observed == expected:
                return
            self.assertTrue(observed.startswith(b"native:"), observed)
            time.sleep(0.01)
        self.fail(f"expected {expected!r}, observed {observed!r}")

    def test_status_distinguishes_session_retirement_and_registration_loss(self):
        self.wait_status("running", "running", 0, "none")
        with self.handshake() as beam, connect(self.native_port) as native:
            inc, gen, ref = self.endpoints(native, beam)
            self.assertEqual(self.projected(beam, "call", b"a", ref, b"put owner retained"), self.outcome(b"a", "ok", b"stored"))
            # A malformed hello is refused before request lanes are created.
            with connect(self.native_port) as bad:
                bad.sendall(frame(b"NO" + bytes(30), 4))
                assert_socket_closed(self, bad)
            self.wait_status("running", "running", 1, "handshake-protocol")
            # A distinct established stream sends a malformed native request.
            with connect(self.native_port) as bad:
                bad.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
                self.assertEqual(recv_frame(bad, 4)[4:20], inc)
                bad.sendall(frame(b"NO" + bytes(50), 4))
                assert_socket_closed(self, bad)
            self.wait_status("running", "running", 2, "read-protocol")
            # Lose real EPMD registration, not a distribution peer or an
            # explicit stop command. Retain the cause across repeated stop.
            self.registration.shutdown(socket.SHUT_WR)
            assert_socket_closed(self, beam)
            import select
            self.assertTrue(select.select([self.proc.stdout], [], [], 3)[0])
            self.assertEqual(self.proc.stdout.readline(), b"shunt projection stopped: registration-lost\n")
            self.refused_listener(self.port)
            self.wait_status("running", "registration-lost", 2, "read-protocol")
            self.assertEqual(self.native(native, 4, 2, inc, gen, b"get owner"), b"VW\x02\x05" + u64(2) + b"\x00" + u64(gen) + b"retained")
            self.command(b"stop-shunt", b"shunt-stopped")
            self.wait_status("running", "registration-lost", 2, "read-protocol")
            self.command(b"stop-native", b"native-stopped")
            assert_socket_closed(self, native)
            self.refused_listener(self.native_port)
            self.wait_status("stopped", "registration-lost", 3, "cancelled")
            self.command(b"stop", b"shunt-stopped", b"native-stopped", b"stopped")
            self.assertEqual(self.proc.wait(timeout=5), 0)

    def test_owner_replaces_and_retires_pooled_generations_across_projections(self):
        with self.handshake() as beam, connect(self.native_port) as native:
            inc, gen, ref = self.endpoints(native, beam)
            def reply(ident, status, generation=0, data=b""):
                return b"VW\x02\x05" + u64(ident) + bytes([status]) + u64(generation) + data
            self.assertEqual(self.projected(beam, "call", b"old", ref, b"put key old"), self.outcome(b"old", "ok", b"stored"))
            found = self.native(native, 3, 2, inc, name=b"staging")
            sibling = int.from_bytes(found[13:21], "big")
            self.assertGreater(sibling, 0)
            self.assertEqual(found, reply(2, 0, sibling))
            sibling_ref = b"VW\x01\x06" + inc + u16(9) + b"federated" + u16(7) + b"staging" + u64(sibling)
            self.assertEqual(self.projected(beam, "resolve", b"s", b"staging"), self.outcome(b"s", "resolved", sibling_ref))
            self.assertEqual(self.native(native, 4, 3, inc, sibling, b"put key sibling", name=b"staging"), reply(3, 0, sibling, b"stored"))
            self.command(b"replace-ledger", b"replace-ledger:done")
            self.assertEqual(self.projected(beam, "call", b"stale", ref, b"delete key"), self.outcome(b"stale", "stale"))
            self.assertEqual(self.native(native, 4, 4, inc, gen, b"delete key"), reply(4, 3))
            found = self.native(native, 3, 5, inc)
            fresh = int.from_bytes(found[13:21], "big")
            self.assertGreater(fresh, gen)
            self.assertEqual(found, reply(5, 0, fresh))
            fresh_ref = ref[:-8] + u64(fresh)
            self.assertEqual(self.projected(beam, "resolve", b"fresh", b"ledger"), self.outcome(b"fresh", "resolved", fresh_ref))
            self.assertEqual(self.projected(beam, "call", b"empty", fresh_ref, b"get key"), self.outcome(b"empty", "application_error", b"not found"))
            self.assertEqual(self.native(native, 4, 6, inc, fresh, b"put key fresh"), reply(6, 0, fresh, b"stored"))
            self.assertEqual(self.projected(beam, "call", b"sibling", sibling_ref, b"get key"), self.outcome(b"sibling", "ok", b"sibling"))
            self.command(b"retire-staging", b"retire-staging:done")
            self.command(b"retire-staging", b"retire-staging:done")
            self.assertEqual(self.native(native, 3, 7, inc, name=b"staging"), reply(7, 2))
            self.assertEqual(self.projected(beam, "call", b"retired", sibling_ref, b"get key"), self.outcome(b"retired", "stale"))
            self.command(b"replace-staging", b"replace-staging:done")
            found = self.native(native, 3, 8, inc, name=b"staging")
            newer = int.from_bytes(found[13:21], "big")
            self.assertGreater(newer, fresh)
            self.assertEqual(found, reply(8, 0, newer))
            self.assertEqual(self.native(native, 4, 9, inc, newer, b"get key", name=b"staging"), reply(9, 1, newer, b"not found"))
            self.assertEqual(self.projected(beam, "call", b"retained", fresh_ref, b"get key"), self.outcome(b"retained", "ok", b"fresh"))
            self.command(b"quiesce", b"quiescing", b"drained")
            self.command(b"replace-ledger", b"workers-closed")
            self.command(b"replace-staging", b"workers-closed")
            self.assertEqual(self.native(native, 3, 10, inc), reply(10, 2))
            self.assertEqual(self.projected(beam, "call", b"closed", fresh_ref, b"get key"), self.outcome(b"closed", "rejected"))
            self.command(b"stop", b"shunt-stopped", b"native-stopped", b"stopped")
            assert_socket_closed(self, native)
            assert_socket_closed(self, beam)
            self.assertEqual(self.proc.wait(timeout=5), 0)

    def test_stop_native_preserves_shunt_state_and_then_quiesces(self):
        with self.handshake() as beam, connect(self.native_port) as native:
            inc, gen, ref = self.endpoints(native, beam)
            self.assertEqual(self.native(native, 4, 2, inc, gen, b"put owner retained"), b"VW\x02\x05" + u64(2) + b"\x00" + u64(gen) + b"stored")
            self.command(b"stop-native", b"native-stopped")
            assert_socket_closed(self, native)
            self.refused_listener(self.native_port)
            self.assertEqual(self.projected(beam, "call", b"a", ref, b"get owner"), self.outcome(b"a", "ok", b"retained"))
            self.command(b"quiesce", b"quiescing", b"drained")
            self.assertEqual(self.projected(beam, "resolve", b"b", b"ledger"), self.outcome(b"b", "rejected"))
            self.assertEqual(self.projected(beam, "call", b"c", ref, b"delete owner"), self.outcome(b"c", "rejected"))
            self.command(b"stop", b"shunt-stopped", b"native-stopped", b"stopped")
            assert_socket_closed(self, beam)
            assert_socket_closed(self, self.registration)
            self.refused_listener(self.port)
            self.assertEqual(self.proc.wait(timeout=5), 0)

    def test_stop_shunt_preserves_native_state_and_then_quiesces(self):
        with self.handshake() as beam, connect(self.native_port) as native:
            inc, gen, ref = self.endpoints(native, beam)
            self.assertEqual(self.projected(beam, "call", b"a", ref, b"put owner retained"), self.outcome(b"a", "ok", b"stored"))
            self.command(b"stop-shunt", b"shunt-stopped")
            assert_socket_closed(self, beam)
            assert_socket_closed(self, self.registration)
            self.refused_listener(self.port)
            self.assertEqual(self.native(native, 4, 2, inc, gen, b"get owner"), b"VW\x02\x05" + u64(2) + b"\x00" + u64(gen) + b"retained")
            self.command(b"quiesce", b"quiescing", b"drained")
            self.assertEqual(self.native(native, 3, 3, inc), b"VW\x02\x05" + u64(3) + b"\x02" + u64(0))
            self.assertEqual(self.native(native, 4, 4, inc, gen, b"delete owner"), b"VW\x02\x05" + u64(4) + b"\x02" + u64(0))
            self.command(b"stop", b"shunt-stopped", b"native-stopped", b"stopped")
            assert_socket_closed(self, native)
            self.refused_listener(self.native_port)
            self.assertEqual(self.proc.wait(timeout=5), 0)

    def test_shared_quiescence_rejects_both_projections_without_retiring_streams(self):
        with self.handshake() as beam, connect(self.native_port) as native:
            inc, gen, ref = self.endpoints(native, beam)
            self.command(b"quiesce", b"quiescing", b"drained")
            self.assertEqual(self.native(native, 3, 2, inc), b"VW\x02\x05" + u64(2) + b"\x02" + u64(0))
            self.assertEqual(self.native(native, 4, 3, inc, gen, b"put denied native"), b"VW\x02\x05" + u64(3) + b"\x02" + u64(0))
            self.assertEqual(self.projected(beam, "resolve", b"a", b"ledger"), self.outcome(b"a", "rejected"))
            self.assertEqual(self.projected(beam, "call", b"b", ref, b"put denied beam"), self.outcome(b"b", "rejected"))
            self.command(b"stop", b"shunt-stopped", b"native-stopped", b"stopped")
            assert_socket_closed(self, beam)
            assert_socket_closed(self, native)
            assert_socket_closed(self, self.registration)
            self.refused_listener(self.port)
            self.refused_listener(self.native_port)
            self.assertEqual(self.proc.wait(timeout=5), 0)


class RequiredFederation(ProjectionFixture):
    def setUp(self):
        self.start_projection(["--require-shunt", "federated", "127.0.0.1:0"])

    def test_required_registration_loss_quiesces_and_joins_native_without_stdin(self):
        with self.handshake() as beam, connect(self.native_port) as native:
            native.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
            inc = recv_frame(native, 4)[4:20]
            native.sendall(frame(b"VW\x02\x03" + u64(1) + inc + u64(0) + u64(5000) + u16(6) + b"ledger", 4))
            found = recv_frame(native, 4)
            generation = int.from_bytes(found[13:21], "big")
            self.assertGreater(generation, 0)
            self.assertEqual(found, b"VW\x02\x05" + u64(1) + b"\x00" + u64(generation))
            # No local command or EOF selects stop: actual registration loss
            # is the required projection failure. Keep the input pipe open.
            self.registration.close()
            assert_socket_closed(self, beam)
            assert_socket_closed(self, native)
            self.assertEqual(self.proc.wait(timeout=5), 1)
            self.assertIn(b"shunt projection stopped: registration-lost", self.proc.stdout.read())
            self.assertIn(b"required projection ended: native:running shunt:registration-lost", self.proc.stderr.read())
            for port in (self.port, self.native_port):
                with self.assertRaises(ConnectionRefusedError):
                    with connect(port):
                        pass


class FederationStartup(unittest.TestCase):
    def test_no_cookie_or_epmd_required_and_joined_eof_stop(self):
        import select
        env = {**os.environ, "ERL_EPMD_PORT": "invalid"}
        env.pop("SHUNT_COOKIE", None)
        proc = subprocess.Popen([str(BIN / "federated-worker"), "--control", "50", "federated", "127.0.0.1:0"],
                                env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        self.addCleanup(stop, proc)
        self.addCleanup(proc.stdin.close)
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        ready = proc.stdout.readline()
        self.assertTrue(ready.startswith(b"ready:"), ready)
        port = int(ready.split(b":", 1)[1])
        self.assertEqual(proc.stdout.readline(), b"shunt-disabled\n")
        with connect(port) as native:
            native.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
            inc = recv_frame(native, 4)[4:20]
            native.sendall(frame(b"VW\x02\x03" + u64(1) + inc + u64(0) + u64(5000) + u16(6) + b"ledger", 4))
            found = recv_frame(native, 4)
            gen = int.from_bytes(found[13:21], "big")
            self.assertGreater(gen, 0)
            self.assertEqual(found, b"VW\x02\x05" + u64(1) + b"\x00" + u64(gen))
            proc.stdin.close()
            for expected in (b"shunt-stopped\n", b"native-stopped\n", b"stopped\n"):
                self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                self.assertEqual(proc.stdout.readline(), expected)
            assert_socket_closed(self, native)
            self.assertEqual(proc.wait(timeout=5), 0)
            with self.assertRaises(ConnectionRefusedError):
                with connect(port):
                    pass


    def test_failed_selected_shunt_setup_never_activates_native(self):
        import select
        port = free_port()
        with socket.socket() as epmd:
            epmd.bind(("127.0.0.1", 0))
            epmd.listen()
            epmd.settimeout(5)
            env = {**os.environ, "SHUNT_COOKIE": secrets.token_hex(16),
                   "ERL_EPMD_PORT": str(epmd.getsockname()[1])}
            proc = subprocess.Popen([str(BIN / "federated-worker"), "federated", f"127.0.0.1:{port}", "shunt_echo", "127.0.0.1"],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(stop, proc)
            registration, _ = epmd.accept()
            with registration, connect(port) as native:
                registration.settimeout(3)
                self.assertEqual(recv_frame(registration, 2)[0], 120)
                native.sendall(frame(b"VW\x02\x01" + bytes(range(16)) + u16(6) + b"oracle", 4))
                # Neither selected listener is activated until setup of both
                # is successful; this connected native peer has sent hello.
                self.assertFalse(select.select([native, proc.stdout], [], [], 0.15)[0])
                registration.sendall(b"v\x01")
                out, err = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 1, (out, err))
                self.assertNotIn(b"ready:", out)
                assert_socket_closed(self, native)
                assert_socket_closed(self, registration)
            with self.assertRaises(ConnectionRefusedError):
                with connect(port):
                    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
