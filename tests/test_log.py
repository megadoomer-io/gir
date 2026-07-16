"""Tests for decision logging."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import gir.log as log_mod

if TYPE_CHECKING:
    import pytest


class TestLogDecision:
    def test_writes_jsonl(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="allow",
            rule="default",
            command="git status",
        )
        with open(log_file) as f:
            lines = f.readlines()
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["tool"] == "Bash"
        assert entry["decision"] == "allow"
        assert entry["rule"] == "default"
        assert entry["command"] == "git status"
        assert "ts" in entry
        assert "cwd" in entry

    def test_appends_multiple(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        for i in range(3):
            log_mod.log_decision(
                log_file=log_file,
                tool="Bash",
                decision="allow",
                rule="default",
                command=f"cmd-{i}",
            )
        with open(log_file) as f:
            lines = f.readlines()
        assert len(lines) == 3

    def test_creates_parent_dirs(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "deep" / "nested" / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="allow",
            rule="default",
        )
        with open(log_file) as f:
            lines = f.readlines()
        assert len(lines) == 1

    def test_file_path_field(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Edit",
            decision="deny",
            rule="block:secrets",
            file_path="/app/.env",
        )
        entry = json.loads(Path(log_file).read_text().splitlines()[0])
        assert entry["file_path"] == "/app/.env"
        assert "command" not in entry

    def test_segments_only_when_compound(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="allow",
            rule="default",
            segments=["git status"],
        )
        entry = json.loads(Path(log_file).read_text().splitlines()[0])
        assert "segments" not in entry

    def test_segments_included_when_multiple(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="allow",
            rule="default",
            segments=["cd /tmp", "git status"],
        )
        entry = json.loads(Path(log_file).read_text().splitlines()[0])
        assert entry["segments"] == ["cd /tmp", "git status"]

    def test_context_field(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="ask",
            rule="context:production",
            context="production",
        )
        entry = json.loads(Path(log_file).read_text().splitlines()[0])
        assert entry["context"] == "production"

    def test_duration_ms(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="allow",
            rule="default",
            duration_ms=3.14159,
        )
        entry = json.loads(Path(log_file).read_text().splitlines()[0])
        assert entry["duration_ms"] == 3.1

    def test_long_command_truncated(self, tmp_path: Path) -> None:
        log_file = str(tmp_path / "test.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="Bash",
            decision="recorded",
            rule="post:^x\\b",
            command="A" * 5000,
        )
        entry = json.loads(Path(log_file).read_text().splitlines()[0])
        assert entry["command"].endswith("... (truncated)")
        assert len(entry["command"]) < 600

    def test_tilde_expansion(self, isolated_home: Path) -> None:
        """Verify ~ expands to the fake home, not the real one."""
        log_mod.log_decision(
            log_file="~/.config/gir/tilde-test.jsonl",
            tool="Bash",
            decision="allow",
            rule="default",
        )
        assert (isolated_home / ".config" / "gir" / "tilde-test.jsonl").exists()

    def test_readonly_dir_no_crash(self) -> None:
        log_mod.log_decision(
            log_file="/proc/nonexistent/test.jsonl",
            tool="Bash",
            decision="allow",
            rule="default",
        )


class TestRotateLog:
    def test_no_rotation_under_limit(self, tmp_path: Path) -> None:
        p = tmp_path / "log.jsonl"
        p.write_text("a\nb\nc\n")
        log_mod.rotate_log(p, max_bytes=1_000_000, keep_lines=2)
        assert p.read_text() == "a\nb\nc\n"

    def test_rotates_over_limit_keeps_tail(self, tmp_path: Path) -> None:
        p = tmp_path / "log.jsonl"
        p.write_text("".join(f"line-{i}\n" for i in range(100)))
        # max_bytes big enough for 5 lines, so keep_lines is the binding limit.
        log_mod.rotate_log(p, max_bytes=50, keep_lines=5)
        lines = p.read_text().splitlines()
        assert lines == ["line-95", "line-96", "line-97", "line-98", "line-99"]

    def test_byte_budget_trims_below_keep_lines_and_converges(self, tmp_path: Path) -> None:
        # Lines are large: keep_lines would retain more than max_bytes allows,
        # so rotation must drop further and the result must fit the budget.
        p = tmp_path / "log.jsonl"
        p.write_text("".join(("x" * 100 + f"-{i}\n") for i in range(20)))
        log_mod.rotate_log(p, max_bytes=250, keep_lines=15)
        data = p.read_text()
        assert len(data.encode()) <= 250
        lines = data.splitlines()
        assert len(lines) < 15  # byte budget forced fewer than keep_lines
        assert lines[-1].endswith("-19")  # newest line retained
        # Idempotent: a second pass over the now-small file is a no-op.
        before = p.read_text()
        log_mod.rotate_log(p, max_bytes=250, keep_lines=15)
        assert p.read_text() == before

    def test_keeps_newest_line_even_if_over_budget(self, tmp_path: Path) -> None:
        # The floor: never discard the most recent record, even if it alone
        # exceeds max_bytes.
        p = tmp_path / "log.jsonl"
        p.write_text("small\n" + "x" * 500 + "\n")
        log_mod.rotate_log(p, max_bytes=50, keep_lines=5)
        lines = p.read_text().splitlines()
        assert lines == ["x" * 500]

    def test_missing_file_no_crash(self, tmp_path: Path) -> None:
        log_mod.rotate_log(tmp_path / "nope.jsonl", max_bytes=1, keep_lines=1)

    def test_log_decision_triggers_rotation(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # Small threshold so the prior content rotates on next append; big enough
        # that KEEP_LINES (not the byte budget) is what binds.
        log_file = str(tmp_path / "log.jsonl")
        (tmp_path / "log.jsonl").write_text("".join(f"old-{i}\n" for i in range(50)))
        monkeypatch.setattr(log_mod, "MAX_LOG_BYTES", 200)
        monkeypatch.setattr(log_mod, "KEEP_LINES", 3)
        log_mod.log_decision(log_file=log_file, tool="Bash", decision="recorded", rule="post:^git\\b")
        lines = Path(log_file).read_text().splitlines()
        # 3 kept from the old tail + 1 new line.
        assert len(lines) == 4
        assert lines[-1].startswith('{"ts"')


class TestConcurrentLogging:
    def test_no_lines_dropped_under_threads(self, tmp_path: Path) -> None:
        # Rotate+append run under a lock, so concurrent hooks don't drop lines.
        log_file = str(tmp_path / "log.jsonl")
        threads_n, per_thread = 8, 25

        def worker() -> None:
            for _ in range(per_thread):
                log_mod.log_decision(log_file=log_file, tool="Bash", decision="recorded", rule="post:^x\\b")

        threads = [threading.Thread(target=worker) for _ in range(threads_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        lines = [ln for ln in Path(log_file).read_text().splitlines() if ln]
        assert len(lines) == threads_n * per_thread
        for ln in lines:
            json.loads(ln)  # every line is intact JSON
