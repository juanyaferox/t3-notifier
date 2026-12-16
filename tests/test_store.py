import os
import sqlite3
import tempfile
import unittest

from t3_notifier.models import PendingRequest, RunRecord
from t3_notifier.store import read_state


SCHEMA_SQL = """
create table projection_projects (
    project_id text primary key,
    title text
);
create table orchestration_v2_projection_threads (
    thread_id text primary key,
    project_id text,
    title text,
    deleted_at text
);
create table orchestration_v2_projection_runs (
    run_id text primary key,
    thread_id text,
    status text,
    requested_at text,
    completed_at text
);
create table orchestration_v2_projection_subagents (
    child_thread_id text
);
create table orchestration_v2_projection_runtime_requests (
    runtime_request_id text primary key,
    thread_id text,
    kind text,
    resolved_at text
);
"""


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        tmp.close()
        self.db_path = tmp.name
        self.addCleanup(lambda: os.path.exists(self.db_path) and os.unlink(self.db_path))

        con = sqlite3.connect(self.db_path)
        con.executescript(SCHEMA_SQL)
        con.execute("insert into projection_projects values ('p1', 'Main Project')")
        con.execute("insert into orchestration_v2_projection_threads values ('t1', 'p1', 'Feature X', null)")
        con.execute("insert into orchestration_v2_projection_threads values ('t_del', 'p1', 'Deleted', '2026-12-17T00:00:00Z')")
        con.execute("insert into orchestration_v2_projection_threads values ('t_sub', 'p1', 'Subagent', null)")
        con.execute("insert into orchestration_v2_projection_subagents values ('t_sub')")
        con.execute("insert into orchestration_v2_projection_subagents values (null)")

        con.execute("insert into orchestration_v2_projection_runs values ('r_ok', 't1', 'completed', '2026-12-17T12:00:00Z', '2026-12-17T12:02:00Z')")
        con.execute("insert into orchestration_v2_projection_runs values ('r_old', 't1', 'completed', '2026-12-10T12:00:00Z', '2026-12-10T12:02:00Z')")
        con.execute("insert into orchestration_v2_projection_runs values ('r_del', 't_del', 'completed', '2026-12-17T12:00:00Z', '2026-12-17T12:02:00Z')")
        con.execute("insert into orchestration_v2_projection_runs values ('r_sub', 't_sub', 'completed', '2026-12-17T12:00:00Z', '2026-12-17T12:02:00Z')")

        con.execute("insert into orchestration_v2_projection_runtime_requests values ('q_open', 't1', 'approval', null)")
        con.execute("insert into orchestration_v2_projection_runtime_requests values ('q_closed', 't1', 'approval', '2026-12-17T12:01:00Z')")
        con.execute("insert into orchestration_v2_projection_runtime_requests values ('q_del', 't_del', 'approval', null)")
        con.commit()
        con.close()

    def test_reads_active_non_subagent_runs_and_open_requests(self):
        connect_calls = []

        def spy_connect(*args, **kwargs):
            connect_calls.append((args, kwargs))
            return sqlite3.connect(*args, **kwargs)

        snapshot = read_state(self.db_path, "2026-12-15T00:00:00.000Z", connect=spy_connect)

        self.assertEqual(len(connect_calls), 1)
        self.assertEqual(connect_calls[0][0], (f"file:{self.db_path}?mode=ro",))
        self.assertTrue(connect_calls[0][1]["uri"])
        self.assertEqual(
            snapshot.runs,
            (RunRecord("r_ok", "completed", "2026-12-17T12:00:00Z", "2026-12-17T12:02:00Z", "Feature X", "Main Project"),),
        )
        self.assertEqual(
            snapshot.requests,
            (PendingRequest("q_open", "approval", "Feature X", "Main Project"),),
        )


if __name__ == "__main__":
    unittest.main()
