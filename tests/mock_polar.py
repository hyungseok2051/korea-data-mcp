"""A local stand-in for Polar.sh's license-key validation endpoint.

Tests point ``POLAR_API_BASE`` at this server so the Pro path can be exercised
without a real Polar.sh account or a paid subscription:

* ``TEST-VALID-KEY-0001`` → 200 ``{"status": "granted", ...}``
* anything else            → 404 ``{"detail": "License key not found"}``
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VALID_KEY = "TEST-VALID-KEY-0001"
VALIDATION_PATH = "/v1/customer-portal/license-keys/validate"


@dataclass
class MockPolar:
    server: ThreadingHTTPServer
    calls: list[dict] = field(default_factory=list)

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def count(self, key: str | None = None) -> int:
        if key is None:
            return len(self.calls)
        return sum(1 for call in self.calls if call.get("key") == key)

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _handler(state: MockPolar):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - http.server API
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except ValueError:
                body = {}
            state.calls.append(body)

            if self.path.rstrip("/") != VALIDATION_PATH:
                payload, status = {"detail": "Not Found"}, 404
            elif body.get("key") == VALID_KEY:
                payload, status = (
                    {
                        "id": "lk_test",
                        "organization_id": body.get("organization_id"),
                        "customer_id": "cus_test_0001",
                        "benefit_id": "ben_test",
                        "key": VALID_KEY,
                        "display_key": "TEST-****-****-0001",
                        "status": "granted",
                        "limit_activations": 5,
                        "limit_usage": None,
                        "usage": 0,
                        "validations": 1,
                        "expires_at": "2027-12-07T00:00:00Z",
                    },
                    200,
                )
            else:
                payload, status = {"detail": "License key not found"}, 404

            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *args) -> None:  # keep pytest output clean
            return

    return Handler


def start_mock_polar() -> MockPolar:
    state = MockPolar(server=None)  # type: ignore[arg-type]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler(state))
    state.server = httpd
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return state
