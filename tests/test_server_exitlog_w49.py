"""W49-3 (order N9a2244): the EW server leaves one EXIT line with the reason in
server-exit.log; the loop tick notes a down server from it. tmp_path only."""

import os
import signal
import sys
from pathlib import Path

import pytest

from server.ew import exitlog

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import loop_server  # noqa: E402


def _run(tmp_path, **kw):
    return exitlog.Run(tmp_path / "ops" / "runtime" / "server-exit.log", pid=4242,
                       now=lambda: "2026-12-04T21:00:00", install_signals=False,
                       **{"by": "test", **kw})


def _lines(tmp_path):
    return (tmp_path / "ops" / "runtime" / "server-exit.log").read_text().splitlines()


def test_clean_run_leaves_start_and_exit(tmp_path):
    with _run(tmp_path):
        pass
    assert _lines(tmp_path) == [
        "2026-12-04T21:00:00 START pid=4242 by=test",
        "2026-12-04T21:00:00 EXIT pid=4242 start=2026-12-04T21:00:00 reason=clean"]


def test_w50_start_line_carries_by_and_unbound_process_writes_nothing(tmp_path):
    """W50-EW-5: by= on START (env EW_STARTED_BY, else ppid); no bind = no lines."""
    with _run(tmp_path, bound=lambda: False):
        pass
    assert not (tmp_path / "ops" / "runtime" / "server-exit.log").exists()
    with _run(tmp_path, by="logon task", bound=lambda: True):
        pass
    assert _lines(tmp_path)[0].endswith("START pid=4242 by=logon_task")
    r = exitlog.Run(tmp_path / "y.log", install_signals=False)
    assert r.by.startswith(("ppid", "")) and " " not in r.by
    # the loop still reads a START line that carries by=
    (tmp_path / "ops" / "runtime" / "server-exit.log").write_text(
        "2026-12-04T21:00:00 START pid=4242 by=launch.py\n")
    assert "pid 4242" in loop_server.down_note(tmp_path, lambda pid: False)


def test_exception_path_records_reason_and_propagates(tmp_path):
    with pytest.raises(RuntimeError):
        with _run(tmp_path):
            raise RuntimeError("boom " + chr(233))
    last = _lines(tmp_path)[-1]
    assert "EXIT pid=4242" in last and "reason=exception RuntimeError: boom ?" in last
    assert last.isascii() and len(_lines(tmp_path)) == 2


def test_requested_stop_is_swallowed_with_signal_name(tmp_path):
    with _run(tmp_path):
        raise exitlog.Stopped("SIGTERM")
    assert _lines(tmp_path)[-1].endswith("reason=signal SIGTERM")


def test_caller_reason_for_swallowed_keyboard_interrupt(tmp_path):
    with _run(tmp_path) as run:
        run.reason = "KeyboardInterrupt"
    assert _lines(tmp_path)[-1].endswith("reason=KeyboardInterrupt")


def test_dangling_start_is_closed_as_killed_at_next_start(tmp_path):
    (tmp_path / "ops" / "runtime").mkdir(parents=True)
    (tmp_path / "ops" / "runtime" / "server-exit.log").write_text(
        "2026-12-03T08:00:00 START pid=77\n")
    with _run(tmp_path):
        pass
    lines = _lines(tmp_path)
    assert lines[1].startswith("2026-12-04T21:00:00 EXIT pid=77 start=2026-12-03T08:00:00 "
                               "reason=killed")
    assert len(lines) == 4


@pytest.mark.skipif(not hasattr(signal, "SIGBREAK") and os.name == "nt", reason="no signal")
def test_signal_handler_raises_stopped(tmp_path):
    r = exitlog.Run(tmp_path / "x.log", install_signals=False)
    with pytest.raises(exitlog.Stopped) as e:
        r._handler(signal.SIGTERM, None)
    assert str(e.value) == "SIGTERM"


def test_loop_notes_down_server_from_log(tmp_path):
    with _run(tmp_path):
        pass
    note = loop_server.down_note(tmp_path, lambda pid: True)
    assert note == "EW server down since 2026-12-04T21:00:00: clean"


def test_loop_notes_dead_pid_without_exit_line_and_quiet_when_alive(tmp_path):
    (tmp_path / "ops" / "runtime").mkdir(parents=True)
    (tmp_path / "ops" / "runtime" / "server-exit.log").write_text(
        "2026-12-04T21:00:00 START pid=4242\n")
    assert "pid 4242" in loop_server.down_note(tmp_path, lambda pid: False)
    assert loop_server.down_note(tmp_path, lambda pid: True) is None
    assert loop_server.down_note(tmp_path / "nowhere", lambda pid: False) is None
