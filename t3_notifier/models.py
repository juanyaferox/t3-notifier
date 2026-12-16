from dataclasses import dataclass
from enum import Enum


class NotificationKind(Enum):
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_INPUT = "needs_input"
    WARNING = "warning"
    TEST = "test"


@dataclass(frozen=True)
class Config:
    server: str
    topic: str
    database_path: str
    poll_interval_seconds: float
    icon_base_url: str | None = None
    icon_server_host: str | None = None
    icon_server_port: int | None = None


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    status: str
    started_at: str
    completed_at: str | None
    thread_title: str | None
    project_title: str | None


@dataclass(frozen=True)
class PendingRequest:
    request_id: str
    kind: str
    thread_title: str | None
    project_title: str | None


@dataclass(frozen=True)
class Snapshot:
    runs: tuple[RunRecord, ...]
    requests: tuple[PendingRequest, ...]


@dataclass(frozen=True)
class Notification:
    title: str
    message: str
    kind: NotificationKind
    priority: int = 3
