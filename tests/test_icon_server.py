import unittest
import urllib.error
import urllib.request

from t3_notifier.icon_server import IconServer
from t3_notifier.icons import icon_path
from t3_notifier.models import NotificationKind


class IconServerTests(unittest.TestCase):
    def test_serves_allowed_png_and_svg_icons_with_content_types_and_cache(self):
        with IconServer("127.0.0.1", 0) as server:
            base = f"http://127.0.0.1:{server.port}"

            with urllib.request.urlopen(f"{base}/completed.png", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers["Content-Type"], "image/png")
                self.assertIn("max-age=", resp.headers["Cache-Control"])
                self.assertEqual(resp.read(), icon_path(NotificationKind.COMPLETED, "png").read_bytes())

            with urllib.request.urlopen(f"{base}/failed.svg", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers["Content-Type"], "image/svg+xml")
                self.assertEqual(resp.read(), icon_path(NotificationKind.FAILED, "svg").read_bytes())

    def test_rejects_unlisted_and_traversal_paths_with_404(self):
        with IconServer("127.0.0.1", 0) as server:
            base = f"http://127.0.0.1:{server.port}"
            for path in ("/", "/config.json", "/../config.json", "/unknown.png", "/sub/completed.png"):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}{path}", timeout=5)
                self.assertEqual(ctx.exception.code, 404, f"Expected 404 for {path}")

    def test_close_is_idempotent(self):
        server = IconServer("127.0.0.1", 0)
        server.start()
        self.assertTrue(server._thread.daemon)
        server.close()
        server.close()
        self.assertIsNone(server._httpd)


if __name__ == "__main__":
    unittest.main()
