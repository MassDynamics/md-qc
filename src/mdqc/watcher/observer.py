from __future__ import annotations

import contextlib
import fnmatch
import logging
import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

from mdqc.config.defaults import (
    SCAN_INTERVAL_S,
    SUBFOLDER_SCAN_DEPTH,
    WATCH_FOLDER_UNREACHABLE_CHECKS,
)
from mdqc.types import Vendor

log = logging.getLogger(__name__)

DRIVE_FIXED = 3
DRIVE_REMOTE = 4

DetectedCallback = Callable[[Path, Vendor], None]
FolderStatusCallback = Callable[[Path, bool], None]
"""Called with (watch folder, reachable) when a folder is reported unreachable
or comes back after being reported."""

# A folder's state as the dashboard and tray show it.
FOLDER_CHECKING = "checking"
FOLDER_OK = "ok"
FOLDER_UNREACHABLE = "unreachable"


def _drive_type(path: Path) -> int | None:
    """Windows' GetDriveTypeW for the drive holding ``path``; None off Windows
    or for a path with no drive letter."""
    if sys.platform != "win32":
        return None
    drive = os.path.splitdrive(str(path))[0]
    if not drive or drive.startswith("\\\\"):
        return None
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        return int(kernel32.GetDriveTypeW(ctypes.c_wchar_p(drive + "\\")))
    except (AttributeError, OSError):
        return None


def is_unc_path(path: Path) -> bool:
    if str(path).startswith("\\\\"):
        return True
    return _drive_type(path) == DRIVE_REMOTE


def uses_native_events(path: Path) -> bool:
    """Whether to watch ``path`` with Windows' change notifications rather than
    by polling.

    Only on a local fixed disk. A mapped network drive that is still
    reconnecting reports no drive type at all, not "remote", and the native
    watcher on it waits two seconds for an answer and then raises: on
    2026-12-02 that stopped an agent at startup. So anything not known to be a
    local disk is polled.
    """
    if str(path).startswith("\\\\"):
        return False
    if sys.platform != "win32":
        return True
    return _drive_type(path) == DRIVE_FIXED


def _reachable(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


class _PatternHandler(FileSystemEventHandler):
    def __init__(
        self,
        watch_path: Path,
        vendor: Vendor,
        pattern: str,
        on_detected: DetectedCallback,
    ) -> None:
        self._watch_path = watch_path
        self._vendor = vendor
        self._pattern = pattern
        self._on_detected = on_detected

    def on_created(self, event: FileSystemEvent) -> None:
        self._maybe_emit(event)

    def on_moved(self, event: FileSystemEvent) -> None:
        target = getattr(event, "dest_path", None) or event.src_path
        self._dispatch(Path(target), event.is_directory)

    def _maybe_emit(self, event: FileSystemEvent) -> None:
        self._dispatch(Path(event.src_path), event.is_directory)

    def _dispatch(self, path: Path, is_directory: bool) -> None:
        if self._vendor.is_directory_artifact and not is_directory:
            return
        if not self._vendor.is_directory_artifact and is_directory:
            return
        if not fnmatch.fnmatch(path.name, self._pattern):
            return
        try:
            self._on_detected(path, self._vendor)
        except Exception:
            log.exception("on_detected callback failed for %s", path)


WatchSpec = tuple[Path, Vendor, str] | tuple[Path, Vendor, str, bool]
"""(watch folder, vendor, file pattern[, include subfolders])."""


def _walk(root: Path, vendor: Vendor, max_depth: int) -> list[Path]:
    """Every entry under ``root``, down to ``max_depth`` folders below it.

    A vendor's directory artifact (a Bruker ``.d``) is a run, not a folder to
    look inside, so the walk returns it and does not descend. Hidden folders
    are skipped.
    """
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        depth = len(here.relative_to(root).parts)
        keep = []
        for name in dirnames:
            child = here / name
            found.append(child)
            artifact = vendor.is_directory_artifact and child.suffix.lower() == ".d"
            if not artifact and not name.startswith(".") and depth < max_depth:
                keep.append(name)
        dirnames[:] = keep
        found.extend(here / name for name in filenames)
    return found


@dataclass
class _Folder:
    path: Path
    vendor: Vendor
    pattern: str
    subfolders: bool
    observer: Any = None
    failed_checks: int = 0
    state: str = FOLDER_CHECKING
    start_failed: bool = False


def _alive(observer: Any) -> bool:
    if not observer.is_alive():
        return False
    emitters = getattr(observer, "emitters", None) or ()
    return all(e.is_alive() for e in emitters)


def _stop_quietly(observer: Any) -> None:
    with contextlib.suppress(Exception):
        observer.stop()
    with contextlib.suppress(Exception):
        observer.join(timeout=2.0)


class WatchdogObserver:
    """Watches each instrument's folder, one folder at a time.

    A folder that can't be reached, or whose watcher won't start, never stops
    the others or the agent: it is checked again on every scan and its
    watcher started once it answers. A folder unreachable for
    ``WATCH_FOLDER_UNREACHABLE_CHECKS`` checks in a row is reported through
    ``on_folder_status``, and again when it comes back.
    """

    def __init__(
        self,
        paths: list[WatchSpec],
        on_detected: DetectedCallback,
        on_folder_status: FolderStatusCallback | None = None,
    ) -> None:
        self._folders = [
            _Folder(
                path=spec[0],
                vendor=spec[1],
                pattern=spec[2],
                subfolders=bool(spec[3]) if len(spec) > 3 else False,  # type: ignore[misc]
            )
            for spec in paths
        ]
        self._on_detected = on_detected
        self._on_folder_status = on_folder_status
        self._lock = threading.Lock()
        self._scan_timer: threading.Timer | None = None
        self._stop_event = threading.Event()

    # ── lifecycle ────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start watching. Never raises for a folder that is down."""
        for folder in self._folders:
            self._check(folder)
        self._schedule_scan()

    def stop(self) -> None:
        self._stop_event.set()
        if self._scan_timer is not None:
            self._scan_timer.cancel()
            self._scan_timer = None
        with self._lock:
            observers = [f.observer for f in self._folders if f.observer is not None]
            for f in self._folders:
                f.observer = None
        for observer in observers:
            with contextlib.suppress(Exception):
                observer.stop()
        for observer in observers:
            with contextlib.suppress(RuntimeError):
                observer.join(timeout=5.0)

    def folder_states(self) -> dict[Path, str]:
        """Each watch folder's state: checking, ok or unreachable."""
        with self._lock:
            return {f.path: f.state for f in self._folders}

    # ── per-folder health ────────────────────────────────────────────────────

    def _check(self, folder: _Folder) -> None:
        """Bring one folder's watcher in line with whether it can be reached."""
        if self._stop_event.is_set():
            return
        reachable = _reachable(folder.path)  # may block on a dead share; no lock held
        report: bool | None = None
        stale: Any = None
        with self._lock:
            if reachable:
                folder.failed_checks = 0
                if folder.state == FOLDER_UNREACHABLE:
                    report = True
                folder.state = FOLDER_OK
                if folder.observer is not None and not _alive(folder.observer):
                    stale, folder.observer = folder.observer, None
            else:
                folder.failed_checks += 1
                stale, folder.observer = folder.observer, None
                if (
                    folder.failed_checks >= WATCH_FOLDER_UNREACHABLE_CHECKS
                    and folder.state != FOLDER_UNREACHABLE
                ):
                    folder.state = FOLDER_UNREACHABLE
                    report = False
        if stale is not None:
            _stop_quietly(stale)
        if reachable and folder.observer is None:
            self._start_observer(folder)
        if report is not None:
            if report:
                log.info("watch_folder_reachable", extra={"path": str(folder.path)})
            else:
                log.warning(
                    "watch_folder_unreachable",
                    extra={"path": str(folder.path), "checks": folder.failed_checks},
                )
            if self._on_folder_status is not None:
                try:
                    self._on_folder_status(folder.path, report)
                except Exception:
                    log.exception("folder status callback failed for %s", folder.path)

    def _start_observer(self, folder: _Folder) -> None:
        """Start a watcher for a reachable folder: native on a local disk,
        polling otherwise, and polling if the native one won't start."""
        handler = _PatternHandler(folder.path, folder.vendor, folder.pattern, self._on_detected)
        kinds: list[Callable[[], Any]] = (
            [Observer, PollingObserver] if uses_native_events(folder.path) else [PollingObserver]
        )
        last_error: Exception | None = None
        for make in kinds:
            observer = make()
            try:
                observer.schedule(handler, str(folder.path), recursive=folder.subfolders)
                observer.start()
            except Exception as exc:  # watchdog raises queue.Empty, OSError, ...
                last_error = exc
                _stop_quietly(observer)
                continue
            with self._lock:
                if self._stop_event.is_set():
                    started = None
                else:
                    folder.observer, started = observer, observer
                    folder.start_failed = False
            if started is None:
                _stop_quietly(observer)
            return
        # The scan still picks up new files; say so once, not every scan.
        if not folder.start_failed:
            folder.start_failed = True
            log.warning(
                "watch_folder_start_failed",
                extra={"path": str(folder.path), "error": repr(last_error)},
            )

    # ── periodic scan ────────────────────────────────────────────────────────

    def _schedule_scan(self) -> None:
        if self._stop_event.is_set():
            return
        timer = threading.Timer(SCAN_INTERVAL_S, self._scan_tick)
        timer.daemon = True
        timer.start()
        self._scan_timer = timer

    def _scan_tick(self) -> None:
        for folder in self._folders:
            try:
                self._check(folder)
            except Exception:
                log.exception("watch folder check failed for %s", folder.path)
        try:
            self.full_scan()
        except Exception:
            log.exception("full_scan failed")
        self._schedule_scan()

    def full_scan(self) -> None:
        for folder in self._folders:
            if folder.state == FOLDER_UNREACHABLE or not _reachable(folder.path):
                continue
            try:
                entries = (
                    _walk(folder.path, folder.vendor, SUBFOLDER_SCAN_DEPTH)
                    if folder.subfolders
                    else list(folder.path.iterdir())
                )
            except OSError:
                continue
            for entry in entries:
                if folder.vendor.is_directory_artifact and not entry.is_dir():
                    continue
                if not folder.vendor.is_directory_artifact and not entry.is_file():
                    continue
                if not fnmatch.fnmatch(entry.name, folder.pattern):
                    continue
                try:
                    self._on_detected(entry, folder.vendor)
                except Exception:
                    log.exception("on_detected callback failed for %s", entry)
