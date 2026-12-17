from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading

from .icons import ALLOWED_ICON_FILES, CONTENT_TYPES, DEFAULT_ICONS_DIR

CACHE_CONTROL_HEADER = "public, max-age=86400"


class _ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_handler(icons_dir: Path):
    class IconHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            # Strict allowlist lookup rejects traversal and any non-icon file.
            filename = self.path.lstrip("/")
            if filename not in ALLOWED_ICON_FILES:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            asset = icons_dir / filename
            data = asset.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", CONTENT_TYPES[asset.suffix])
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", CACHE_CONTROL_HEADER)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args) -> None:
            return

    return IconHandler


class IconServer:
    def __init__(self, host: str, port: int, icons_dir: Path = DEFAULT_ICONS_DIR):
        self.host = host
        self.requested_port = port
        self.icons_dir = icons_dir
        self._httpd: _ReusableHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._httpd.server_port

    def start(self) -> None:
        self._httpd = _ReusableHTTPServer((self.host, self.requested_port), _make_handler(self.icons_dir))
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def __enter__(self) -> "IconServer":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
