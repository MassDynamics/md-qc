"""A watch folder that is down must never stop the agent, and the user is told
when one goes and when it comes back.

A field report, 2026-12-02: the agent started while a mapped network drive was still
reconnecting. Windows reported no drive type for it, so it got the native
change watcher, which waited two seconds, raised ``queue.Empty`` and stopped
the whole agent.
"""

from __future__ import annotations

import queue
import string
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from watchdog.observers.polling import PollingObserver

from mdqc.config.schema import InstrumentConfig
from mdqc.ipc.client import StatusReport
from mdqc.types import Vendor
from mdqc.watcher import observer as obs_mod
from mdqc.watcher.observer import (
    FOLDER_CHECKING,
    FOLDER_OK,
    FOLDER_UNREACHABLE,
    WatchdogObserver,
    uses_native_events,
)

# ─── which watcher ───────────────────────────────────────────────────────────


def test_a_unc_path_is_polled() -> None:
    assert not uses_native_events(Path(r"\\server\share\QC"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive types")
def test_a_local_disk_gets_native_events(tmp_path: Path) -> None:
    assert uses_native_events(tmp_path)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive types")
def test_a_drive_letter_that_is_not_there_is_polled() -> None:
    """A mapped drive still reconnecting looks like this: no drive type at all."""
    import os

    free = next(c for c in reversed(string.ascii_uppercase) if not os.path.exists(f"{c}:\\"))
    assert not uses_native_events(Path(f"{free}:\\Data\\MD_QC_Watch"))


# ─── a watcher that won't start ──────────────────────────────────────────────


class _NativeThatTimesOut:
    """The native watcher as it failed on 2026-12-02."""

    def __init__(self) -> None:
        self.stopped = False

    def schedule(self, *_a: Any, **_k: Any) -> None:
        pass

    def start(self) -> None:
        raise queue.Empty

    def stop(self) -> None:
        self.stopped = True

    def join(self, timeout: float | None = None) -> None:
        pass


def _watch(tmp_path: Path, **kw: Any) -> WatchdogObserver:
    return WatchdogObserver([(tmp_path, Vendor.THERMO, "*.raw")], on_detected=lambda p, v: None, **kw)


def test_a_native_watcher_that_times_out_falls_back_to_polling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(obs_mod, "Observer", _NativeThatTimesOut)
    monkeypatch.setattr(obs_mod, "uses_native_events", lambda _p: True)
    w = _watch(tmp_path)
    w.start()  # used to raise queue.Empty and take the agent down
    try:
        assert isinstance(w._folders[0].observer, PollingObserver)
        assert w.folder_states() == {tmp_path: FOLDER_OK}
    finally:
        w.stop()


def test_when_no_watcher_starts_the_agent_carries_on_and_the_scan_still_finds_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(obs_mod, "Observer", _NativeThatTimesOut)
    monkeypatch.setattr(obs_mod, "PollingObserver", _NativeThatTimesOut)
    monkeypatch.setattr(obs_mod, "uses_native_events", lambda _p: True)
    (tmp_path / "SSC_r01.raw").write_bytes(b"x")
    seen: list[Path] = []
    w = WatchdogObserver([(tmp_path, Vendor.THERMO, "*.raw")], on_detected=lambda p, v: seen.append(p))
    w.start()
    try:
        assert w._folders[0].observer is None
        w.full_scan()
        assert seen == [tmp_path / "SSC_r01.raw"]
    finally:
        w.stop()


# ─── a folder that goes and comes back ───────────────────────────────────────


def test_an_unreachable_folder_is_reported_once_after_two_checks_and_again_when_back(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "share"
    reports: list[tuple[Path, bool]] = []
    w = WatchdogObserver(
        [(folder, Vendor.THERMO, "*.raw")],
        on_detected=lambda p, v: None,
        on_folder_status=lambda p, ok: reports.append((p, ok)),
    )
    w.start()  # folder missing: no exception
    try:
        assert w.folder_states() == {folder: FOLDER_CHECKING}
        assert reports == []

        w._check(w._folders[0])
        assert w.folder_states() == {folder: FOLDER_UNREACHABLE}
        assert reports == [(folder, False)]

        w._check(w._folders[0])
        assert reports == [(folder, False)], "told once per outage, not every scan"

        folder.mkdir()
        w._check(w._folders[0])
        assert w.folder_states() == {folder: FOLDER_OK}
        assert reports == [(folder, False), (folder, True)]
        assert w._folders[0].observer is not None
    finally:
        w.stop()


def test_a_single_failed_check_is_a_blip_and_stays_quiet(tmp_path: Path) -> None:
    folder = tmp_path / "share"
    folder.mkdir()
    reports: list[bool] = []
    w = WatchdogObserver(
        [(folder, Vendor.THERMO, "*.raw")],
        on_detected=lambda p, v: None,
        on_folder_status=lambda p, ok: reports.append(ok),
    )
    w.start()
    try:
        folder.rmdir()
        w._check(w._folders[0])
        assert w.folder_states() == {folder: FOLDER_OK}
        folder.mkdir()
        w._check(w._folders[0])
        assert reports == []
    finally:
        w.stop()


def test_the_scan_skips_a_folder_reported_unreachable(tmp_path: Path) -> None:
    w = _watch(tmp_path / "gone")
    w._folders[0].state = FOLDER_UNREACHABLE
    w.full_scan()  # no exception, nothing scanned


def test_a_watcher_that_died_is_started_again(tmp_path: Path) -> None:
    """A dropped share stops watchdog's emitter; the next check restarts it."""
    seen: list[Path] = []
    w = WatchdogObserver([(tmp_path, Vendor.THERMO, "*.raw")], on_detected=lambda p, v: seen.append(p))
    w.start()
    try:
        first = w._folders[0].observer
        first.stop()
        first.join(timeout=5)
        w._check(w._folders[0])
        second = w._folders[0].observer
        assert second is not None and second is not first and second.is_alive()
        (tmp_path / "after.raw").write_bytes(b"x")
        for _ in range(50):
            if seen:
                break
            time.sleep(0.1)
        assert tmp_path / "after.raw" in seen
    finally:
        w.stop()


# ─── what the agent reports ──────────────────────────────────────────────────


def test_the_status_names_each_instrument_s_folder_state(tmp_path: Path) -> None:
    from mdqc.service.lifecycle import watch_folder_states

    a, b = tmp_path / "a", tmp_path / "b"
    insts = [
        InstrumentConfig(id="8600 LR", vendor=Vendor.SCIEX, watch_path=a, file_pattern="*.wiff", template="t.sky"),
        InstrumentConfig(id="Astral", vendor=Vendor.THERMO, watch_path=b, file_pattern="*.raw", template="t.sky"),
    ]
    observer = SimpleNamespace(folder_states=lambda: {a: FOLDER_UNREACHABLE, b: FOLDER_OK})
    state = SimpleNamespace(observer=observer, cfg=SimpleNamespace(instruments=insts))
    assert watch_folder_states(state) == [  # type: ignore[arg-type]
        {"instrument_id": "8600 LR", "path": str(a), "state": "unreachable"},
        {"instrument_id": "Astral", "path": str(b), "state": "ok"},
    ]
    assert watch_folder_states(SimpleNamespace(observer=None, cfg=None)) == []  # type: ignore[arg-type]


def test_the_status_report_carries_the_folder_states() -> None:
    folders = [{"instrument_id": "8600 LR", "path": "J:\\QC", "state": "unreachable"}]
    report = StatusReport.from_dict({"watch_folders": folders})
    assert report.watch_folders == folders
    assert StatusReport.from_dict(report.to_dict()).watch_folders == folders
    assert StatusReport.from_dict({}).watch_folders == [], "an older agent sends none"
