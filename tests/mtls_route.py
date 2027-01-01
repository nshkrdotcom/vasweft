#!/usr/bin/env python3
"""Opt-in external mTLS route experiment; not native TLS or a deployment installer.

Requires local socat with OpenSSL and the openssl CLI. Uses disposable loopback
listeners and a fresh test CA; does not change the OS trust store. All native
frames and process helpers come from the existing independent wire oracle.
"""
import os
from pathlib import Path
import select
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
import unittest

import wire


class MutualTlsRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for tool in ("socat", "openssl"):
            if not shutil.which(tool):
                raise RuntimeError(f"optional mTLS experiment requires {tool}")
        tmp = tempfile.TemporaryDirectory(prefix="vasweft-mtls-")
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=Vasweft disposable test CA", "-keyout", "ca.key", "-out", "ca.pem",
                    "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        for name, purpose in (("server", "serverAuth"), ("caller", "clientAuth"), ("other", "clientAuth")):
            cls.openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={name}.test",
                        "-keyout", f"{name}.key", "-out", f"{name}.csr")
            (cls.root / "leaf.ext").write_text(f"basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage={purpose}\nsubjectAltName=DNS:{name}.test\n")
            cls.openssl("x509", "-req", "-in", f"{name}.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
                        "-CAcreateserial", "-days", "1", "-extfile", "leaf.ext", "-out", f"{name}.pem")
        cls.openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=caller.test", "-keyout", "untrusted.key", "-out", "untrusted.pem",
                    "-addext", "subjectAltName=DNS:caller.test")

    @classmethod
    def openssl(cls, *args):
        subprocess.run(["openssl", *args], cwd=cls.root, check=True, capture_output=True, timeout=15)

    def bridge(self, left, right):
        # One accepted connection per process, not a new runtime or scheduler.
        proc = subprocess.Popen(["socat", "-d", "-d", left, right], cwd=self.root,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, bufsize=0)
        self.addCleanup(wire.stop, proc)
        log = b""
        until = time.monotonic() + 5
        while b"listening on " not in log:
            remaining = until - time.monotonic()
            self.assertGreater(remaining, 0, log)
            self.assertTrue(select.select([proc.stderr], [], [], remaining)[0], log)
            chunk = os.read(proc.stderr.fileno(), 4096)
            self.assertTrue(chunk, log)
            log += chunk
        return proc, log

    def finish_bridge(self, bridge):
        proc, prelude = bridge
        _, rest = proc.communicate(timeout=6)
        log = prelude + rest
        # Raw backend diagnostics are evidence; no key material is printed.
        print(log.decode(errors="replace"), end="", flush=True)
        return proc.returncode, log

    def server(self, backend):
        port = wire.free_port()
        tls = (f"OPENSSL-LISTEN:{port},bind=127.0.0.1,reuseaddr,cert=server.pem,key=server.key,"
               "cafile=ca.pem,verify=1,commonname=caller.test,min-version=TLS1.3,max-version=TLS1.3")
        return port, self.bridge(tls, f"TCP:127.0.0.1:{backend}")

    def client(self, target, expected="server.test"):
        port = wire.free_port()
        tls = (f"OPENSSL:127.0.0.1:{target},cert=caller.pem,key=caller.key,cafile=ca.pem,"
               f"verify=1,commonname={expected},min-version=TLS1.3,max-version=TLS1.3")
        return port, self.bridge(f"TCP-LISTEN:{port},bind=127.0.0.1,reuseaddr", tls)

    def host(self):
        proc = subprocess.Popen([str(wire.BIN / "stateless-service"), "target", "127.0.0.1:0", "1", "4", "1000"],
                                env=dict(os.environ, VASWEFT_RPC_EXPECTED_CALLER="caller"),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(wire.stop, proc)
        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
        ready = proc.stdout.readline()
        self.assertTrue(ready.startswith(b"ready:"), ready)
        return int(ready.split(b":", 1)[1])

    def native(self, port, caller="caller", mode="direct"):
        return subprocess.run([str(wire.BIN / "native-call"), mode, caller, "target", f"127.0.0.1:{port}", "echo", "protected"],
                              capture_output=True, timeout=12)

    def oracle_backend(self):
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        return listener

    def test_mutual_route_native_direct_and_session(self):
        backend = self.host()
        for mode in ("direct", "call"):
            with self.subTest(mode=mode):
                tls_port, server = self.server(backend)
                port, client = self.client(tls_port)
                result = self.native(port, mode=mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, b"ok protected\n")
                for bridge in (client, server):
                    rc, log = self.finish_bridge(bridge)
                    self.assertEqual(rc, 0, log)
                    self.assertIn(b"SSL proto version used: TLSv1.3", log)
                    self.assertIn(b"trusting certificate", log)

    def test_valid_certificate_wrong_native_claim(self):
        backend = self.host()
        tls_port, server = self.server(backend)
        port, client = self.client(tls_port)
        result = self.native(port, caller="other")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"rejected \n")
        _, client_log = self.finish_bridge(client)
        _, server_log = self.finish_bridge(server)
        # TLS was established and forwarded to the actual Blood listener.
        self.assertIn(b"starting data transfer loop", client_log)
        self.assertIn(b"starting data transfer loop", server_log)

    def test_wrong_missing_and_untrusted_client_certs_never_reach_backend(self):
        for identity in ("other", None, "untrusted"):
            with self.subTest(identity=identity):
                backend = self.oracle_backend()
                port, server = self.server(backend.getsockname()[1])
                ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(self.root / "ca.pem"))
                ctx.minimum_version = ssl.TLSVersion.TLSv1_3
                if identity:
                    ctx.load_cert_chain(self.root / f"{identity}.pem", self.root / f"{identity}.key")
                try:
                    with wire.connect(port) as sock:
                        with ctx.wrap_socket(sock, server_hostname="server.test") as stream:
                            stream.sendall(wire.frame(b"VW\x02\x01" + bytes(range(16)) + wire.u16(6) + b"caller", 4))
                            self.assertEqual(stream.recv(1), b"")
                except (ssl.SSLError, ConnectionResetError, BrokenPipeError):
                    pass
                rc, log = self.finish_bridge(server)
                self.assertNotEqual(rc, 0, log)
                # The certificate failure occurs before even opening the
                # backend connection; no claimed hello can bypass it.
                self.assertFalse(select.select([backend], [], [], 0)[0], log)
                self.assertNotIn(b"starting data transfer loop", log)
                backend.close()

    def test_wrong_server_certificate_name_sends_no_native_bytes(self):
        backend = self.oracle_backend()
        tls_port, server = self.server(backend.getsockname()[1])
        port, client = self.client(tls_port, expected="wrong.test")
        result = self.native(port)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"rejected \n")
        rc, log = self.finish_bridge(client)
        self.assertNotEqual(rc, 0, log)
        self.assertNotIn(b"starting data transfer loop", log)
        self.finish_bridge(server)
        # This backend checks the server name after TLS establishment. The
        # other side may already have opened TCP to the application; it must
        # never receive the native hello or any subsequent request bytes.
        if select.select([backend], [], [], 0)[0]:
            with backend.accept()[0] as stream:
                stream.settimeout(3)
                wire.assert_socket_closed(self, stream)
                print("Server-name refusal: backend TCP opened, zero native bytes", flush=True)
        else:
            print("Server-name refusal: no backend TCP opened", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
