"""Tests for atomic writes and file locking."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import gir.atomicio as atomicio

if TYPE_CHECKING:
    from pathlib import Path


class TestAtomicWriteText:
    def test_creates_file(self, tmp_path: Path) -> None:
        p = tmp_path / "out.txt"
        atomicio.atomic_write_text(p, "hello\n")
        assert p.read_text() == "hello\n"

    def test_overwrites_existing(self, tmp_path: Path) -> None:
        p = tmp_path / "out.txt"
        p.write_text("old")
        atomicio.atomic_write_text(p, "new")
        assert p.read_text() == "new"

    def test_creates_parent_dirs(self, tmp_path: Path) -> None:
        p = tmp_path / "a" / "b" / "out.txt"
        atomicio.atomic_write_text(p, "x")
        assert p.read_text() == "x"

    def test_writes_through_symlink(self, tmp_path: Path) -> None:
        # os.replace would sever a symlink; we must write through to the target
        # (a stowed/chezmoi'd settings.json must stay linked to its source).
        real = tmp_path / "real.json"
        real.write_text("old")
        link = tmp_path / "link.json"
        link.symlink_to(real)
        atomicio.atomic_write_text(link, "new")
        assert link.is_symlink()  # link preserved
        assert real.read_text() == "new"  # target updated through the link
        assert link.read_text() == "new"

    def test_no_temp_files_left_behind(self, tmp_path: Path) -> None:
        # Use a dedicated dir (the isolated_home fixture populates tmp_path).
        d = tmp_path / "sub"
        d.mkdir()
        p = d / "out.txt"
        atomicio.atomic_write_text(p, "x")
        assert list(d.iterdir()) == [p]


class TestFileLock:
    def test_serializes_concurrent_writers(self, tmp_path: Path) -> None:
        # Without the lock, a read-modify-write counter loses updates under
        # threads. With it, every increment survives.
        counter = tmp_path / "counter.txt"
        counter.write_text("0")
        lock = tmp_path / "counter.lock"
        threads_n, per_thread = 8, 50

        def worker() -> None:
            for _ in range(per_thread):
                with atomicio.file_lock(lock):
                    n = int(counter.read_text())
                    atomicio.atomic_write_text(counter, str(n + 1))

        threads = [threading.Thread(target=worker) for _ in range(threads_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert int(counter.read_text()) == threads_n * per_thread

    def test_lock_released_after_block(self, tmp_path: Path) -> None:
        lock = tmp_path / "x.lock"
        with atomicio.file_lock(lock):
            pass
        # Re-acquiring must not block or raise.
        with atomicio.file_lock(lock):
            pass
