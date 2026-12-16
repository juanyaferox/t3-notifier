import errno
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from t3_notifier.watcher import DirectoryWatcher


class FakeLibc:
    def __init__(self, init_result: int, watch_result: int):
        self.init_result = init_result
        self.watch_result = watch_result

    def inotify_init1(self, flags: int) -> int:
        return self.init_result

    def inotify_add_watch(self, fd: int, path: bytes, mask: int) -> int:
        return self.watch_result


class DirectoryWatcherTests(unittest.TestCase):
    def test_detects_async_write_even_after_unwatched_sibling_activity(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            watched = Path(tmpdir) / "state.sqlite"
            ignored = Path(tmpdir) / "other.log"

            with DirectoryWatcher(tmpdir, {"state.sqlite"}) as watcher:
                ignored.write_text("noise-before-zero-timeout", encoding="utf-8")
                self.assertFalse(watcher.wait_for_change(0.0))

                def write_delayed():
                    time.sleep(0.02)
                    ignored.write_text("more-noise", encoding="utf-8")
                    time.sleep(0.02)
                    watched.write_text("update", encoding="utf-8")

                worker = threading.Thread(target=write_delayed)
                worker.start()
                try:
                    self.assertTrue(watcher.wait_for_change(1.5))
                finally:
                    worker.join()

                # Drain any trailing IN_CLOSE_WRITE from the same write_text call, then verify idle.
                watcher.wait_for_change(0.0)
                self.assertFalse(watcher.wait_for_change(0.0))

    def test_raises_os_error_with_errno_for_missing_directory(self):
        with self.assertRaises(OSError) as ctx:
            DirectoryWatcher("/nonexistent-path-for-t3-watcher-test", {"state.sqlite"})
        self.assertEqual(ctx.exception.errno, errno.ENOENT)

    def test_accepts_zero_fd_and_zero_watch_descriptor_and_rejects_negative(self):
        with self.assertRaises(OSError):
            DirectoryWatcher("/tmp", {"a"}, libc=FakeLibc(init_result=-1, watch_result=0))

        # Verify fd=0 and wd=0 are accepted as valid non-negative descriptors.
        watcher = DirectoryWatcher("/tmp", {"a"}, libc=FakeLibc(init_result=0, watch_result=0))
        self.assertEqual(watcher.fd, 0)
        watcher.fd = None

        # Verify failed inotify_add_watch closes the allocated fd before raising.
        read_fd, write_fd = os.pipe()
        self.addCleanup(lambda: os.close(write_fd))
        with self.assertRaises(OSError):
            DirectoryWatcher("/tmp", {"a"}, libc=FakeLibc(init_result=read_fd, watch_result=-1))
        with self.assertRaises(OSError):
            os.fstat(read_fd)

    def test_close_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            watcher = DirectoryWatcher(tmpdir, {"a"})
            watcher.close()
            watcher.close()
            self.assertIsNone(watcher.fd)


if __name__ == "__main__":
    unittest.main()
