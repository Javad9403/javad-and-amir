"""Phase 5 tests: API Studio HTTP round-trip, env substitution, and secret redaction."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.api_studio import (
    ApiStudioStore,
    execute_request,
    redact_headers,
    substitute_vars,
)
from jcc.storage import Store


class _EchoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        payload = json.dumps({"method": "GET", "path": self.path}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        payload = json.dumps({"method": "POST", "echo": body}).encode("utf-8")
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class TestApiStudio(unittest.TestCase):
    def test_substitution_and_secret_redaction(self) -> None:
        self.assertEqual(substitute_vars("{{host}}/v1", {"host": "http://localhost"}), "http://localhost/v1")
        red = redact_headers({"Authorization": "Bearer supersecret", "Accept": "application/json"})
        self.assertEqual(red["Authorization"], "[REDACTED]")
        self.assertEqual(red["Accept"], "application/json")

    def test_blocks_non_http_schemes(self) -> None:
        resp = execute_request("GET", "file:///etc/passwd")
        self.assertFalse(resp.ok)
        self.assertIn("http", resp.error.lower())

    def test_local_http_roundtrip_and_export(self) -> None:
        srv = HTTPServer(("127.0.0.1", 0), _EchoHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            r_get = execute_request("GET", f"http://127.0.0.1:{port}/ping")
            self.assertTrue(r_get.ok, f"GET failed: status={r_get.status_code} err={r_get.error}")
            self.assertEqual(r_get.status_code, 200)
            self.assertTrue(r_get.is_json)

            r_post = execute_request(
                "POST",
                f"http://127.0.0.1:{port}/items",
                headers={"Authorization": "Bearer topsecret123"},
                body='{"hello":"world"}',
            )
            self.assertEqual(r_post.status_code, 201)
            self.assertIn("hello", r_post.body)

            with tempfile.TemporaryDirectory() as tmp:
                store = Store(Path(tmp) / "api.db")
                try:
                    api = ApiStudioStore(store.conn)
                    api.record_history("POST", f"http://127.0.0.1:{port}/items", {"Authorization": "Bearer topsecret123"}, r_post)
                    hist = api.list_history()
                    self.assertNotIn("topsecret123", hist[0]["headers_redacted"])
                    exp = api.export_collections_json(Path(tmp) / "export.json")
                    self.assertNotIn("topsecret123", exp.read_text(encoding="utf-8"))
                finally:
                    store.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
