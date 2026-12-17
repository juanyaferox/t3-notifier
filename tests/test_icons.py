import unittest
from pathlib import Path

from t3_notifier.icons import ALLOWED_ICON_FILES, ICON_NAMES, icon_path, icon_url
from t3_notifier.models import NotificationKind

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class IconRegistryTests(unittest.TestCase):
    def test_every_notification_kind_has_svg_and_png_assets_on_disk(self):
        for kind in NotificationKind:
            self.assertIn(kind, ICON_NAMES)
            svg = icon_path(kind, extension="svg")
            png = icon_path(kind, extension="png")
            self.assertTrue(svg.is_file(), f"Missing SVG asset: {svg}")
            self.assertTrue(png.is_file(), f"Missing PNG asset: {png}")
            self.assertIn("<svg", svg.read_text(encoding="utf-8"))
            self.assertTrue(png.read_bytes().startswith(PNG_MAGIC))

    def test_allowed_icon_files_contains_only_registered_svg_and_png_assets(self):
        self.assertEqual(len(ALLOWED_ICON_FILES), len(NotificationKind) * 2)
        self.assertIn("completed.png", ALLOWED_ICON_FILES)
        self.assertIn("completed.svg", ALLOWED_ICON_FILES)
        self.assertNotIn("config.json", ALLOWED_ICON_FILES)

    def test_icon_url_builds_png_url_by_default_for_mobile_ntfy_support(self):
        url = icon_url(NotificationKind.COMPLETED, "https://cdn.example.com/icons/")
        self.assertEqual(url, "https://cdn.example.com/icons/completed.png")

    def test_icon_url_returns_none_when_base_url_missing(self):
        self.assertIsNone(icon_url(NotificationKind.FAILED, None))

    def test_custom_assets_dir_is_respected(self):
        custom = Path("/tmp/custom-icons")
        self.assertEqual(icon_path(NotificationKind.TEST, icons_dir=custom), custom / "test.png")


if __name__ == "__main__":
    unittest.main()
