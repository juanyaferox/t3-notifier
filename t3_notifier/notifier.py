import json
import urllib.request
from collections.abc import Callable

from .icons import icon_url
from .models import Notification
from .text_style import unicode_monospace

REQUEST_TIMEOUT_SECONDS = 10


class NtfyNotifier:
    def __init__(
        self,
        server: str,
        topic: str,
        icon_base_url: str | None = None,
        opener: Callable = urllib.request.urlopen,
        logger: Callable[[str], None] = print,
    ):
        self.server = server.rstrip("/")
        self.topic = topic
        self.icon_base_url = icon_base_url
        self.opener = opener
        self.logger = logger

    def build_payload(self, notification: Notification) -> dict:
        payload: dict[str, object] = {
            "topic": self.topic,
            "title": notification.title,
            "message": unicode_monospace(notification.message),
            "priority": notification.priority,
            "markdown": True,
        }
        resolved_icon = icon_url(notification.kind, self.icon_base_url)
        if resolved_icon:
            payload["icon"] = resolved_icon
        return payload

    def send(self, notification: Notification) -> bool:
        body = json.dumps(self.build_payload(notification)).encode("utf-8")
        request = urllib.request.Request(
            f"{self.server}/",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            self.opener(request, timeout=REQUEST_TIMEOUT_SECONDS).read()
            self.logger(f"notification sent: {notification.title}")
            return True
        except Exception as error:
            self.logger(f"ERROR sending notification '{notification.title}': {error}")
            return False
