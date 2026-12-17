from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
import time

from .config import load_config
from .icon_server import IconServer
from .models import Config, Notification, NotificationKind, Snapshot
from .notifier import NtfyNotifier
from .store import read_state
from .tracker import StateTracker, format_iso_utc
from .watcher import DirectoryWatcher

TEST_LOOKBACK_DAYS = 7
MONITOR_LOOKBACK_DAYS = 2
WATCHER_IDLE_TIMEOUT_SECONDS = 60
WATCHER_DEBOUNCE_SECONDS = 1


def log_message(message: str, writer: Callable = print) -> None:
    writer(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


@dataclass(frozen=True)
class MonitorRuntime:
    config: Config
    notifier: NtfyNotifier
    read_snapshot: Callable[[str, str], Snapshot] = read_state
    logger: Callable[[str], None] = log_message
    now_utc: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    now_epoch: Callable[[], float] = time.time


def create_watcher(
    config: Config,
    watcher_factory: Callable = DirectoryWatcher,
    logger: Callable[[str], None] = log_message,
):
    db_name = os.path.basename(config.database_path)
    watched_names = {db_name, f"{db_name}-wal"}
    try:
        watcher = watcher_factory(os.path.dirname(config.database_path), watched_names)
        logger(f"watching {config.database_path} via inotify; alerts to {config.server}/<topic>")
        return watcher
    except Exception as error:
        logger(
            f"watching {config.database_path} every {config.poll_interval_seconds:g} s "
            f"(without inotify: {error}); alerts to {config.server}/<topic>"
        )
        return None


def start_icon_server(
    config: Config,
    icon_server_factory: Callable = IconServer,
    logger: Callable[[str], None] = log_message,
):
    if config.icon_server_port is None:
        return None
    server = icon_server_factory(config.icon_server_host, config.icon_server_port)
    server.start()
    logger(f"serving icons on http://{config.icon_server_host}:{config.icon_server_port}")
    return server


def run_test_mode(
    config: Config,
    read_snapshot: Callable[[str, str], Snapshot] = read_state,
    notifier: NtfyNotifier | None = None,
    output: Callable[[str], None] = print,
    now_utc: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> None:
    since = format_iso_utc(now_utc() - timedelta(days=TEST_LOOKBACK_DAYS))
    snapshot = read_snapshot(config.database_path, since)
    output(
        f"Read T3 Code database: {len(snapshot.runs)} runs in the last {TEST_LOOKBACK_DAYS} days, "
        f"{len(snapshot.requests)} pending requests."
    )
    if snapshot.runs:
        latest = max(snapshot.runs, key=lambda run: run.started_at)
        output(f"Latest run: {latest.status}, started {latest.started_at}")

    active_notifier = notifier or NtfyNotifier(
        config.server, config.topic, config.icon_base_url, logger=log_message
    )
    active_notifier.send(
        Notification(
            "[TEST] T3 Code · Test notification",
            "Notifications active — monospace text is ready.",
            NotificationKind.TEST,
            priority=3,
        )
    )


def poll_once(runtime: MonitorRuntime, tracker: StateTracker) -> None:
    try:
        since = format_iso_utc(runtime.now_utc() - timedelta(days=MONITOR_LOOKBACK_DAYS))
        snapshot = runtime.read_snapshot(runtime.config.database_path, since)
    except Exception as error:
        should_log, alert = tracker.record_failure(error, runtime.now_epoch())
        if should_log:
            runtime.logger(
                f"cannot read T3 Code database ({tracker.consecutive_failures} consecutive times): {error}"
            )
        if alert is not None:
            runtime.notifier.send(alert)
        return

    if tracker.record_recovery():
        runtime.logger("database read recovered")
    for notification in tracker.process_snapshot(snapshot):
        runtime.notifier.send(notification)


def wait_for_next_cycle(
    watcher,
    consecutive_failures: int,
    poll_interval_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    if watcher is not None and consecutive_failures == 0:
        # Active agents write to SQLite WAL in bursts; wait 1 s then drain queued events to batch a single read.
        if watcher.wait_for_change(WATCHER_IDLE_TIMEOUT_SECONDS):
            sleep(WATCHER_DEBOUNCE_SECONDS)
            watcher.wait_for_change(0)
        return
    sleep(poll_interval_seconds)


def run_monitor(
    config: Config,
    watcher_factory: Callable = DirectoryWatcher,
    icon_server_factory: Callable = IconServer,
    poll_fn: Callable[[MonitorRuntime, StateTracker], None] = poll_once,
    wait_fn: Callable = wait_for_next_cycle,
    logger: Callable[[str], None] = log_message,
) -> None:
    notifier = NtfyNotifier(config.server, config.topic, config.icon_base_url, logger=logger)
    runtime = MonitorRuntime(config=config, notifier=notifier, logger=logger)
    tracker = StateTracker(format_iso_utc(runtime.now_utc()))
    icon_server = start_icon_server(config, icon_server_factory=icon_server_factory, logger=logger)
    watcher = create_watcher(config, watcher_factory=watcher_factory, logger=logger)
    try:
        while True:
            poll_fn(runtime, tracker)
            wait_fn(watcher, tracker.consecutive_failures, config.poll_interval_seconds)
    finally:
        if watcher is not None:
            watcher.close()
        if icon_server is not None:
            icon_server.close()


def main(
    argv: list[str],
    config_path: str,
    test_runner: Callable[[Config], None] = run_test_mode,
    monitor_runner: Callable[[Config], None] = run_monitor,
) -> None:
    config = load_config(config_path)
    if "--test" in argv:
        test_runner(config)
        return
    monitor_runner(config)
