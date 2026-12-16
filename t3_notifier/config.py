import json
import os
from pathlib import Path

from .models import Config

DEFAULT_DATABASE_PATH = "~/.t3/userdata/statev2.sqlite"
DEFAULT_POLL_INTERVAL_SECONDS = 3.0
DEFAULT_ICON_SERVER_HOST = "0.0.0.0"


def _require_non_empty(raw: dict, key: str) -> str:
    value = str(raw.get(key, "")).strip()
    if not value:
        raise ValueError(f"Missing or empty config field: {key}")
    return value


def _optional_url(raw: dict, key: str) -> str | None:
    value = str(raw.get(key) or "").strip().rstrip("/")
    return value or None


def _positive_float(raw: dict, key: str, default: float) -> float:
    value = float(raw.get(key, default))
    if value <= 0:
        raise ValueError(f"Config field must be positive: {key}")
    return value


def _optional_port(raw: dict, key: str) -> int | None:
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ValueError(f"Config field must be a TCP port (1-65535): {key}")
    return value


def load_config(path: str | Path) -> Config:
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)

    server = _require_non_empty(raw, "server").rstrip("/")
    topic = _require_non_empty(raw, "topic")
    database_path = os.path.expanduser(str(raw.get("database", DEFAULT_DATABASE_PATH)))
    poll_interval = _positive_float(raw, "poll_interval_seconds", DEFAULT_POLL_INTERVAL_SECONDS)
    icon_base_url = _optional_url(raw, "icon_base_url")
    icon_server_port = _optional_port(raw, "icon_server_port")
    icon_server_host = (
        str(raw.get("icon_server_host") or DEFAULT_ICON_SERVER_HOST).strip()
        if icon_server_port is not None
        else None
    )

    return Config(
        server=server,
        topic=topic,
        database_path=database_path,
        poll_interval_seconds=poll_interval,
        icon_base_url=icon_base_url,
        icon_server_host=icon_server_host,
        icon_server_port=icon_server_port,
    )
