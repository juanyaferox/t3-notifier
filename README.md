# T3 Code Notifier (`t3-notification`)

Watches T3 Code's local SQLite state database (read-only) and sends push notifications to an [ntfy](https://ntfy.sh) server whenever:

- An agent run **completes** (`[OK] <thread>`)
- An agent run **fails** (`[FAIL] <thread>`, priority 4)
- An agent **needs your input** (`[INPUT] <thread>`, priority 4)
- Reading the database fails repeatedly (`[WARN] T3 Code notifications degraded`, priority 4, at most once every 6 hours)

Subagent threads and runs you manually stop (`interrupted`, `rolled_back`) stay silent. Conversation content is never read—only run statuses, timestamps, thread titles, and project titles.

---

## Architecture & Data Flow

The codebase separates **I/O boundaries** (config, SQLite, Linux `inotify`, HTTP) from **pure domain logic** (`StateTracker`):

```mermaid
flowchart LR
    Entry["t3_notification.py"] --> Runner["runner.py\n(CLI & main loop)"]
    Config["config.json"] --> CfgMod["config.py\n(validate once)"] --> Runner
    Watcher["watcher.py\n(Linux inotify)"] -->|file changed| Runner
    DB[("statev2.sqlite\n(read-only)")] --> Store["store.py\n(SQL -> Snapshot)"] --> Runner
    Runner --> Tracker["tracker.py\n(pure state machine)"]
    Tracker -->|Notification list| Notifier["notifier.py\n(ntfy HTTP POST)"]
    Icons["icons.py +\nassets/icons/*.svg\n(optional, disabled)"] -.-> Notifier
```

### Why this layout?
- **Parse once at the boundary**: `config.py` validates `config.json` on load; `store.py` converts raw SQLite rows into immutable dataclasses (`RunRecord`, `PendingRequest`, `Snapshot`). Inside the package, code trusts those types.
- **Pure business logic**: `tracker.py` does zero I/O or sleeping, making every notification rule fast and deterministic to test.
- **Thin entrypoint**: `t3_notification.py` only parses CLI arguments and delegates to `t3_notifier.runner.main`, keeping `/etc/systemd/system/t3-notification.service` minimal and clean.
- **Zero external dependencies**: uses only the Python 3 standard library.

---

## Project Layout

| Path | Responsibility |
| --- | --- |
| `t3_notification.py` | Executable entrypoint invoked by CLI or `t3-notification.service`. |
| `config.json` | Runtime configuration (permissions `0600` because `topic` is a secret). |
| `t3_notifier/models.py` | Immutable domain types (`Config`, `RunRecord`, `PendingRequest`, `Snapshot`, `Notification`) and `NotificationKind` enum. |
| `t3_notifier/config.py` | Loads and validates `config.json` (normalizes URLs, expands `~`, rejects empty/non-positive values). |
| `t3_notifier/store.py` | Opens T3 Code's SQLite database with `?mode=ro` and returns a `Snapshot` of recent non-subagent runs and open runtime requests. |
| `t3_notifier/watcher.py` | `DirectoryWatcher` wraps Linux `inotify` via `ctypes` (`libc`) so the monitor sleeps with zero polling until SQLite writes to the DB or `-wal` file. |
| `t3_notifier/tracker.py` | `StateTracker` tracks seen run statuses and requests, formats durations/labels, suppresses duplicates/pre-startup runs, and throttles DB-error alerts. |
| `t3_notifier/icons.py` | Maps each `NotificationKind` to its SVG/PNG asset in `assets/icons/` and builds full PNG icon URLs when `icon_base_url` is configured (optional; disabled in the current config). |
| `t3_notifier/icon_server.py` | Lightweight stdlib HTTP server serving only the registered `.png`/`.svg` icon files (strict allowlist, `Cache-Control` headers); only started when `icon_server_port` is set. |
| `t3_notifier/text_style.py` | `unicode_monospace` maps ASCII letters and digits to Unicode Mathematical Monospace characters so the style survives Android 16's notification span stripping. |
| `t3_notifier/notifier.py` | `NtfyNotifier` renders notification bodies in Unicode monospace and sends JSON POST requests to ntfy with zero emoji `tags`; attaches an `icon` URL only when `icon_base_url` is configured. |
| `t3_notifier/runner.py` | Wires everything together: `--test` mode, optional `IconServer`, single poll cycle (`poll_once`), debounced waiting (`wait_for_next_cycle`), and the main loop (`run_monitor`). |
| `assets/icons/*.svg`, `*.png` | Optional icon assets: five vector icons plus 128×128 PNG copies (`completed`, `failed`, `needs_input`, `warning`, `test`). |
| `tests/test_*.py` | 45 unit tests covering every module, edge case, and boundary. |

---

## How the Tricky Parts Work

### 1. Instant wakeups with Linux `inotify` + 1 s debounce (`watcher.py`, `runner.py`)
- `DirectoryWatcher` watches the directory containing `statev2.sqlite` and filters kernel `inotify_event` packets (16-byte header `iIII` + NUL-padded filename) so writes to unrelated files in `~/.t3/userdata/` do not trigger reads.
- When `statev2.sqlite` or `statev2.sqlite-wal` changes, `wait_for_next_cycle` waits **1 second** and drains any queued events (`wait_for_change(0)`). Active agents write to the SQLite WAL in rapid bursts, so debouncing turns dozens of writes into a single read.
- Even if no writes happen, the watcher wakes every **60 seconds** as a safety check. If `inotify` is unavailable or the DB is currently failing, the loop falls back to `time.sleep(poll_interval_seconds)`.

### 2. Startup seeding & deduplication (`tracker.py`)
- Each poll queries the last **2 days** of runs.
- On the **first poll** (`initialized == False`), `StateTracker` records all existing runs and pending requests without sending any alerts, so restarting the service never replays old notifications.
- On subsequent polls, a run triggers a notification only if:
  1. Its status changed to a terminal status (`completed` or `failed`),
  2. Its previous status was not already terminal, and
  3. If it was never seen before (a fast run that started and finished between polls), its `completed_at` is `>=` the monitor's startup timestamp.

### 3. Failure alert throttling (`tracker.py`)
- A single SQLite read failure is usually a brief write lock and is logged once without waking your phone.
- After **20 consecutive failures**, `StateTracker` emits a `WARNING` notification and starts a **6-hour cooldown** (`last_failure_alert_epoch`) so a schema change doesn't spam you.
- As soon as a read succeeds again, `record_recovery()` logs `database read recovered` and resets the failure counter to `0`.

### 4. Text-first titles, Unicode monospace & optional icons (`tracker.py`, `text_style.py`, `notifier.py`)
- Titles start with a short ASCII status tag instead of a status phrase, so long thread names fit on one line: `[OK] <thread>` (completed), `[FAIL] <thread>` (failed), `[INPUT] <thread>` (waiting for input), `[WARN] ...` (degraded), `[TEST] ...` (test notification).
- Body format is `<project> · <duration>` (or just `<project>` when no duration is available), e.g. `t3-avisos · 14 min`.
- Android 16 / One UI strips text spans from normal notification bodies, so Markdown emphasis does not render there. `NtfyNotifier` instead converts message bodies to Unicode Mathematical Monospace characters (`text_style.py`), which remain monospaced; ASCII letters and digits are mapped and punctuation, newlines, and non-ASCII characters pass through unchanged.
- All ntfy emoji `tags` were removed; `"markdown": true` stays in the payload for clients that support it, but generated bodies no longer rely on Markdown markup.
- The custom `icon` field is disabled in `config.json` because One UI renders the large icon on the side (and moves it into the header when expanded); notifications are text-first, using ntfy's fixed small icon. The icon server and PNG/SVG assets remain available as an optional feature when `icon_server_port` and `icon_base_url` are configured.

---

## Configuration (`config.json`)

```json
{
  "server": "http://127.0.0.1:2586",
  "topic": "your-secret-topic",
  "poll_interval_seconds": 3,
  "database": "~/.t3/userdata/statev2.sqlite"
}
```

| Field | Required | Default | Description |
| --- | --- | --- | --- |
| `server` | Yes | — | Base URL of your ntfy server (trailing `/` is stripped). |
| `topic` | Yes | — | ntfy topic name. Keep `config.json` at mode `0600`. |
| `poll_interval_seconds` | No | `3.0` | Fallback sleep interval (must be `> 0`) when `inotify` is unavailable or DB reads are failing. |
| `database` | No | `~/.t3/userdata/statev2.sqlite` | Path to T3 Code's SQLite state database (`~` is expanded). |
| `icon_server_host` | No | `"0.0.0.0"` (when port set) | Bind address for the built-in icon HTTP server (unused in the current text-first config). |
| `icon_server_port` | No | `null` | TCP port (`1-65535`) for the built-in icon HTTP server. Omit to disable (current config omits it). |
| `icon_base_url` | No | `null` | Reachable HTTP(S) base URL serving `<name>.png` icons for your phone. Omit to send no `icon` field (current config omits it; One UI would place the image beside the text). |

---

## Usage & Development

```bash
# Send a test notification and print a 7-day DB summary
python3 /home/ferox/t3-notification/t3_notification.py --test

# Run the monitor in the foreground
python3 /home/ferox/t3-notification/t3_notification.py

# Run the full unit test suite (45 tests)
python3 -m unittest discover -s tests -v

# Restart the background systemd service after changes
sudo systemctl restart t3-notification.service
systemctl status t3-notification.service
```
