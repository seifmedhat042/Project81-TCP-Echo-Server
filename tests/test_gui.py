"""Integration tests for the local ECHO//PULSE dashboard bridge."""

import importlib.util
import http.client
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER_BIN = ROOT / ("server.exe" if os.name == "nt" else "server")
GUI_PATH = ROOT / "gui" / "tcp_client_gui.py"

spec = importlib.util.spec_from_file_location("project81_gui", GUI_PATH)
gui = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(gui)


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TestDashboardBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SERVER_BIN.exists():
            raise FileNotFoundError(f"Build the Go server first: {SERVER_BIN}")
        cls.tcp_port = free_port()
        cls.log_handle = tempfile.NamedTemporaryFile(prefix="project81-gui-server-", suffix=".log", delete=False)
        cls.log_path = Path(cls.log_handle.name)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        cls.server = subprocess.Popen(
            [str(SERVER_BIN), str(cls.tcp_port), "5", "64", "64", "20"],
            stdout=cls.log_handle,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        cls.log_handle.close()

        ready = f"listening on 0.0.0.0:{cls.tcp_port}"
        deadline = time.time() + 5
        while time.time() < deadline:
            if cls.server.poll() is not None:
                raise RuntimeError(cls.log_path.read_text(errors="replace"))
            if ready in cls.log_path.read_text(errors="replace"):
                break
            time.sleep(0.03)
        else:
            cls.server.terminate()
            raise RuntimeError("Go TCP server failed to start for GUI tests")

        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), gui.FrontendHandler)
        cls.http_thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.http_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.http.server_port}"

    @classmethod
    def tearDownClass(cls):
        gui.BRIDGE.disconnect()
        cls.http.shutdown()
        cls.http.server_close()
        if cls.server.poll() is None:
            if os.name == "nt":
                cls.server.send_signal(__import__("signal").CTRL_BREAK_EVENT)
            else:
                cls.server.send_signal(__import__("signal").SIGINT)
            try:
                cls.server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.server.kill()
                cls.server.wait(timeout=3)
        cls.log_path.unlink(missing_ok=True)

    def setUp(self):
        gui.BRIDGE.disconnect()

    def post_json(self, path, payload):
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_01_dashboard_serves_real_go_only_interface(self):
        with urllib.request.urlopen(self.base_url + "/", timeout=5) as response:
            html = response.read().decode("utf-8")
        self.assertIn("Concurrent Load Benchmark", html)
        self.assertIn("GO · GOROUTINES", html)
        self.assertNotIn("C Server (Winsock/POSIX)", html)
        self.assertIn("Expected Idle Timeout", html)

    def test_02_connect_send_status_and_disconnect(self):
        status, result = self.post_json("/api/connect", {"host": "127.0.0.1", "port": self.tcp_port})
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])

        status_payload, result_payload = self.post_json("/api/send", {"mode": "text", "text": "GUI bridge UTF-8 ✓"})
        self.assertEqual(status_payload, 200)
        self.assertTrue(result_payload["ok"])
        self.assertEqual(result_payload["bytes_sent"], result_payload["bytes_echoed"])

        with urllib.request.urlopen(self.base_url + "/api/status", timeout=5) as response:
            state = json.loads(response.read().decode("utf-8"))
        self.assertTrue(state["connected"])

        status, result = self.post_json("/api/disconnect", {})
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])

    def test_03_concurrency_benchmark_verifies_every_echo(self):
        status, result = self.post_json(
            "/api/benchmark",
            {"host": "127.0.0.1", "port": self.tcp_port, "clients": 6, "requests_per_client": 4, "payload_size": 8192},
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["integrity_ok"])
        self.assertEqual(result["completed"], 24)
        self.assertEqual(result["failed"], 0)
        self.assertGreaterEqual(result["p95_ms"], result["p50_ms"])

    def test_04_benchmark_limits_are_validated(self):
        status, result = self.post_json(
            "/api/benchmark",
            {"host": "127.0.0.1", "port": self.tcp_port, "clients": 17, "requests_per_client": 1, "payload_size": 1024},
        )
        self.assertEqual(status, 400)
        self.assertIn("between 1 and 16", result["error"])

    def test_05_large_request_body_is_rejected(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        try:
            connection.putrequest("POST", "/api/send")
            connection.putheader("Content-Length", "1100001")
            connection.putheader("Content-Type", "application/json")
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 413)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
