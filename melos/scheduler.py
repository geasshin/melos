"""Daily background work, in the same process: mixes, radar, retention, covers, yt-dlp updates.

One thread wakes every minute and runs what is due. Each task records its last run in
the settings table, so a restart does not repeat the day's work. A failing task is
logged and retried at the next due time; it never stops the others.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from . import db

log = logging.getLogger("melos.scheduler")

TICK_SECONDS = 60
RADAR_EVERY = timedelta(hours=20)
RADAR_EARLIEST_HOUR = 3  # local time: the "nightly" check
YTDLP_EVERY = timedelta(days=7)


def local_day() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class Scheduler(threading.Thread):
    def __init__(self, app, first_delay: float = 8.0):
        super().__init__(name="melos-scheduler", daemon=True)
        self.app = app
        self.first_delay = first_delay
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        if self._halt.wait(self.first_delay):
            return
        while not self._halt.is_set():
            self.tick()
            self._halt.wait(TICK_SECONDS)

    # Each task is isolated: one failure never blocks the others.
    def tick(self) -> None:
        for name, fn in (("mixes", self._mixes), ("radar", self._radar), ("retention", self._retention),
                         ("covers", self._covers), ("ytdlp", self._ytdlp)):
            try:
                fn()
            except Exception as exc:
                log.warning("scheduled task %s failed: %s", name, exc, exc_info=True)

    def _get(self, key: str):
        with self.app.db() as conn:
            return db.get_setting(conn, key)

    def _set(self, key: str, value) -> None:
        with self.app.db() as conn:
            db.set_setting(conn, key, value)

    def _mixes(self) -> None:
        from . import mixes
        mixes.ensure_today(self.app)

    def _radar(self) -> None:
        if not self.app.config.network:
            return
        last = _parse(self._get("sched:radar_check_at"))
        now = datetime.now(timezone.utc)
        due = last is None or (now - last >= RADAR_EVERY and datetime.now().hour >= RADAR_EARLIEST_HOUR)
        if not due:
            return
        from . import follows
        follows.check_all(self.app)
        self._set("sched:radar_check_at", db.now_iso())

    def _retention(self) -> None:
        day = local_day()
        if self._get("sched:retention_day") == day:
            return
        from . import follows
        follows.apply_retention(self.app)
        self._set("sched:retention_day", day)

    def _covers(self) -> None:
        day = local_day()
        if self._get("sched:covers_day") == day:
            return
        from . import covers
        covers.prune_library_covers(self.app)
        self._set("sched:covers_day", day)

    def _ytdlp(self) -> None:
        if not self.app.config.network:
            return
        last = _parse(self._get("sched:ytdlp_check_at"))
        if last is not None and datetime.now(timezone.utc) - last < YTDLP_EVERY:
            return
        from . import settings
        settings.auto_update_ytdlp(self.app)
        self._set("sched:ytdlp_check_at", db.now_iso())


def run_once(app) -> None:
    """Run every due task now (used by tests and by a manual trigger)."""
    Scheduler(app, first_delay=0).tick()

