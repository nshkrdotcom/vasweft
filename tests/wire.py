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
def pid(n=42, node=REMOTE, creation=REMOTE_CREATION):
    return b"X" + atom(node) + u32(n) + u32(0) + u32(creation)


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


class Wire(unittest.TestCase):
    def setUp(self):
        self.cookie = secrets.token_hex(16)
        self.epmd = socket.socket()
        self.addCleanup(self.epmd.close)
        self.epmd.bind(("127.0.0.1", 0))
        self.epmd.listen()
        self.epmd.settimeout(5)
        env = {**os.environ, "SHUNT_COOKIE": self.cookie,
               "ERL_EPMD_PORT": str(self.epmd.getsockname()[1]),
               "SHUNT_HANDSHAKE_MS": "1500", "SHUNT_RECEIVE_MS": "2000"}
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

    def test_epmd_socket_closed_on_termination(self):
        with self.handshake() as sock:
            self.proc.terminate()
            self.proc.wait(timeout=3)
            self.assertEqual(sock.recv(1), b"")
            self.assertEqual(self.registration.recv(1), b"")


class NativePeer(unittest.TestCase):
    def test_blood_to_blood(self):
        port = free_port()
        listener = subprocess.Popen([str(BIN / "peer"), "listen", str(port)],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(stop, listener)
        # Wait for actual readiness without consuming the single accepted connection.
        import select
        self.assertTrue(select.select([listener.stdout], [], [], 5)[0])
        self.assertIn(b"ready", listener.stdout.readline())
        client = subprocess.run([str(BIN / "peer"), "ping", str(port), "vasweft-native"],
                                capture_output=True, timeout=5)
        self.assertEqual(client.returncode, 0, client.stderr)
        self.assertIn(b"pong: vasweft-native", client.stdout)
        self.assertEqual(listener.wait(timeout=5), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
