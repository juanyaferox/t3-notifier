import json
import os
import tempfile
import unittest
from datetime import datetime, timezone

from t3_notifier.models import Config, Notification, NotificationKind, PendingRequest, RunRecord, Snapshot
from t3_notifier.runner import (
    MonitorRuntime,
    create_watcher,
    log_message,
    main,
    poll_once,
    run_monitor,
    run_test_mode,
    wait_for_next_cycle,
)
from t3_notifier.tracker import StateTracker


class FakeNotifier:
    def __init__(self):
        self.sent = []

    def send(self, notification: Notification) -> bool:
        self.sent.append(notification)
        return True


class FakeWatcher:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = False

    def wait_for_change(self, timeout_seconds: float) -> bool:
        self.calls.append(timeout_seconds)
        return self.responses.pop(0)

    def close(self) -> None:
        self.closed = True


class RunnerTests(unittest.TestCase):
    def _config(self) -> Config:
        return Config(
            server="http://127.0.0.1:2586",
            topic="alerts",
            database_path="/tmp/state.sqlite",
            poll_interval_seconds=3.0,
            icon_base_url=None,
        )

    def test_log_message_flushes_timestamped_output(self):
        captured = {}

        def fake_writer(ts, text, flush=False):
            captured["ts"] = ts
            captured["text"] = text
            captured["flush"] = flush

        log_message("hello", writer=fake_writer)
        self.assertEqual(captured["text"], "hello")
        self.assertTrue(captured["flush"])
        self.assertRegex(captured["ts"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_run_test_mode_reads_7_day_lookback_and_sends_test_notification(self):
        lines = []
        seen_since = []
        notifier = FakeNotifier()
        snapshot = Snapshot(
            runs=(
                RunRecord("r1", "completed", "2026-12-16T10:00:00Z", "2026-12-16T10:01:00Z", "A", "P"),
                RunRecord("r2", "failed", "2026-12-17T12:00:00Z", "2026-12-17T12:02:00Z", "B", "P"),
            ),
            requests=(PendingRequest("q1", "approval", "B", "P"),),
        )

        def read_snapshot(path, since):
            seen_since.append((path, since))
            return snapshot

        run_test_mode(
            self._config(),
            read_snapshot=read_snapshot,
            notifier=notifier,
            output=lines.append,
            now_utc=lambda: datetime(2026, 12, 17, 15, 0, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(seen_since, [("/tmp/state.sqlite", "2026-12-10T15:00:00.000Z")])
        self.assertEqual(
            lines,
            [
                "Read T3 Code database: 2 runs in the last 7 days, 1 pending requests.",
                "Latest run: failed, started 2026-12-17T12:00:00Z",
            ],
        )
        self.assertEqual(
            notifier.sent,
            [
                Notification(
                    "[TEST] T3 Code · Test notification",
                    "Notifications active — monospace text is ready.",
                    NotificationKind.TEST,
                    priority=3,
                )
            ],
        )

    def test_run_test_mode_handles_empty_runs(self):
        lines = []
        notifier = FakeNotifier()
        run_test_mode(
            self._config(),
            read_snapshot=lambda path, since: Snapshot(runs=(), requests=()),
            notifier=notifier,
            output=lines.append,
            now_utc=lambda: datetime(2026, 12, 17, 15, 0, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(len(lines), 1)
        self.assertEqual(len(notifier.sent), 1)

    def test_poll_once_handles_lookback_success_failure_and_recovery(self):
        logs = []
        seen_since = []
        notifier = FakeNotifier()
        tracker = StateTracker("2026-12-17T10:00:00.000Z")

        def read_initial(path, since):
            seen_since.append(since)
            return Snapshot(runs=(), requests=())

        runtime = MonitorRuntime(
            config=self._config(),
            notifier=notifier,
            read_snapshot=read_initial,
            logger=logs.append,
            now_utc=lambda: datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc),
            now_epoch=lambda: 500.0,
        )

        poll_once(runtime, tracker)
        self.assertEqual(seen_since, ["2026-12-15T12:00:00.000Z"])
        self.assertEqual(logs, [])

        failing_runtime = MonitorRuntime(
            config=self._config(),
            notifier=notifier,
            read_snapshot=lambda path, since: (_ for _ in ()).throw(RuntimeError("db busy")),
            logger=logs.append,
            now_utc=lambda: datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc),
            now_epoch=lambda: 500.0,
        )
        poll_once(failing_runtime, tracker)
        self.assertEqual(tracker.consecutive_failures, 1)
        self.assertIn("cannot read T3 Code database (1 consecutive times): db busy", logs[-1])

        run_snapshot = Snapshot(
            runs=(RunRecord("r1", "completed", "2026-12-17T11:00:00Z", "2026-12-17T11:01:00Z", "Ship", "App"),),
            requests=(),
        )
        recovered_runtime = MonitorRuntime(
            config=self._config(),
            notifier=notifier,
            read_snapshot=lambda path, since: run_snapshot,
            logger=logs.append,
            now_utc=lambda: datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc),
            now_epoch=lambda: 505.0,
        )
        poll_once(recovered_runtime, tracker)
        self.assertIn("database read recovered", logs[-1])
        self.assertEqual(len(notifier.sent), 1)
        self.assertEqual(notifier.sent[0].title, "[OK] Ship")

    def test_wait_for_next_cycle_debounces_inotify_or_falls_back_to_sleep(self):
        sleeps = []

        watcher = FakeWatcher([True, False])
        wait_for_next_cycle(watcher, consecutive_failures=0, poll_interval_seconds=3.0, sleep=sleeps.append)
        self.assertEqual(watcher.calls, [60, 0])
        self.assertEqual(sleeps, [1])

        sleeps.clear()
        watcher_timeout = FakeWatcher([False])
        wait_for_next_cycle(watcher_timeout, consecutive_failures=0, poll_interval_seconds=3.0, sleep=sleeps.append)
        self.assertEqual(watcher_timeout.calls, [60])
        self.assertEqual(sleeps, [])

        sleeps.clear()
        wait_for_next_cycle(FakeWatcher([]), consecutive_failures=1, poll_interval_seconds=3.0, sleep=sleeps.append)
        self.assertEqual(sleeps, [3.0])

        sleeps.clear()
        wait_for_next_cycle(None, consecutive_failures=0, poll_interval_seconds=2.5, sleep=sleeps.append)
        self.assertEqual(sleeps, [2.5])

    def test_create_watcher_logs_inotify_or_fallback(self):
        logs = []
        created = create_watcher(
            self._config(),
            watcher_factory=lambda directory, names: (directory, names),
            logger=logs.append,
        )
        self.assertEqual(created, ("/tmp", {"state.sqlite", "state.sqlite-wal"}))
        self.assertIn("inotify", logs[-1])

        logs.clear()
        fallback = create_watcher(
            self._config(),
            watcher_factory=lambda directory, names: (_ for _ in ()).throw(OSError("unsupported")),
            logger=logs.append,
        )
        self.assertIsNone(fallback)
        self.assertIn("without inotify", logs[-1])

    def test_run_monitor_loops_and_closes_watcher_on_exit(self):
        watcher = FakeWatcher([])
        polled = []

        def fake_poll(runtime, tracker):
            polled.append(runtime.config.topic)

        def stop_after_one(w, failures, interval):
            raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            run_monitor(
                self._config(),
                watcher_factory=lambda d, n: watcher,
                poll_fn=fake_poll,
                wait_fn=stop_after_one,
                logger=lambda _: None,
            )

        self.assertEqual(polled, ["alerts"])
        self.assertTrue(watcher.closed)

    def test_run_monitor_starts_and_closes_icon_server_when_configured(self):
        watcher = FakeWatcher([])
        events = []

        class FakeIconServer:
            def __init__(self, host, port):
                events.append(("init", host, port))

            def start(self):
                events.append(("start",))

            def close(self):
                events.append(("close",))

        cfg = Config(
            server="http://127.0.0.1:2586",
            topic="alerts",
            database_path="/tmp/state.sqlite",
            poll_interval_seconds=3.0,
            icon_base_url="http://192.168.1.133:2587",
            icon_server_host="0.0.0.0",
            icon_server_port=2587,
        )
        with self.assertRaises(KeyboardInterrupt):
            run_monitor(
                cfg,
                watcher_factory=lambda d, n: watcher,
                icon_server_factory=FakeIconServer,
                poll_fn=lambda r, t: None,
                wait_fn=lambda w, f, i: (_ for _ in ()).throw(KeyboardInterrupt()),
                logger=lambda _: None,
            )

        self.assertEqual(events, [("init", "0.0.0.0", 2587), ("start",), ("close",)])
        self.assertTrue(watcher.closed)

    def test_main_dispatches_test_flag_or_monitor(self):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        self.addCleanup(lambda: os.path.exists(tmp.name) and os.unlink(tmp.name))
        json.dump({"server": "http://127.0.0.1:2586", "topic": "t"}, tmp)
        tmp.close()

        called = []
        main(["--test"], tmp.name, test_runner=lambda c: called.append(("test", c.topic)), monitor_runner=lambda c: called.append(("monitor", c.topic)))
        main([], tmp.name, test_runner=lambda c: called.append(("test", c.topic)), monitor_runner=lambda c: called.append(("monitor", c.topic)))
        self.assertEqual(called, [("test", "t"), ("monitor", "t")])


if __name__ == "__main__":
    unittest.main()
