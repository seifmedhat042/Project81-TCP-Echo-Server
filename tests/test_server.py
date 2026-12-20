"""End-to-end tests for the Go TCP Echo Server.

Run after building the server binary:
    python tests/test_server.py
"""

import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER_BIN = ROOT / ("server.exe" if os.name == "nt" else "server")
TEST_PORT = 18081
RATE_TEST_PORT = 18082
CAPACITY_TEST_PORT = 18083


def start_server(port, timeout=2, max_clients=64, burst=64, refill=20.0):
    log_file = tempfile.NamedTemporaryFile(prefix="project81-server-", suffix=".log", delete=False)
    log_path = Path(log_file.name)
    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen(
        [str(SERVER_BIN), str(port), str(timeout), str(max_clients), str(burst), str(refill)],
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=creation_flags,
    )
    log_file.close()

    deadline = time.time() + 5
    ready_text = f"listening on 0.0.0.0:{port}"
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Server exited during startup. Log: {log_path.read_text(errors='replace')}")
        if ready_text in log_path.read_text(errors="replace"):
            return proc, log_path
        time.sleep(0.03)
    stop_server(proc)
    raise RuntimeError(f"Server did not become ready. Log: {log_path.read_text(errors='replace')}")


def stop_server(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(signal.SIGINT)
        proc.wait(timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        proc.kill()
        proc.wait(timeout=3)


def recv_exact(sock, length):
    result = bytearray()
    while len(result) < length:
        chunk = sock.recv(min(16384, length - len(result)))
        if not chunk:
            break
        result.extend(chunk)
    return bytes(result)


class TestGoTCPEchoServer(unittest.TestCase):
    server_proc = None
    server_log = None

    @classmethod
    def setUpClass(cls):
        if not SERVER_BIN.exists():
            raise FileNotFoundError(f"Go server binary not found at {SERVER_BIN}. Build it first.")
        cls.server_proc, cls.server_log = start_server(TEST_PORT)

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.server_proc)
        if cls.server_log and cls.server_log.exists():
            cls.server_log.unlink(missing_ok=True)

    def test_01_ascii_and_utf8_echo(self):
        payloads = [
            b"Systems Programming Project 81 - Echo Check!",
            "أهلاً بك في مشروع TCP Echo Server ✓ — UTF-8".encode("utf-8"),
        ]
        with socket.create_connection(("127.0.0.1", TEST_PORT), timeout=3) as sock:
            for payload in payloads:
                sock.sendall(payload)
                self.assertEqual(recv_exact(sock, len(payload)), payload)

    def test_02_fragmented_64kb_payload(self):
        payload = os.urandom(65536)
        with socket.create_connection(("127.0.0.1", TEST_PORT), timeout=3) as sock:
            for offset in range(0, len(payload), 137):
                sock.sendall(payload[offset : offset + 137])
            self.assertEqual(recv_exact(sock, len(payload)), payload)

    def test_03_concurrent_clients(self):
        client_count = 8
        results = [False] * client_count
        errors = [None] * client_count

        def worker(index):
            try:
                with socket.create_connection(("127.0.0.1", TEST_PORT), timeout=3) as sock:
                    payload = (f"concurrent-client-{index}-" * 128).encode("utf-8")
                    sock.sendall(payload)
                    results[index] = recv_exact(sock, len(payload)) == payload
            except Exception as exc:  # captured for a useful assertion message
                errors[index] = repr(exc)

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(client_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=6)

        self.assertTrue(all(not thread.is_alive() for thread in threads), "a client thread hung")
        self.assertTrue(all(results), f"concurrent echo failed: {errors}")

    def test_04_idle_timeout_closes_connection(self):
        with socket.create_connection(("127.0.0.1", TEST_PORT), timeout=4) as sock:
            time.sleep(2.4)
            sock.settimeout(2)
            self.assertEqual(sock.recv(1), b"")

    def test_05_half_close_still_receives_pending_echo(self):
        payload = b"half-close: client finished sending but still expects the echo"
        with socket.create_connection(("127.0.0.1", TEST_PORT), timeout=3) as sock:
            sock.sendall(payload)
            sock.shutdown(socket.SHUT_WR)
            self.assertEqual(recv_exact(sock, len(payload)), payload)
            self.assertEqual(sock.recv(1), b"")

    def test_06_invalid_cli_argument_is_rejected(self):
        result = subprocess.run([str(SERVER_BIN), "70000"], capture_output=True, text=True, timeout=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid port", result.stderr.lower())

    def test_07_per_ip_token_bucket_rejects_excess_connections(self):
        proc, log_path = start_server(RATE_TEST_PORT, timeout=3, max_clients=8, burst=2, refill=0.1)
        sockets = []
        try:
            first = socket.create_connection(("127.0.0.1", RATE_TEST_PORT), timeout=2)
            sockets.append(first)
            second = socket.create_connection(("127.0.0.1", RATE_TEST_PORT), timeout=2)
            sockets.append(second)
            third = socket.create_connection(("127.0.0.1", RATE_TEST_PORT), timeout=2)
            sockets.append(third)

            first.sendall(b"A")
            second.sendall(b"B")
            self.assertEqual(recv_exact(first, 1), b"A")
            self.assertEqual(recv_exact(second, 1), b"B")
            third.settimeout(1.5)
            self.assertEqual(third.recv(1), b"", "third connection should be closed by the rate limiter")
        finally:
            for sock in sockets:
                try:
                    sock.close()
                except OSError:
                    pass
            stop_server(proc)
            log_path.unlink(missing_ok=True)

    def test_08_max_active_client_limit(self):
        proc, log_path = start_server(CAPACITY_TEST_PORT, timeout=3, max_clients=1, burst=10, refill=10)
        sockets = []
        try:
            first = socket.create_connection(("127.0.0.1", CAPACITY_TEST_PORT), timeout=2)
            sockets.append(first)
            time.sleep(0.1)  # let the accept loop reserve its only client slot
            second = socket.create_connection(("127.0.0.1", CAPACITY_TEST_PORT), timeout=2)
            sockets.append(second)
            second.settimeout(1.5)
            self.assertEqual(second.recv(1), b"", "connection above max_clients should be rejected")
            first.sendall(b"still-active")
            self.assertEqual(recv_exact(first, len(b"still-active")), b"still-active")
        finally:
            for sock in sockets:
                try:
                    sock.close()
                except OSError:
                    pass
            stop_server(proc)
            log_path.unlink(missing_ok=True)

    def test_99_graceful_shutdown(self):
        stop_server(self.server_proc)
        self.assertEqual(self.server_proc.returncode, 0)
        output = self.server_log.read_text(errors="replace")
        self.assertIn("[SUMMARY]", output)
        self.assertIn("exited cleanly", output.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
