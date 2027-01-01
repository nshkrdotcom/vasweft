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


def start(args, env, label, processes):
    proc = subprocess.Popen(args, cwd=ROOT, env=env, stdout=subprocess.PIPE,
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
            return


def main():
    for name in ("epmd", "elixir"):
        if not shutil.which(name):
            print(f"SKIP: {name} missing; run on the OTP 29 machine", file=sys.stderr)
            return 77
    if not all((BIN / name).is_file() for name in ("echo", "probe")):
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
        print("PASS: two concurrent stock OTP peers, hidden-node ping, echo, and nodedown")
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
        # Finally verify the new lifetime policy against the actual daemon.
        # No other distribution node is needed here; the earlier OTP clients
        # already finished, so their own EPMD behavior cannot mask the result.
        loss_alive = "vasweft_loss_" + secrets.token_hex(4)
        loss_echo, loss_lines = start([str(BIN / "echo"), loss_alive, host], env, "blood-epmd-loss", procs)
        expect(loss_lines, "listening:", 5)
        epmd.terminate()  # only the private child started by this harness
        epmd.wait(timeout=5)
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


if __name__ == "__main__":
    sys.exit(main())
