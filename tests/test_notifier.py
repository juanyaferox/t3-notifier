import json
import unittest

from t3_notifier.models import Notification, NotificationKind
from t3_notifier.notifier import NtfyNotifier


class FakeResponse:
    def read(self):
        return b"ok"


class NtfyNotifierTests(unittest.TestCase):
    def test_sends_json_payload_with_svg_icon_url_and_no_emoji_tags(self):
        captured = {}
        logs = []

        def fake_opener(request, timeout):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["headers"] = dict(request.header_items())
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse()

        notifier = NtfyNotifier(
            server="http://127.0.0.1:2586",
            topic="my-topic",
            icon_base_url="https://icons.example.com",
            opener=fake_opener,
            logger=logs.append,
        )
        ok = notifier.send(Notification("Completed · Build", "Proj · 1 min", NotificationKind.COMPLETED, priority=3))

        self.assertTrue(ok)
        self.assertEqual(captured["url"], "http://127.0.0.1:2586/")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["timeout"], 10)
        self.assertEqual(
            captured["body"],
            {
                "topic": "my-topic",
                "title": "Completed · Build",
                "message": "𝙿𝚛𝚘𝚓 · 𝟷 𝚖𝚒𝚗",
                "priority": 3,
                "markdown": True,
                "icon": "https://icons.example.com/completed.png",
            },
        )
        self.assertNotIn("tags", captured["body"])
        self.assertEqual(logs, ["notification sent: Completed · Build"])

    def test_omits_icon_field_when_icon_base_url_is_none(self):
        captured = {}

        def fake_opener(request, timeout):
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse()

        notifier = NtfyNotifier(
            server="http://127.0.0.1:2586",
            topic="my-topic",
            icon_base_url=None,
            opener=fake_opener,
            logger=lambda _: None,
        )
        notifier.send(Notification("Failed: Build", "Proj", NotificationKind.FAILED, priority=4))

        self.assertNotIn("icon", captured["body"])
        self.assertNotIn("tags", captured["body"])
        self.assertEqual(captured["body"]["message"], "𝙿𝚛𝚘𝚓")
        self.assertTrue(captured["body"]["markdown"])
        self.assertEqual(captured["body"]["priority"], 4)

    def test_logs_error_and_returns_false_on_transport_failure(self):
        logs = []

        def failing_opener(request, timeout):
            raise OSError("connection refused")

        notifier = NtfyNotifier(
            server="http://127.0.0.1:2586",
            topic="my-topic",
            opener=failing_opener,
            logger=logs.append,
        )
        ok = notifier.send(Notification("Failed: Build", "Proj", NotificationKind.FAILED, priority=4))

        self.assertFalse(ok)
        self.assertEqual(len(logs), 1)
        self.assertIn("ERROR sending notification 'Failed: Build'", logs[0])


if __name__ == "__main__":
    unittest.main()
