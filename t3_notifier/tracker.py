from datetime import datetime, timezone

from .models import Notification, NotificationKind, PendingRequest, RunRecord, Snapshot

TERMINAL_STATUSES = frozenset({"completed", "failed", "interrupted", "rolled_back"})
FAILURE_ALERT_THRESHOLD = 20
FAILURE_LOG_INTERVAL = 1200
FAILURE_ALERT_COOLDOWN_SECONDS = 6 * 3600


def format_iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def format_duration(started_at: str, completed_at: str | None) -> str:
    if not completed_at:
        return ""
    try:
        start = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        end = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
        total_seconds = int((end - start).total_seconds())
    except ValueError:
        return ""
    if total_seconds < 60:
        return f"{total_seconds} s"
    if total_seconds < 3600:
        return f"{total_seconds // 60} min"
    return f"{total_seconds // 3600} h {total_seconds % 3600 // 60} min"


def format_labels(thread_title: str | None, project_title: str | None) -> tuple[str, str]:
    return thread_title or "(untitled thread)", project_title or "T3 Code"


def _build_run_notification(run: RunRecord) -> Notification | None:
    thread, project = format_labels(run.thread_title, run.project_title)
    elapsed = format_duration(run.started_at, run.completed_at)
    header = f"{project} · {elapsed}" if elapsed else project

    if run.status == "completed":
        return Notification(f"[OK] {thread}", header, NotificationKind.COMPLETED, priority=3)
    if run.status == "failed":
        return Notification(f"[FAIL] {thread}", header, NotificationKind.FAILED, priority=4)
    # Interrupted and rolled-back runs were triggered by the user, so stay silent.
    return None


class StateTracker:
    def __init__(self, started_at_iso: str):
        self.started_at_iso = started_at_iso
        self.run_statuses: dict[str, str] = {}
        self.seen_requests: set[str] = set()
        self.initialized = False
        self.consecutive_failures = 0
        self.last_failure_alert_epoch: float | None = None

    def process_snapshot(self, snapshot: Snapshot) -> list[Notification]:
        notifications: list[Notification] = []
        for run in snapshot.runs:
            alert = self._process_run(run)
            if alert is not None:
                notifications.append(alert)
        for request in snapshot.requests:
            alert = self._process_request(request)
            if alert is not None:
                notifications.append(alert)
        self.initialized = True
        return notifications

    def _process_run(self, run: RunRecord) -> Notification | None:
        previous_status = self.run_statuses.get(run.run_id)
        self.run_statuses[run.run_id] = run.status
        if not self.initialized or previous_status == run.status:
            return None
        if run.status not in TERMINAL_STATUSES or previous_status in TERMINAL_STATUSES:
            return None
        # Ignore unseen runs that already finished before this monitor started.
        if previous_status is None and (run.completed_at or "") < self.started_at_iso:
            return None
        return _build_run_notification(run)

    def _process_request(self, request: PendingRequest) -> Notification | None:
        if request.request_id in self.seen_requests:
            return None
        self.seen_requests.add(request.request_id)
        if not self.initialized:
            return None
        thread, project = format_labels(request.thread_title, request.project_title)
        return Notification(
            f"[INPUT] {thread}",
            f"{project} — agent is waiting for your reply",
            NotificationKind.NEEDS_INPUT,
            priority=4,
        )

    def record_recovery(self) -> bool:
        recovered = self.consecutive_failures > 0
        self.consecutive_failures = 0
        return recovered

    def record_failure(self, error: Exception, now: float) -> tuple[bool, Notification | None]:
        self.consecutive_failures += 1
        should_log = (
            self.consecutive_failures in (1, FAILURE_ALERT_THRESHOLD)
            or self.consecutive_failures % FAILURE_LOG_INTERVAL == 0
        )
        # Single read errors are usually transient SQLite locks; alert only after sustained failure.
        alert: Notification | None = None
        cooldown_elapsed = (
            self.last_failure_alert_epoch is None
            or now - self.last_failure_alert_epoch > FAILURE_ALERT_COOLDOWN_SECONDS
        )
        if self.consecutive_failures >= FAILURE_ALERT_THRESHOLD and cooldown_elapsed:
            self.last_failure_alert_epoch = now
            alert = Notification(
                "[WARN] T3 Code notifications degraded",
                f"Cannot read T3 Code state (did it update?)\n{error}",
                NotificationKind.WARNING,
                priority=4,
            )
        return should_log, alert
