#!/usr/bin/env python3
"""Opt-in real OTP/Elixir acceptance. Does not start or kill an existing EPMD.
Requires installed epmd and Elixir (target OTP 29). Builds are separate.
"""
import os
from pathlib import Path
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time

import wire  # Independent socket helpers, never imports Blood implementation.

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("VASWEFT_BIN_DIR", ROOT / "build"))


def wait_for_epmd(port, process):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("private EPMD exited")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError("private EPMD did not start")


def start(args, env, label, processes, control=False):
    proc = subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.PIPE if control else None, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    processes.append(proc)
    lines = queue.Queue()
    def drain():
        try:
            for line in proc.stdout:
                print(f"[{label}] {line.rstrip()}", flush=True)
                lines.put(line.rstrip())
        finally:
            lines.put(None)
    threading.Thread(target=drain, daemon=True).start()
    return proc, lines


def expect(lines, marker, timeout):
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"waiting for {marker}")
        try:
            line = lines.get(timeout=remaining)
        except queue.Empty as exc:
            raise TimeoutError(f"waiting for {marker}") from exc
        if line is None:
            raise RuntimeError(f"process closed before {marker}")
        if marker in line:
            return line


def probe_registration_loss(port, epmd, env, cookie, host, processes):
    """Real EPMD; independent distribution peer deliberately stays connected.

    OTP's own EPMD recovery/disconnect behavior cannot explain the probe's
    termination. Withhold the second reply and use a long probe deadline.
    """
    alive = "vasweft_hold_" + secrets.token_hex(4)
    native_alive = "vasweft_native_" + secrets.token_hex(4)
    target = f"{alive}@{host}".encode()
    native = f"{native_alive}@{host}".encode()
    text = "registration-loss"
    with socket.socket() as listener, socket.create_connection((host, port), timeout=5) as registration:
        listener.bind((host, 0))
        listener.listen()
        listener.settimeout(5)
        name = alive.encode()
        packet = (b"x" + wire.u16(listener.getsockname()[1]) + b"H\x00\x00\x06\x00\x06"
                  + wire.u16(len(name)) + name + wire.u16(0))
        registration.sendall(wire.frame(packet, 2))
        status = wire.exact(registration, 2)
        if status not in (b"v\x00", b"y\x00"):
            raise RuntimeError("private EPMD rejected held peer")
        creation = int.from_bytes(wire.exact(registration, 4 if status[0] == 118 else 2), "big")
        client_env = {**env, "SHUNT_PROBE_MODE": "echo", "SHUNT_PROBE_COUNT": "2", "SHUNT_PROBE_MS": "30000"}
        client, lines = start([str(BIN / "probe"), native_alive, alive, "echo", text], client_env, "blood-probe-loss", processes)
        sock, _ = listener.accept()
        with sock:
            sock.settimeout(5)
            initial = wire.recv_frame(sock, 2)
            if len(initial) != 15 + len(native) or initial[:9] != b"N" + wire.u64(wire.FLAGS) or initial[13:] != wire.u16(len(native)) + native:
                raise RuntimeError("unexpected held-peer name packet")
            native_creation = int.from_bytes(initial[9:13], "big")
            challenge = secrets.randbits(32)
            challenge_packet = b"N" + wire.u64(wire.FLAGS) + wire.u32(challenge) + wire.u32(creation) + wire.u16(len(target)) + target
            sock.sendall(wire.frame(b"sok", 2) + wire.frame(challenge_packet, 2))
            reply = wire.recv_frame(sock, 2)
            if len(reply) != 21 or reply[:1] != b"r" or not secrets.compare_digest(reply[5:], wire.cookie_digest(cookie, challenge)):
                raise RuntimeError("held-peer authentication failed")
            ours = int.from_bytes(reply[1:5], "big")
            sock.sendall(wire.frame(b"a" + wire.cookie_digest(cookie, ours), 2))
            for request_id in (1, 2):
                sender = wire.pid(request_id, native, native_creation)
                request = wire.reg("echo", wire.tup(wire.atom("shunt"), wire.atom("echo"), sender, wire.binary(text.encode())), sender)
                if wire.recv_frame(sock, 4) != request:
                    raise RuntimeError("unexpected held-peer request")
                if request_id == 1:
                    response = wire.response(wire.tup(wire.atom("shunt"), wire.atom("echo_reply"), wire.binary(text.encode())), sender)
                    sock.sendall(wire.frame(response, 4))
            expect(lines, f"echo: {text}", 5)
            if client.poll() is not None:
                raise RuntimeError("probe exited before actual EPMD loss")
            epmd.terminate()  # only the private daemon owned by this harness
            epmd.wait(timeout=5)
            if client.wait(timeout=5) <= 0:
                raise RuntimeError("native probe did not fail cleanly on EPMD loss")
            # Keep the peer socket open; only the native client can close it.
            try:
                if sock.recv(1) != b"":
                    raise RuntimeError("probe sent data after registration loss")
            except ConnectionResetError:
                pass
            # Wait for stdout drainer completion, so a second success line
            # cannot escape detection just because it was still queued.
            while True:
                line = lines.get(timeout=5)
                if line is None:
                    break
                if line == f"echo: {text}":
                    raise RuntimeError("probe reported a second success without a reply")
    print("PASS: native probe exits on actual EPMD loss while independent peer withholds reply")


def main():
    for name in ("epmd", "elixir"):
        if not shutil.which(name):
            print(f"SKIP: {name} missing; run on the OTP 29 machine", file=sys.stderr)
            return 77
    if not all((BIN / name).is_file() for name in ("echo", "probe", "federated-worker", "native-call")):
        print("Run scripts/build.sh first", file=sys.stderr)
        return 2
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cookie = secrets.token_hex(24)
    alive = "vasweft_" + secrets.token_hex(4)
    host = "127.0.0.1"
    env = {**os.environ, "ERL_EPMD_PORT": str(port), "ERL_EPMD_ADDRESS": host,
           "SHUNT_COOKIE": cookie, "SHUNT_TARGET": f"{alive}@{host}",
           "SHUNT_EXPECT_DOWN": "1", "SHUNT_HANDSHAKE_MS": "5000",
           "SHUNT_RECEIVE_MS": "120000"}
    procs = []
    try:
        epmd, _ = start(["epmd", "-port", str(port), "-address", host], env, "epmd", procs)
        wait_for_epmd(port, epmd)
        echo, lines = start([str(BIN / "echo"), alive, host], env, "blood", procs)
        expect(lines, "listening:", 5)
        probes = []
        for i in range(2):
            probe, lines = start(["elixir", "--name", f"probe_{secrets.token_hex(3)}@{host}",
                                  "--cookie", cookie, str(ROOT / "tests/live.exs")], env, f"otp{i+1}", procs)
            expect(lines, "OTP bounded broad term OK", 25)
            expect(lines, "VASWEFT_WAITING_FOR_DOWN", 25)
            probes.append((probe, lines))
        if any(probe.poll() is not None for probe, _ in probes):
            raise RuntimeError("a probe exited before the second completed")
        echo.terminate()
        echo.wait(timeout=5)
        for probe, lines in probes:
            expect(lines, "OTP nodedown OK", 15)
            if probe.wait(timeout=5) != 0:
                raise RuntimeError("OTP probe exited unsuccessfully")
        print("PASS: two concurrent stock OTP peers, hidden-node ping, echo, broad term, and nodedown")
        # Reverse direction: stock OTP is now the acceptor and service endpoint.
        # Preserve one-shot coverage as well as the new persistent batch path.
        for count in (1, 3):
            target_alive = "vasweft_service_" + secrets.token_hex(4)
            native_alive = "vasweft_native_" + secrets.token_hex(4)
            text = "outbound-vasweft-λ"
            outbound_env = {**env, "SHUNT_OUTBOUND_NODE": f"{native_alive}@{host}",
                            "SHUNT_OUTBOUND_TEXT": text, "SHUNT_PROBE_MS": "10000",
                            "SHUNT_PROBE_COUNT": str(count), "SHUNT_PROBE_MODE": "echo"}
            service, service_lines = start(["elixir", "--name", f"{target_alive}@{host}",
                "--cookie", cookie, str(ROOT / "tests/live_outbound.exs")], outbound_env, "otp-service", procs)
            expect(service_lines, "VASWEFT_OUTBOUND_READY", 25)
            client, client_lines = start([str(BIN / "probe"), native_alive, target_alive,
                "vasweft_probe", text], outbound_env, "blood-client", procs)
            for _ in range(count):
                expect(client_lines, f"echo: {text}", 15)
            if client.wait(timeout=5) != 0:
                raise RuntimeError("outbound Blood client failed")
            expect(service_lines, f"OTP outbound {count} distinct PID(s) OK", 15)
            expect(service_lines, "OTP outbound nodedown OK", 15)
            if service.wait(timeout=5) != 0:
                raise RuntimeError("OTP outbound service failed")
            print(f"PASS: Blood-initiated EPMD lookup, hidden connection, {count} correlated echo(es), and nodedown")
        # A real native client talks to the existing native application using
        # the second, bare-atom protocol and the same Shunt outbound envelope.
        # OTP's ordinary mailbox cannot see REG_SEND's control sender, so this
        # particular application convention is not an OTP mailbox protocol.
        info_alive = "vasweft_info_" + secrets.token_hex(4)
        info_echo, info_lines = start([str(BIN / "echo"), info_alive, host], env, "blood-info", procs)
        expect(info_lines, "listening:", 5)
        for mode, destination, extra, marker in (
            ("describe", "vasweft_info", [], "describe: vasweft native 1"),
            ("echo", "echo", ["native-reuse"], "echo: native-reuse"),
        ):
            native_alive = "vasweft_native_" + secrets.token_hex(4)
            native_env = {**env, "SHUNT_PROBE_MODE": mode, "SHUNT_PROBE_COUNT": "3", "SHUNT_PROBE_MS": "10000"}
            client, client_lines = start([str(BIN / "probe"), native_alive, info_alive,
                destination, *extra], native_env, f"blood-{mode}", procs)
            for _ in range(3):
                expect(client_lines, marker, 10)
            if client.wait(timeout=5) != 0:
                raise RuntimeError(f"native {mode} client failed")
            if info_echo.poll() is not None:
                raise RuntimeError("native handler listener exited during probe")
        info_echo.terminate()
        info_echo.wait(timeout=5)
        print("PASS: native Shunt client/acceptor, three description and three echo exchanges")
        # Both projections select the same two independent pooled states in one Blood node.
        federated_alive = "vasweft_fed_" + secrets.token_hex(4)
        fed, fed_lines = start([str(BIN / "federated-worker"), "--control", "50", "federated", "127.0.0.1:0",
                                federated_alive, host], env, "blood-federation", procs, control=True)
        ready = expect(fed_lines, "ready:", 8)
        expect(fed_lines, "shunt:", 5)
        fed_env = {**env, "SHUNT_TARGET": f"{federated_alive}@{host}",
                   "VASWEFT_RUNTIME_BIN": str(BIN / "native-call"),
                   "VASWEFT_NATIVE_ADDRESS": "127.0.0.1:" + ready.split(":", 1)[1]}
        peer, peer_lines = start(["elixir", "--name", f"federated_probe_{secrets.token_hex(3)}@{host}",
                                  "--cookie", cookie, str(ROOT / "tests/live_federated.exs")], fed_env, "otp-federation", procs, control=True)
        expect(peer_lines, "independent pooled sibling OK", 25)
        fed.stdin.write("replace-ledger\n")
        fed.stdin.flush()
        expect(fed_lines, "replace-ledger:done", 5)
        peer.stdin.write("replaced\n")
        peer.stdin.flush()
        expect(peer_lines, "OTP replacement fenced old generation; fresh state and sibling OK", 15)
        fed.stdin.write("quiesce\n")
        fed.stdin.flush()
        expect(fed_lines, "quiescing", 5)
        expect(fed_lines, "drained", 5)
        peer.stdin.write("quiesced\n")
        peer.stdin.flush()
        expect(peer_lines, "OTP federation waiting for Shunt down", 10)
        fed.stdin.write("stop-shunt\n")
        fed.stdin.flush()
        expect(fed_lines, "shunt-stopped", 5)
        expect(peer_lines, "OTP federation nodedown; native admission still closed", 10)
        if peer.wait(timeout=5) != 0:
            raise RuntimeError("federated OTP consumer failed")
        fed.stdin.write("stop\n")
        fed.stdin.flush()
        expect(fed_lines, "native-stopped", 5)
        expect(fed_lines, "stopped", 5)
        if fed.wait(timeout=5) != 0:
            raise RuntimeError("federated host did not join")
        print("PASS: stock OTP and native callers share two independent pooled states; replacement, quiescence and independent Shunt teardown")
        # Finally verify the new lifetime policy against the actual daemon.
        # The earlier OTP clients already finished. The held independent
        # distribution peer below cannot mask registration-loss cancellation.
        loss_alive = "vasweft_loss_" + secrets.token_hex(4)
        loss_echo, loss_lines = start([str(BIN / "echo"), loss_alive, host], env, "blood-epmd-loss", procs)
        expect(loss_lines, "listening:", 5)
        # The helper kills the actual daemon only after a native probe is
        # authenticated and awaiting its second reply. Both native roles
        # must fail even though the independent peer socket stays open.
        probe_registration_loss(port, epmd, env, cookie, host, procs)
        if loss_echo.wait(timeout=5) <= 0:
            raise RuntimeError("native echo did not fail cleanly on EPMD loss")
        print("PASS: native listener exits on loss of its actual EPMD registration")
        return 0
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            if proc.stdin:
                proc.stdin.close()


if __name__ == "__main__":
    sys.exit(main())
