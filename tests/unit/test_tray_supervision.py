"""The tray keeps the agent running and passes on watch-folder outages.

A field report, 2026-12-02: after a crash the agent could only be brought back from a
command prompt. Every tray item was greyed out and nothing restarted it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from mdqc.ipc.runtime import RuntimeFile, RuntimeInfo
from mdqc.tray import AgentSupervisor, TrayApp

# ─── the decision ────────────────────────────────────────────────────────────


def _sup() -> AgentSupervisor:
    return AgentSupervisor(grace_s=30, start_timeout_s=90, max_restarts=3, window_s=600)


def test_a_crashed_agent_is_restarted_after_the_grace_period() -> None:
    s = _sup()
    assert s.observe(up=True, runtime_present=True, now=0) is None
    assert s.observe(up=False, runtime_present=True, now=10) is None
    assert s.observe(up=False, runtime_present=True, now=30) is None
    assert s.observe(up=False, runtime_present=True, now=40) == "restart"
    # One start at a time: it gets start_timeout_s to come up.
    assert s.observe(up=False, runtime_present=True, now=100) is None
    assert s.observe(up=True, runtime_present=True, now=110) == "recovered"
    assert s.observe(up=True, runtime_present=True, now=120) is None


def test_a_clean_stop_is_left_alone() -> None:
    """mdqc stop, an upgrade or an uninstall removes the runtime file."""
    s = _sup()
    s.observe(up=True, runtime_present=True, now=0)
    for t in range(10, 2000, 10):
        assert s.observe(up=False, runtime_present=False, now=t) is None


def test_a_dashboard_restart_gets_time_to_come_back_by_itself() -> None:
    s = _sup()
    s.observe(up=True, runtime_present=True, now=0)
    assert s.observe(up=False, runtime_present=True, now=10) is None
    assert s.observe(up=False, runtime_present=True, now=20) is None
    assert s.observe(up=True, runtime_present=True, now=30) is None, "not a recovery we caused"


def test_it_gives_up_after_three_restarts_in_ten_minutes_and_says_so_once() -> None:
    s = _sup()
    actions = [s.observe(up=False, runtime_present=True, now=t) for t in range(0, 600, 10)]
    assert actions.count("restart") == 3
    assert actions.count("gave_up") == 1
    assert actions.index("gave_up") > max(i for i, a in enumerate(actions) if a == "restart")


def test_start_agent_from_the_menu_gives_a_fresh_allowance() -> None:
    s = _sup()
    for t in range(0, 600, 10):
        s.observe(up=False, runtime_present=True, now=t)
    s.manual_start(now=600)
    assert s.observe(up=False, runtime_present=True, now=650) is None  # its own start, waiting
    assert s.observe(up=False, runtime_present=True, now=700) is None  # grace begins
    assert s.observe(up=False, runtime_present=True, now=730) == "restart"


# ─── the tray acting on it ───────────────────────────────────────────────────


class _Notifier:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, bool]] = []

    def notify(self, title: str, body: str, *, sound: bool = False) -> None:
        self.calls.append((title, body, sound))


class _Client:
    def __init__(self) -> None:
        self.up = True
        self.folders: list[dict[str, str]] = []

    def get_status(self) -> Any:
        if not self.up:
            raise ConnectionError("refused")
        return SimpleNamespace(pending_count=0, watch_folders=list(self.folders))

    def close(self) -> None:
        pass


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _tray(tmp_path: Path, *, supervise: bool = True) -> tuple[TrayApp, _Client, _Notifier, list[int], _Clock]:
    rf = RuntimeFile(path=tmp_path / "runtime.json")
    rf.write(RuntimeInfo(port=1, token="t", pid=1, started_at=datetime.now(UTC)))
    client, notifier, starts, clock = _Client(), _Notifier(), [], _Clock()
    app = TrayApp(
        runtime_poll_timeout_s=0.01,
        notifier=notifier,  # type: ignore[arg-type]
        runtime_file=rf,
        client_factory=lambda _i: client,  # type: ignore[arg-type, return-value]
        starter=lambda: starts.append(1),
        supervise=supervise,
        clock=clock,
    )
    info = rf.read()
    assert info is not None
    app._set_client(info)
    return app, client, notifier, starts, clock


def _tick(app: TrayApp, clock: _Clock, t: float) -> None:
    clock.t = t
    app._status_tick()


def _wait_for(pred: Any) -> None:
    import time

    for _ in range(100):
        if pred():
            return
        time.sleep(0.01)


def test_the_tray_restarts_a_crashed_agent_and_says_so(tmp_path: Path) -> None:
    app, client, notifier, starts, clock = _tray(tmp_path)
    _tick(app, clock, 0)
    client.up = False
    _tick(app, clock, 10)
    assert app._service_available is False, "Start agent shows while it's down"
    _tick(app, clock, 40)
    _wait_for(lambda: starts)
    assert starts == [1]
    assert notifier.calls[-1][0] == "MD QC agent stopped"
    client.up = True
    _tick(app, clock, 60)
    assert notifier.calls[-1][0] == "MD QC agent running again"


def test_the_tray_does_not_restart_when_the_windows_service_runs_the_agent(tmp_path: Path) -> None:
    app, client, notifier, starts, clock = _tray(tmp_path, supervise=False)
    client.up = False
    for t in range(0, 300, 10):
        _tick(app, clock, t)
    assert starts == [] and notifier.calls == []


def test_start_agent_in_the_menu_starts_it(tmp_path: Path) -> None:
    app, client, _notifier, starts, clock = _tray(tmp_path)
    client.up = False
    _tick(app, clock, 0)
    app._on_start_agent(None, None)
    _wait_for(lambda: starts)
    assert starts == [1]


def test_a_watch_folder_outage_is_one_notice_down_and_one_back(tmp_path: Path) -> None:
    app, client, notifier, _starts, clock = _tray(tmp_path)
    down = {"instrument_id": "8600 LR", "path": "J:\\MD_QC_Watch", "state": "unreachable"}
    client.folders = [down]
    _tick(app, clock, 0)
    _tick(app, clock, 10)
    assert [c[0] for c in notifier.calls] == ["8600 LR: watch folder unreachable"]
    assert "J:\\MD_QC_Watch" in notifier.calls[0][1]
    assert notifier.calls[0][2] is True
    # A restarted agent reads "checking" until it settles: not a recovery.
    client.folders = [dict(down, state="checking")]
    _tick(app, clock, 20)
    assert len(notifier.calls) == 1
    client.folders = [dict(down, state="ok")]
    _tick(app, clock, 30)
    assert [c[0] for c in notifier.calls] == [
        "8600 LR: watch folder unreachable",
        "8600 LR: watch folder back",
    ]
