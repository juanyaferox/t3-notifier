import unittest
from datetime import datetime, timezone

from t3_notifier.models import Notification, NotificationKind, PendingRequest, RunRecord, Snapshot
from t3_notifier.tracker import (
    FAILURE_ALERT_COOLDOWN_SECONDS,
    FAILURE_ALERT_THRESHOLD,
    StateTracker,
    format_duration,
    format_iso_utc,
    format_labels,
)


class FormattingTests(unittest.TestCase):
    def test_format_iso_utc_converts_timezone_to_utc_z(self):
        dt = datetime(2026, 12, 17, 21, 30, 5, tzinfo=timezone.utc)
        self.assertEqual(format_iso_utc(dt), "2026-12-17T21:30:05.000Z")

    def test_format_duration_covers_seconds_minutes_hours_and_invalid(self):
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", "2026-12-17T10:00:45Z"), "45 s")
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", "2026-12-17T10:00:59Z"), "59 s")
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", "2026-12-17T10:01:00Z"), "1 min")
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", "2026-12-17T10:59:59Z"), "59 min")
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", "2026-12-17T11:00:00Z"), "1 h 0 min")
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", "2026-12-17T12:15:30Z"), "2 h 15 min")
        self.assertEqual(format_duration("bad", "2026-12-17T10:00:00Z"), "")
        self.assertEqual(format_duration("2026-12-17T10:00:00Z", None), "")

    def test_format_labels_applies_fallbacks(self):
        self.assertEqual(format_labels("Fix auth", "backend"), ("Fix auth", "backend"))
        self.assertEqual(format_labels("", None), ("(untitled thread)", "T3 Code"))


class StateTrackerTests(unittest.TestCase):
    def test_initial_snapshot_seeds_state_without_notifying(self):
        tracker = StateTracker(started_at_iso="2026-12-17T20:00:00.000Z")
        initial = Snapshot(
            runs=(
                RunRecord("r1", "completed", "2026-12-17T19:00:00Z", "2026-12-17T20:05:00.000Z", "Old", "Proj"),
                RunRecord("r2", "running", "2026-12-17T19:59:00Z", None, "Active", "Proj"),
            ),
            requests=(PendingRequest("q1", "approval", "OldQ", "Proj"),),
        )

        self.assertEqual(tracker.process_snapshot(initial), [])

    def test_emits_completed_and_failed_run_notifications_with_priorities(self):
        tracker = StateTracker(started_at_iso="2026-12-17T20:00:00.000Z")
        tracker.process_snapshot(
            Snapshot(
                runs=(
                    RunRecord("r1", "running", "2026-12-17T20:00:00Z", None, "Build API", "Core"),
                    RunRecord("r2", "running", "2026-12-17T20:01:00Z", None, None, None),
                ),
                requests=(),
            )
        )

        alerts = tracker.process_snapshot(
            Snapshot(
                runs=(
                    RunRecord("r1", "completed", "2026-12-17T20:00:00Z", "2026-12-17T20:02:00Z", "Build API", "Core"),
                    RunRecord("r2", "failed", "2026-12-17T20:01:00Z", None, None, None),
                ),
                requests=(),
            )
        )

        self.assertEqual(
            alerts,
            [
                Notification("[OK] Build API", "Core · 2 min", NotificationKind.COMPLETED, priority=3),
                Notification("[FAIL] (untitled thread)", "T3 Code", NotificationKind.FAILED, priority=4),
            ],
        )

    def test_ignores_interrupted_rolled_back_duplicate_and_pre_startup_runs(self):
        tracker = StateTracker(started_at_iso="2026-12-17T20:00:00.000Z")
        tracker.process_snapshot(
            Snapshot(
                runs=(
                    RunRecord("r_int", "running", "2026-12-17T20:00:00Z", None, "Stop", "P"),
                    RunRecord("r_rb", "running", "2026-12-17T20:00:00Z", None, "Undo", "P"),
                    RunRecord("r_done", "completed", "2026-12-17T19:50:00Z", "2026-12-17T19:55:00Z", "Done", "P"),
                ),
                requests=(),
            )
        )

        alerts = tracker.process_snapshot(
            Snapshot(
                runs=(
                    RunRecord("r_int", "interrupted", "2026-12-17T20:00:00Z", "2026-12-17T20:01:00Z", "Stop", "P"),
                    RunRecord("r_rb", "rolled_back", "2026-12-17T20:00:00Z", "2026-12-17T20:01:00Z", "Undo", "P"),
                    RunRecord("r_done", "failed", "2026-12-17T19:50:00Z", "2026-12-17T19:55:00Z", "Done", "P"),
                    RunRecord("r_old", "completed", "2026-12-17T19:00:00Z", "2026-12-17T19:59:59.000Z", "Old", "P"),
                    RunRecord("r_boundary", "completed", "2026-12-17T19:59:50Z", "2026-12-17T20:00:00.000Z", "Exact", "P"),
                    RunRecord("r_new_done", "completed", "2026-12-17T20:00:00Z", "2026-12-17T20:00:10.000Z", "Fast", "P"),
                ),
                requests=(),
            )
        )

        self.assertEqual(
            alerts,
            [
                Notification("[OK] Exact", "P · 10 s", NotificationKind.COMPLETED, priority=3),
                Notification("[OK] Fast", "P · 10 s", NotificationKind.COMPLETED, priority=3),
            ],
        )
        # Re-seeing the same completed run produces no duplicate alert.
        self.assertEqual(
            tracker.process_snapshot(
                Snapshot(
                    runs=(
                        RunRecord("r_new_done", "completed", "2026-12-17T20:00:00Z", "2026-12-17T20:00:10.000Z", "Fast", "P"),
                    ),
                    requests=(),
                )
            ),
            [],
        )

    def test_emits_pending_request_once_after_initial_snapshot(self):
        tracker = StateTracker(started_at_iso="2026-12-17T20:00:00.000Z")
        tracker.process_snapshot(Snapshot(runs=(), requests=()))

        req = PendingRequest("q2", "question", "Deploy", "Infra")
        first = tracker.process_snapshot(Snapshot(runs=(), requests=(req,)))
        second = tracker.process_snapshot(Snapshot(runs=(), requests=(req,)))

        self.assertEqual(
            first,
            [
                Notification(
                    "[INPUT] Deploy",
                    "Infra — agent is waiting for your reply",
                    NotificationKind.NEEDS_INPUT,
                    priority=4,
                )
            ],
        )
        self.assertEqual(second, [])

    def test_failure_tracking_logs_at_cadence_throttles_alert_and_recovers(self):
        tracker = StateTracker(started_at_iso="2026-12-17T20:00:00.000Z")
        self.assertFalse(tracker.record_recovery())

        should_log, alert = tracker.record_failure(RuntimeError("locked"), now=100.0)
        self.assertTrue(should_log)
        self.assertIsNone(alert)
        self.assertEqual(tracker.consecutive_failures, 1)

        for step in range(2, FAILURE_ALERT_THRESHOLD):
            should_log, alert = tracker.record_failure(RuntimeError("locked"), now=100.0 + step)
            self.assertFalse(should_log)
            self.assertIsNone(alert)

        should_log, alert = tracker.record_failure(RuntimeError("schema changed"), now=1000.0)
        self.assertTrue(should_log)
        self.assertEqual(
            alert,
            Notification(
                "[WARN] T3 Code notifications degraded",
                "Cannot read T3 Code state (did it update?)\nschema changed",
                NotificationKind.WARNING,
                priority=4,
            ),
        )

        # Within cooldown window: no second warning alert.
        _, suppressed = tracker.record_failure(RuntimeError("still broken"), now=1000.0 + FAILURE_ALERT_COOLDOWN_SECONDS)
        self.assertIsNone(suppressed)

        # After cooldown window: emits warning again.
        _, repeated = tracker.record_failure(
            RuntimeError("still broken"), now=1000.0 + FAILURE_ALERT_COOLDOWN_SECONDS + 1.0
        )
        self.assertIsNotNone(repeated)

        # Periodic log at failure 1200.
        tracker.consecutive_failures = 1199
        should_log, _ = tracker.record_failure(RuntimeError("err"), now=1000.0 + FAILURE_ALERT_COOLDOWN_SECONDS + 2.0)
        self.assertTrue(should_log)

        self.assertTrue(tracker.record_recovery())
        self.assertEqual(tracker.consecutive_failures, 0)
        self.assertFalse(tracker.record_recovery())


if __name__ == "__main__":
    unittest.main()
