"""Daily background work, in the same process: mixes, discoveries, radar, retention, covers, the
measured loudness of each track, lyrics, the weekly backup, yt-dlp and the Melos version check.

One thread wakes every minute and runs what is due. Each task records its last run in
the settings table, so a restart does not repeat the day's work. A failing task is
logged and retried at the next due time; it never stops the others.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import db

log = logging.getLogger("melos.scheduler")

TICK_SECONDS = 60
RADAR_EVERY = timedelta(hours=20)
RADAR_EARLIEST_HOUR = 3  # local time: the "nightly" check
YTDLP_EVERY = timedelta(days=7)
UPDATE_EVERY = timedelta(hours=4)
UPDATE_EARLIEST_HOUR = 11  # local time: the version check starts, then repeats through the day
UPDATE_CHECK_SETTING = "sched:update_check_at"      # last attempt, successful or not
UPDATE_OK_SETTING = "sched:update_check_ok_at"      # last attempt that came back clean
# One archive a week, five kept (backup.DEFAULT_KEEP). A failed archive waits six hours before
# the next attempt: a broken disk must not retry every minute, nor skip a whole week.
BACKUP_EVERY = timedelta(days=7)
BACKUP_RETRY = timedelta(hours=6)
BACKUP_ATTEMPT_SETTING = "sched:auto_backup_at"     # last attempt, successful or not
BACKUP_OK_SETTING = "sched:auto_backup_ok_at"       # last archive that was written
# Découvertes : une sélection par semaine ISO, construite le lundi. Paroles : une passe
# d'indexation bornée au premier démarrage, puis un titre aimé par réveil (lyrics.sweep).
DISCOVERIES_SETTING = "sched:discoveries_week"
DISCOVERIES_WEEKDAY = 0  # lundi
LYRICS_INDEX_SETTING = "sched:lyrics_index_at"
LYRICS_INDEX_CURSOR = "sched:lyrics_index_after"   # reprise d'une passe d'indexation
LYRICS_SWEEP_SETTING = "sched:lyrics_sweep_after"



def local_day() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _read_setting(app, key: str):
    with app.db() as conn:
        return db.get_setting(conn, key)


def _write_setting(app, key: str, value) -> None:
    with app.db() as conn:
        db.set_setting(conn, key, value)


def _local_time(now: datetime | None = None) -> datetime:
    """The local clock; tests pass a fixed naive local time, production leaves it out."""
    moment = now or datetime.now()
    return moment.astimezone() if moment.tzinfo is None else moment


def check_due(app, now: datetime | None = None) -> bool:
    """Should the version check run now?

    Network on, then `auto_update_check` on, then at most one check every four hours, from
    11 h local: the first one runs at the next tick (a fresh install learns about releases at
    once), later ones wait for the earliest hour and four hours since the last attempt, so a
    release published during the day is seen the same day. A failed attempt counts as an
    attempt, so an offline Mac is not polled every minute. `now` is a local time, injected by
    tests; the recorded timestamps stay UTC.
    """
    if not getattr(app.config, "network", True):
        return False
    from . import settings
    with app.db() as conn:
        if not settings.auto_update_check(conn):
            return False
        last = _parse(db.get_setting(conn, UPDATE_CHECK_SETTING))
    if last is None:
        return True
    local = _local_time(now)
    if local.hour < UPDATE_EARLIEST_HOUR:
        return False
    return local.astimezone(timezone.utc) - last >= UPDATE_EVERY


def _remember_check(app, at: datetime, ok: bool) -> None:
    """Record the attempt; the success stamp only moves when the check came back clean."""
    stamp = at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with app.db() as conn:
        db.set_setting(conn, UPDATE_CHECK_SETTING, stamp)
        if ok:
            db.set_setting(conn, UPDATE_OK_SETTING, stamp)


def run_update_check(app, now: datetime | None = None) -> bool:
    """Version task body: ask GitHub when due (four-hourly from 11 h), never install, never raise.

    Returns True when a check was attempted. A network error is logged at INFO and recorded
    as an attempt only: `sched:update_check_ok_at` never moves on a failure, so an offline
    day cannot pass for a successful check. Installing stays a click in Réglages › Version.
    """
    if not check_due(app, now=now):
        return False
    from . import updates
    at = _local_time(now)
    try:
        result = updates.check(app, force=True)
    except Exception as exc:  # noqa: BLE001 - a scheduled task never takes the server down
        log.info("update check skipped: %s", exc)
        _remember_check(app, at, ok=False)
        return True
    error = result.get("error") if isinstance(result, dict) else "réponse inattendue"
    if error:
        log.info("update check: %s", error)
        _remember_check(app, at, ok=False)
        return True
    _remember_check(app, at, ok=True)
    if result.get("available"):
        log.info("Melos %s is available (current %s)", result.get("latest"), result.get("current"))
    return True


def _utc(now: datetime | None = None) -> datetime:
    """The instant a task sees: tests pass an aware or naive UTC moment, production none."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def backup_due(app, now: datetime | None = None) -> bool:
    """Should the weekly archive run now?

    Setting `auto_backup` on (default), then no successful archive in the last seven days.
    A failed attempt is remembered and waits `BACKUP_RETRY` (six hours) before the next try,
    so a full disk neither retries every minute nor skips a whole week. `now` is injected by
    tests; recorded stamps stay UTC.
    """
    from . import settings
    with app.db() as conn:
        if not settings.auto_backup(conn):
            return False
        last_ok = _parse(db.get_setting(conn, BACKUP_OK_SETTING))
        last_try = _parse(db.get_setting(conn, BACKUP_ATTEMPT_SETTING))
    moment = _utc(now)
    if last_ok is not None and moment - last_ok < BACKUP_EVERY:
        return False
    if last_try is not None and moment - last_try < BACKUP_RETRY:
        return False
    return True


BACKUP_FAILED_NOTICE = "backup_failed"


def run_auto_backup(app, now: datetime | None = None) -> bool:
    """Weekly task body: write an archive and prune to five, never raise.

    Returns True when an attempt was made. A failure only records the attempt: the success
    stamp never moves, so the next due time is six hours later, not the following week.
    """
    if not backup_due(app, now=now):
        return False
    from . import backup
    at = _stamp(_utc(now))
    try:
        backup.export(app)
        backup.prune(app)
    except Exception as exc:  # noqa: BLE001 - a scheduled task never takes the server down
        log.warning("auto backup failed: %s", exc)
        last_try = _read_setting(app, BACKUP_ATTEMPT_SETTING)
        last_ok = _read_setting(app, BACKUP_OK_SETTING)
        _write_setting(app, BACKUP_ATTEMPT_SETTING, at)
        if not last_try or (last_ok and str(last_try) <= str(last_ok)):
            # Premier échec depuis la dernière réussite : l’écran le dit une fois, pas toutes les six
            # heures. Une sauvegarde qui s’arrête sans rien dire, c’est celle qui manquera le jour où
            # elle sert.
            from . import notices
            with app.db() as conn:
                notices.push(conn, BACKUP_FAILED_NOTICE,
                             "La sauvegarde de la semaine n’a pas pu s’écrire. Melos réessaie toutes les six heures.")
        return True
    with app.db() as conn:
        db.set_setting(conn, BACKUP_ATTEMPT_SETTING, at)
        db.set_setting(conn, BACKUP_OK_SETTING, at)
    return True


class Scheduler(threading.Thread):
    def __init__(self, app, first_delay: float = 8.0):
        super().__init__(name="melos-scheduler", daemon=True)
        self.app = app
        self.first_delay = first_delay
        self._halt = threading.Event()
        self._failed_at: dict[str, float] = {}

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
        for name, fn in (("mixes", self._mixes), ("discoveries", self._discoveries),
                         ("radar", self._radar), ("retention", self._retention),
                         ("covers", self._covers), ("loudness", self._loudness),
                         ("credits", self._credits), ("album_merge", self._album_merge),
                         ("lyrics", self._lyrics), ("auto_backup", self._auto_backup),
                         ("ytdlp", self._ytdlp), ("update_check", self._update_check),
                         ("caches", self._caches)):
            try:
                fn()
            except Exception as exc:
                # Une panne durable se répète à chaque minute : la trace complète une fois par heure et
                # par tâche, une ligne courte sinon, pour ne pas remplir le journal (et la copie de la
                # sortie d’erreur, qui ne tourne pas) de 1 440 traces par jour.
                now = time.monotonic()
                last = self._failed_at.get(name)
                if last is None or now - last >= 3600:
                    self._failed_at[name] = now
                    log.warning("scheduled task %s failed: %s", name, exc, exc_info=True)
                else:
                    log.info("scheduled task %s failed again: %s", name, exc)

    def _get(self, key: str):
        return _read_setting(self.app, key)

    def _set(self, key: str, value) -> None:
        _write_setting(self.app, key, value)

    def _mixes(self) -> None:
        from . import mixes
        mixes.ensure_today(self.app)

    def _discoveries(self) -> None:
        """Sélection de la semaine : construite une fois, le lundi."""
        if not self.app.config.network:
            return
        from . import discoveries
        current = discoveries.week()
        if self._get(DISCOVERIES_SETTING) == current:
            return
        if datetime.now().weekday() != DISCOVERIES_WEEKDAY:
            return
        discoveries.ensure(self.app, current)
        self._set(DISCOVERIES_SETTING, current)

    def _lyrics(self) -> None:
        """Index des paroles : passes bornées au premier démarrage, puis un titre par réveil."""
        from . import lyrics
        if not self._get(LYRICS_INDEX_SETTING):
            result = lyrics.backfill_index(self.app, after=self._get(LYRICS_INDEX_CURSOR) or "")
            if result["done"]:
                self._set(LYRICS_INDEX_SETTING, db.now_iso())
                self._set(LYRICS_INDEX_CURSOR, "")
            else:
                self._set(LYRICS_INDEX_CURSOR, result["cursor"])
                return
        if not self.app.config.network:
            return
        cursor = self._get(LYRICS_SWEEP_SETTING) or 0
        result = lyrics.sweep(self.app, after_id=int(cursor),
                              client=getattr(self.app, "lyrics_client", None))
        if result["cursor"] != cursor:
            self._set(LYRICS_SWEEP_SETTING, result["cursor"])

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

    def _loudness(self) -> None:
        """Niveau sonore de chaque titre : un petit lot par réveil, rien quand tout est mesuré.

        La mesure (ffmpeg) se fait hors de toute connexion SQLite, voir loudness.measure_pending.
        """
        from . import loudness
        loudness.measure_pending(self.app)

    def _credits(self) -> None:
        """Artistes principaux des albums jamais lus au catalogue : quelques-uns par réveil (C-49)."""
        if not self.app.config.network:
            return
        from . import credits
        credits.sweep(self.app)

    def _caches(self) -> None:
        """Une fois par jour : images distantes, réponses expirées du catalogue et dossiers de mise à
        jour restants (cache_prune)."""
        day = local_day()
        if self._get("sched:caches_day") == day:
            return
        from . import cache_prune
        cache_prune.prune_all(self.app)
        self._set("sched:caches_day", day)

    def _album_merge(self) -> None:
        """Une fois par jour : les titres d’invité rangés dans un second album rejoignent leur disque
        (C-50). Le téléchargeur le fait déjà titre par titre ; cette passe répare l’existant."""
        if not self.app.config.network:
            return
        day = local_day()
        if self._get("sched:album_merge_day") == day:
            return
        from . import album_merge
        album_merge.merge_split(self.app)
        self._set("sched:album_merge_day", day)

    def _auto_backup(self) -> None:
        """Weekly archive: one a week, five kept (see run_auto_backup)."""
        run_auto_backup(self.app)

    def _ytdlp(self) -> None:
        if not self.app.config.network:
            return
        last = _parse(self._get("sched:ytdlp_check_at"))
        if last is not None and datetime.now(timezone.utc) - last < YTDLP_EVERY:
            return
        from . import settings
        settings.auto_update_ytdlp(self.app)
        self._set("sched:ytdlp_check_at", db.now_iso())

    def _update_check(self) -> None:
        """Four-hourly version check: notice a release, never install it (see run_update_check)."""
        run_update_check(self.app)


def run_once(app) -> None:
    """Run every due task now (used by tests and by a manual trigger)."""
    Scheduler(app, first_delay=0).tick()

