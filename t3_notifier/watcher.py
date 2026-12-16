import ctypes
import os
import select
import struct
import time
from collections.abc import Iterable

IN_MODIFY = 0x2
IN_CLOSE_WRITE = 0x8
IN_MOVED_TO = 0x80
IN_CREATE = 0x100
WATCH_MASK = IN_MODIFY | IN_CLOSE_WRITE | IN_MOVED_TO | IN_CREATE
INOTIFY_HEADER_STRUCT = struct.Struct("iIII")


class DirectoryWatcher:
    def __init__(self, directory: str, filenames: Iterable[str], libc=None):
        lib = libc or ctypes.CDLL(None, use_errno=True)
        fd = lib.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        if lib.inotify_add_watch(fd, directory.encode(), WATCH_MASK) < 0:
            err = ctypes.get_errno()
            os.close(fd)
            raise OSError(err, f"inotify_add_watch {directory}")
        self.fd: int | None = fd
        self.filenames = set(filenames)

    def __enter__(self) -> "DirectoryWatcher":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def wait_for_change(self, timeout_seconds: float) -> bool:
        # Unwatched siblings in the same directory wake select(), so loop until a watched name matches or timeout expires.
        deadline = time.monotonic() + timeout_seconds
        while True:
            remaining = max(0.0, deadline - time.monotonic())
            ready, _, _ = select.select([self.fd], [], [], remaining)
            if not ready:
                return False
            if self._drain_events():
                return True

    def _drain_events(self) -> bool:
        matched = False
        while True:
            try:
                buffer = os.read(self.fd, 65536)
            except BlockingIOError:
                return matched
            if self._contains_watched_name(buffer):
                matched = True

    def _contains_watched_name(self, buffer: bytes) -> bool:
        # Linux inotify_event packs a 16-byte header (wd, mask, cookie, len) followed by a NUL-padded filename.
        offset = 0
        header_size = INOTIFY_HEADER_STRUCT.size
        while offset < len(buffer):
            _, _, _, name_len = INOTIFY_HEADER_STRUCT.unpack_from(buffer, offset)
            name_start = offset + header_size
            name = buffer[name_start : name_start + name_len].rstrip(b"\0").decode(errors="replace")
            if name in self.filenames:
                return True
            offset = name_start + name_len
        return False
