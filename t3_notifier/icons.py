from pathlib import Path

from .models import NotificationKind

DEFAULT_ICONS_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"

ICON_NAMES: dict[NotificationKind, str] = {
    NotificationKind.COMPLETED: "completed",
    NotificationKind.FAILED: "failed",
    NotificationKind.NEEDS_INPUT: "needs_input",
    NotificationKind.WARNING: "warning",
    NotificationKind.TEST: "test",
}

CONTENT_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".svg": "image/svg+xml",
}

ALLOWED_ICON_FILES: frozenset[str] = frozenset(
    f"{name}{ext}" for name in ICON_NAMES.values() for ext in CONTENT_TYPES
)


def icon_path(
    kind: NotificationKind,
    extension: str = "png",
    icons_dir: Path = DEFAULT_ICONS_DIR,
) -> Path:
    return icons_dir / f"{ICON_NAMES[kind]}.{extension}"


def icon_url(
    kind: NotificationKind,
    base_url: str | None,
    extension: str = "png",
) -> str | None:
    if not base_url:
        return None
    return f"{base_url.rstrip('/')}/{ICON_NAMES[kind]}.{extension}"
