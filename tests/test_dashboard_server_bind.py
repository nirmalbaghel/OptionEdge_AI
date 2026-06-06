import os
from http.server import BaseHTTPRequestHandler

from optionedge_ai.realtime_dashboard.server import ExclusiveDashboardHTTPServer


class _NoopHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()


def test_exclusive_dashboard_server_bind_is_platform_safe():
    assert ExclusiveDashboardHTTPServer.allow_reuse_address is (os.name != "nt")

    server = ExclusiveDashboardHTTPServer(("127.0.0.1", 0), _NoopHandler)
    try:
        assert server.server_address[1] > 0
        assert hasattr(server, "exclusive_bind_enabled")
        assert hasattr(server, "exclusive_bind_error")
        if os.name == "nt":
            assert isinstance(server.exclusive_bind_enabled, bool)
            assert isinstance(server.exclusive_bind_error, str)
    finally:
        server.server_close()


def test_exclusive_dashboard_server_rejects_duplicate_port_owner():
    first = ExclusiveDashboardHTTPServer(("127.0.0.1", 0), _NoopHandler)
    second = None
    try:
        host, port = first.server_address
        try:
            second = ExclusiveDashboardHTTPServer((host, port), _NoopHandler)
        except OSError:
            second = None
        assert second is None, "Dashboard port accepted a duplicate localhost owner"
    finally:
        if second is not None:
            second.server_close()
        first.server_close()
