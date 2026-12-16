from collections.abc import Callable
from contextlib import closing
import sqlite3

from .models import PendingRequest, RunRecord, Snapshot

RUNS_QUERY = """
select r.run_id, r.status, r.requested_at, r.completed_at, t.title, p.title
from orchestration_v2_projection_runs r
join orchestration_v2_projection_threads t on t.thread_id = r.thread_id
left join projection_projects p on p.project_id = t.project_id
where t.deleted_at is null
  and r.requested_at >= ?
  and r.thread_id not in (select child_thread_id from orchestration_v2_projection_subagents
                          where child_thread_id is not null)
"""

PENDING_REQUESTS_QUERY = """
select q.runtime_request_id, q.kind, t.title, p.title
from orchestration_v2_projection_runtime_requests q
join orchestration_v2_projection_threads t on t.thread_id = q.thread_id
left join projection_projects p on p.project_id = t.project_id
where q.resolved_at is null and t.deleted_at is null
"""


def read_state(database_path: str, since_iso: str, connect: Callable = sqlite3.connect) -> Snapshot:
    with closing(connect(f"file:{database_path}?mode=ro", uri=True, timeout=5)) as connection:
        run_rows = connection.execute(RUNS_QUERY, (since_iso,)).fetchall()
        request_rows = connection.execute(PENDING_REQUESTS_QUERY).fetchall()

    return Snapshot(
        runs=tuple(RunRecord(*row) for row in run_rows),
        requests=tuple(PendingRequest(*row) for row in request_rows),
    )
