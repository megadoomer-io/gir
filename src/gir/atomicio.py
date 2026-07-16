"""Atomic file writes and advisory file locking (POSIX).

GIR's hooks fire on every tool call, and Claude Code runs tools in parallel and
spawns subagents -- so several hook processes touch the same tally, log, and
settings files at once. Plain load-modify-write with ``open(path, "w")``
truncates the file first, so a concurrent reader can see a half-written file and
a concurrent writer can clobber another's update.

Two primitives fix that:

    atomic_write_text -- write to a temp file, then ``os.replace`` it into place.
        A reader always sees either the old file or the new one, never a torn mix.
    file_lock         -- an exclusive ``flock`` on a dedicated lock file, so
        cooperating writers serialize their read-modify-write cycles.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator


def atomic_write_text(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically via a temp file and ``os.replace``.

    If ``path`` is a symlink, its real target is written (``os.replace`` would
    otherwise replace the link itself, silently severing a stowed/chezmoi'd
    file from its source). The temp file is created in the target's directory so
    ``os.replace`` is a rename within one filesystem, which is atomic. On any
    failure the temp file is removed and the original file is left untouched.
    """
    target = Path(os.path.realpath(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def file_lock(lock_path: Path) -> Iterator[None]:
    """Hold an exclusive advisory lock for the duration of the ``with`` block.

    Writers that use the same ``lock_path`` serialize against each other. The
    lock is advisory (only cooperating processes honor it) and process-level via
    ``flock`` on a dedicated lock file -- distinct open file descriptions
    mutually exclude even within one process, so threads serialize too.

    Best-effort: if ``flock`` is unavailable on the filesystem, the block still
    runs unserialized. Paired with ``atomic_write_text``, the file can never be
    truncated or read torn -- but unserialized concurrent writers CAN lose
    updates (one read-modify-write overwriting another's change), not merely
    "their own". On local filesystems (APFS, ext4, tmpfs) ``flock`` is reliable
    and this degradation does not occur; it only matters on exotic/network FS
    where ``flock`` is a no-op or errors.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = open(lock_path, "w")  # noqa: SIM115 -- released in finally
    try:
        with contextlib.suppress(OSError):
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()
