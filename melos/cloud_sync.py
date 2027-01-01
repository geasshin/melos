"""Synchronisation et migration Mac -> Cloudflare (R2 + D1).

Ce module permet de :
1. Migrer la bibliothèque locale existante (base SQLite lue en lecture seule + m4a + pochettes)
   vers le Worker Melos Cloud (`migrate`).
2. Pousser de nouveaux fichiers locaux (`push`).
3. Tourner en agent local léger (`agent`) qui dépile la file de téléchargements posée depuis
   l'iPhone (exécuté depuis l'IP domestique du Mac via yt-dlp/scoring/audio/loudness).

Configuration : variables d'environnement `MELOS_CLOUD_URL` et `MELOS_SYNC_TOKEN`, ou fichier
`~/.config/melos/cloud.json` (`{"url": "https://...", "token": "..."}`). Aucun secret dans Git.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import logging
import mimetypes
import os
import signal
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("melos.cloud_sync")

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "melos" / "cloud.json"
DEFAULT_DATA_DIR = Path.home() / "Library" / "Application Support" / "Melos"
DEFAULT_MUSIC_DIR = Path.home() / "Music" / "Melos"
DEFAULT_BACKUP_DIR = DEFAULT_DATA_DIR / "cloud-backups"
DEFAULT_QUOTA_BYTES = 9_500_000_000  # 9.5 Go (garde de sécurité sous les 10 Go gratuits R2)
BATCH_SIZE = 40
CHUNK_SIZE = 256 * 1024
TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}
MAX_RETRIES = 3


class SyncError(RuntimeError):
    """Erreur explicite lors d'un appel vers le Worker cloud."""


def load_config(url: str | None = None, token: str | None = None,
                config_path: Path | None = None) -> tuple[str, str]:
    cfg: dict[str, Any] = {}
    path = config_path or DEFAULT_CONFIG_PATH
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg = loaded
        except (OSError, ValueError):
            pass
    resolved_url = (url or os.environ.get("MELOS_CLOUD_URL") or cfg.get("url") or "").strip().rstrip("/")
    resolved_token = (token or os.environ.get("MELOS_SYNC_TOKEN") or cfg.get("token") or "").strip()
    if not resolved_url:
        raise SyncError("MELOS_CLOUD_URL manquant (variable d’environnement ou ~/.config/melos/cloud.json).")
    if not resolved_token:
        raise SyncError("MELOS_SYNC_TOKEN manquant (variable d’environnement ou ~/.config/melos/cloud.json).")
    return resolved_url, resolved_token


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def track_r2_key(track_id: int, file_path: str | Path, digest: str) -> str:
    ext = Path(file_path).suffix.lower() or ".m4a"
    return f"tracks/{digest[:2]}/{digest[:16]}-{track_id}{ext}"


def check_quota(used_bytes: int, incoming_bytes: int, quota_bytes: int = DEFAULT_QUOTA_BYTES) -> None:
    if used_bytes + incoming_bytes > quota_bytes:
        raise SyncError(
            f"Plafond de sécurité R2 dépassé ({(used_bytes + incoming_bytes) / 1e9:.2f} Go > "
            f"{quota_bytes / 1e9:.2f} Go). Envoi annulé pour rester dans le palier gratuit."
        )


class CloudClient:
    """Client HTTP minimal vers `/api/sync/*` (stdlib uniquement)."""

    def __init__(self, base_url: str, token: str, timeout: float = 60.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "Melos-CloudSync/0.5.5",
        }
        if extra:
            headers.update(extra)
        return headers

    def _execute_with_retry(self, label: str, fn) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return fn()
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                try:
                    err = json.loads(raw).get("error", {})
                    msg = err.get("message") or raw
                except ValueError:
                    msg = raw
                sync_exc = SyncError(f"{label} -> HTTP {exc.code}: {msg}")
                if exc.code not in TRANSIENT_HTTP_CODES or attempt == MAX_RETRIES:
                    raise sync_exc from exc
                last_exc = sync_exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                sync_exc = SyncError(f"{label} impossible: {exc}")
                if attempt == MAX_RETRIES:
                    raise sync_exc from exc
                last_exc = sync_exc
            time.sleep(2.0 * attempt)
        raise last_exc or SyncError(f"{label} a échoué.")

    def request_json(self, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
        url = self.base_url + path
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = self._headers({"Content-Type": "application/json"} if data is not None else None)

        def _do() -> dict[str, Any]:
            req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else {}

        return self._execute_with_retry(f"{method} {path}", _do)

    def upload_file(self, path: str, file_path: Path, content_type: str) -> dict[str, Any]:
        url = self.base_url + path
        data = file_path.read_bytes()
        headers = self._headers({
            "Content-Type": content_type,
            "Content-Length": str(len(data)),
        })

        def _do() -> dict[str, Any]:
            req = urllib.request.Request(url, data=data, headers=headers, method="PUT")
            with urllib.request.urlopen(req, timeout=max(self.timeout, 120.0)) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else {}

        return self._execute_with_retry(f"PUT {path}", _do)

    def status(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/sync/status")

    def media_keys(self, prefix: str = "") -> set[str]:
        qs = f"?prefix={urllib.parse.quote(prefix)}" if prefix else ""
        res = self.request_json("GET", f"/api/sync/media/keys{qs}")
        return set(res.get("keys") or [])

    def upload_track(self, r2_key: str, file_path: Path, content_type: str = "audio/mp4") -> dict[str, Any]:
        suffix = r2_key.removeprefix("tracks/")
        return self.upload_file(f"/api/sync/media/tracks/{suffix}", file_path, content_type)

    def upload_cover(self, name: str, file_path: Path) -> dict[str, Any]:
        ctype = mimetypes.guess_type(name)[0] or "image/jpeg"
        return self.upload_file(f"/api/sync/media/covers/{name}", file_path, ctype)

    def import_db(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/sync/import-db", payload)

    def export_db(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/sync/export-db")

    def upsert_track(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/sync/tracks", payload)

    def heartbeat(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/sync/heartbeat", {})

    def update_download(self, download_id: int, fields: dict[str, Any]) -> dict[str, Any]:
        return self.request_json("PATCH", f"/api/sync/downloads/{int(download_id)}", fields)


def open_readonly_sqlite(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def migrate_library(
    client: CloudClient,
    db_path: Path,
    covers_dir: Path,
    *,
    dry_run: bool = False,
    include_unliked: bool = False,
    quota_bytes: int = DEFAULT_QUOTA_BYTES,
) -> dict[str, Any]:
    """Lit la base locale en lecture seule, envoie les fichiers manquants sur R2 et importe D1."""
    conn = open_readonly_sqlite(db_path)
    try:
        where_tracks = "1=1" if include_unliked else "(liked = 1 AND removed_at IS NULL)"
        tracks = [dict(r) for r in conn.execute(f"SELECT * FROM tracks WHERE {where_tracks} ORDER BY id")]
        track_ids = {int(t["id"]) for t in tracks}
        artist_ids = {int(t["artist_id"]) for t in tracks if t.get("artist_id") is not None}
        album_ids = {int(t["album_id"]) for t in tracks if t.get("album_id") is not None}

        artists = [
            dict(r) for r in conn.execute("SELECT * FROM artists ORDER BY id")
            if int(r["id"]) in artist_ids or r["liked"]
        ]
        albums = [
            dict(r) for r in conn.execute("SELECT * FROM albums ORDER BY id")
            if int(r["id"]) in album_ids
        ]
        album_credits = [
            dict(r) for r in conn.execute("SELECT * FROM album_credits")
            if int(r["album_id"]) in album_ids
        ]
        playlists = [dict(r) for r in conn.execute("SELECT * FROM playlists ORDER BY id")]
        playlist_tracks = [
            dict(r) for r in conn.execute("SELECT * FROM playlist_tracks ORDER BY playlist_id, position")
            if int(r["track_id"]) in track_ids
        ]
        custom_mixes = [dict(r) for r in conn.execute("SELECT * FROM custom_mixes ORDER BY id")]
        custom_mix_artists = [dict(r) for r in conn.execute("SELECT * FROM custom_mix_artists")]
        plays = [
            dict(r) for r in conn.execute("SELECT * FROM plays ORDER BY id")
            if r["track_id"] is None or int(r["track_id"]) in track_ids
        ]
    finally:
        conn.close()

    total_bytes = 0
    prepared_tracks: list[dict[str, Any]] = []
    missing_files: list[str] = []
    cover_names: set[str] = set()

    for al in albums:
        if al.get("cover"):
            cover_names.add(str(al["cover"]))
    for pl in playlists:
        if pl.get("image"):
            cover_names.add(str(pl["image"]))
    for cm in custom_mixes:
        if cm.get("image"):
            cover_names.add(str(cm["image"]))

    for t in tracks:
        p = Path(str(t["path"]))
        if not p.is_file():
            missing_files.append(str(p))
            continue
        size = p.stat().st_size
        total_bytes += size
        digest = sha256_file(p)
        r2_key = track_r2_key(int(t["id"]), p, digest)
        if t.get("cover"):
            cover_names.add(str(t["cover"]))
        row = {k: v for k, v in t.items() if k != "path"}
        row["r2_key"] = r2_key
        row["sha256"] = digest
        row["size"] = size
        row["mime"] = row.get("mime") or "audio/mp4"
        row["_local_path"] = str(p)
        prepared_tracks.append(row)

    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "tracks": len(prepared_tracks),
        "missing_files": missing_files,
        "artists": len(artists),
        "albums": len(albums),
        "covers": len(cover_names),
        "total_bytes": total_bytes,
        "uploaded_tracks": 0,
        "uploaded_covers": 0,
        "skipped_tracks": 0,
        "skipped_covers": 0,
    }

    if dry_run:
        check_quota(0, total_bytes, quota_bytes)
        return summary

    status = client.status()
    effective_quota = int(status.get("quota_bytes") or quota_bytes)
    existing_keys = client.media_keys()
    # Compte uniquement le volume des nouveaux fichiers absents de R2
    incoming_bytes = sum(t["size"] for t in prepared_tracks if t["r2_key"] not in existing_keys)
    check_quota(int(status.get("used_bytes") or 0), incoming_bytes, effective_quota)

    covers_to_upload: list[tuple[str, Path]] = []
    for name in sorted(cover_names):
        key = f"covers/{name}"
        if key in existing_keys:
            summary["skipped_covers"] += 1
            continue
        cpath = covers_dir / name
        if cpath.is_file():
            covers_to_upload.append((name, cpath))

    if covers_to_upload:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(client.upload_cover, name, cpath) for name, cpath in covers_to_upload]
            for fut in as_completed(futures):
                fut.result()
                summary["uploaded_covers"] += 1

    tracks_to_upload: list[tuple[str, Path, str]] = []
    for t in prepared_tracks:
        local_path = Path(t.pop("_local_path"))
        if t["r2_key"] in existing_keys:
            summary["skipped_tracks"] += 1
            continue
        tracks_to_upload.append((t["r2_key"], local_path, t["mime"]))

    total_to_upload = len(tracks_to_upload)
    if tracks_to_upload:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [
                pool.submit(client.upload_track, r2_key, local_path, mime)
                for r2_key, local_path, mime in tracks_to_upload
            ]
            for fut in as_completed(futures):
                fut.result()
                summary["uploaded_tracks"] += 1
                done = summary["uploaded_tracks"]
                if done % 25 == 0 or done == total_to_upload:
                    print(f"Upload audio: {done}/{total_to_upload}", flush=True)

    # Import metadata in safe ordered batches
    client.import_db({"artists": artists})
    client.import_db({"albums": albums})
    if album_credits:
        client.import_db({"album_credits": album_credits})
    client.import_db({"playlists": playlists})
    for i in range(0, len(prepared_tracks), BATCH_SIZE):
        client.import_db({"tracks": prepared_tracks[i:i + BATCH_SIZE]})
    for i in range(0, len(playlist_tracks), BATCH_SIZE):
        client.import_db({"playlist_tracks": playlist_tracks[i:i + BATCH_SIZE]})
    if custom_mixes:
        client.import_db({"custom_mixes": custom_mixes})
    if custom_mix_artists:
        client.import_db({"custom_mix_artists": custom_mix_artists})
    for i in range(0, len(plays), BATCH_SIZE):
        client.import_db({"plays": plays[i:i + BATCH_SIZE]})

    return summary


def _prepend_pylib() -> None:
    """Place data_dir/pylib ahead of bundled site-packages so updated yt-dlp wheels take effect."""
    pylib = DEFAULT_DATA_DIR / "pylib"
    if pylib.is_dir():
        path_str = str(pylib)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)


def push_files(client: CloudClient, paths: list[Path], covers_dir: Path | None = None) -> dict[str, Any]:
    """Lit les tags/pochette/loudness d'un ou plusieurs fichiers locaux et les envoie vers R2 + D1."""
    from . import audio, config, covers, loudness, tags

    status = client.status()
    quota = int(status.get("quota_bytes") or DEFAULT_QUOTA_BYTES)
    used = int(status.get("used_bytes") or 0)
    existing_keys = client.media_keys()
    ffmpeg = config.find_ffmpeg()
    pushed = 0
    errors: list[str] = []

    files: list[Path] = []
    for raw in paths:
        p = raw.expanduser()
        if p.is_dir():
            for root, _dirs, names in os.walk(p):
                for name in sorted(names):
                    if name.startswith("."):
                        continue
                    cand = Path(root) / name
                    if cand.suffix.lower() in audio.PLAYABLE_EXTS:
                        files.append(cand)
        elif p.is_file() and p.suffix.lower() in audio.PLAYABLE_EXTS:
            files.append(p)
        else:
            errors.append(f"Ignoré : {p}")

    for fp in files:
        size = fp.stat().st_size
        digest = sha256_file(fp)
        r2_key = f"tracks/{digest[:2]}/{digest[:16]}{fp.suffix.lower() or '.m4a'}"
        if r2_key not in existing_keys:
            check_quota(used, size, quota)
        meta = tags.read_tags(fp)
        cover_name = None
        embedded = tags.extract_cover(fp)
        if covers_dir is not None:
            if embedded:
                cover_name = covers.save_cover(covers_dir, embedded[0], embedded[1])
            else:
                folder_cover = covers.find_folder_cover(fp.parent)
                if folder_cover and folder_cover.is_file():
                    try:
                        cover_name = covers.save_cover(covers_dir, folder_cover.read_bytes())
                    except OSError:
                        cover_name = None
            if cover_name and f"covers/{cover_name}" not in existing_keys:
                cpath = covers_dir / cover_name
                if cpath.is_file():
                    client.upload_cover(cover_name, cpath)
                    existing_keys.add(f"covers/{cover_name}")
        lufs = loudness.measure(fp, ffmpeg) if ffmpeg else None
        if r2_key not in existing_keys:
            mime = audio.PLAYABLE_EXTS.get(fp.suffix.lower(), "audio/mp4")
            client.upload_track(r2_key, fp, mime)
            existing_keys.add(r2_key)
            used += size
        client.upsert_track({
            "r2_key": r2_key,
            "sha256": digest,
            "size": size,
            "mime": audio.PLAYABLE_EXTS.get(fp.suffix.lower(), "audio/mp4"),
            "title": (meta.get("title") or fp.stem).strip(),
            "artist": (meta.get("artist") or "Artiste inconnu").strip(),
            "album": (meta.get("album") or "").strip() or None,
            "album_artist": (meta.get("album_artist") or "").strip() or None,
            "track_no": meta.get("track_no"),
            "disc_no": meta.get("disc_no"),
            "year": meta.get("year"),
            "duration": meta.get("duration"),
            "isrc": meta.get("isrc"),
            "cover": cover_name,
            "source": "import",
            "liked": True,
            "loudness": lufs,
        })
        pushed += 1
    return {"pushed": pushed, "errors": errors}


def _candidate_payload(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "video_id": c.get("video_id"),
        "title": c.get("title"),
        "artist": c.get("artist"),
        "artists": list(c.get("artists") or ([c["artist"]] if c.get("artist") else [])),
        "album": c.get("album"),
        "duration": c.get("duration"),
        "thumbnail": c.get("thumbnail"),
        "year": c.get("year"),
        "video_type": c.get("video_type"),
        "unverified": bool(c.get("unsure")),
    }


class AgentContext:
    """Contexte léger sans SQLite pour l’agent Melos Cloud (clients initialisés à la demande)."""

    def __init__(self, work_dir: Path, covers_dir: Path):
        self.work_dir = Path(work_dir)
        self.cache_dir = self.work_dir / "cache"
        self.music_dir = self.work_dir / "music"
        self.covers_dir = Path(covers_dir)
        self._tools: dict[str, Any] | None = None
        self._ytm: Any = None
        self._deezer: Any = None

    @property
    def tools(self) -> dict[str, Any]:
        if self._tools is None:
            from .config import detect_tools
            self._tools = detect_tools()
        return self._tools

    @property
    def ytm(self) -> Any:
        if self._ytm is None:
            from .ytmusic import YTMusicClient
            self._ytm = YTMusicClient(enabled=True)
        return self._ytm

    @property
    def deezer(self) -> Any:
        if self._deezer is None:
            from .deezer import DeezerClient
            self._deezer = DeezerClient(cache_dir=self.cache_dir / "deezer", enabled=True)
        return self._deezer


def resolve_job_candidates(ctx: AgentContext, job: dict[str, Any]) -> dict[str, Any]:
    """Résout un téléchargement sans video_id via Deezer (réf. durée) + YouTube Music + scoring."""
    from . import scoring

    title = (job.get("title") or "").strip()
    artist = (job.get("artist") or "").strip() or None
    album = (job.get("album") or "").strip() or None
    isrc = (job.get("isrc") or "").strip() or None
    query = (job.get("query") or " ".join(part for part in (artist, title) if part)).strip()
    if not query:
        return {"best": None, "needs_choice": False, "candidates": []}

    ref_duration = job.get("duration") or job.get("ref_duration")
    if ref_duration is None and (title or query):
        try:
            if title:
                ref_duration = ctx.deezer.reference_duration(title, artist, isrc)
            else:
                hits = ctx.deezer.search_track(query, limit=3) or []
                if hits:
                    first = hits[0]
                    ref_duration = first.get("duration")
                    if not album:
                        album = first.get("album")
        except Exception as exc:
            log.info("deezer reference failed for %r: %s", query, exc)
            ref_duration = None

    raw = ctx.ytm.search_songs(query, limit=15)
    ranked = scoring.rank(raw, query, title or None, artist, ref_duration, ref_album=album)
    candidates = ranked[:5]
    needs = scoring.needs_choice(candidates, title or None, artist, ref_duration)
    if candidates and not needs and not scoring.verified(candidates[:1], title or None, artist, ref_duration):
        for cand in candidates[1:]:
            if scoring.verified([cand], title or None, artist, ref_duration):
                candidates = [cand] + [c for c in candidates if c is not cand]
                break
    if candidates and title and not scoring.looks_like(candidates[0], title, artist, ref_duration):
        needs = True
        candidates[0] = {**candidates[0], "unsure": True}
    best = candidates[0] if candidates else None
    return {
        "best": best,
        "needs_choice": bool(needs and candidates),
        "candidates": candidates[:3],
    }


def _run_agent_job(client: CloudClient, job: dict[str, Any], ctx: AgentContext) -> bool:
    """Exécute un téléchargement en attente sur D1 depuis l'IP domestique du Mac.

    Retourne False si la plateforme bloque l'adresse (« not a bot ») afin de stopper
    immédiatement les jobs restants du cycle.
    """
    from . import audio, covers, downloader, loudness, tags

    did = int(job["id"])
    received: Path | None = None
    try:
        video_id = job.get("video_id")
        query = (job.get("query") or f"{job.get('title') or ''} {job.get('artist') or ''}").strip()
        if not video_id:
            client.update_download(did, {"status": "searching", "progress": 0.1})
            res = resolve_job_candidates(ctx, job)
            candidates = res.get("candidates") or []
            if not candidates:
                client.update_download(did, {"status": "error", "error": "Aucun résultat trouvé."})
                return True
            if res.get("needs_choice"):
                client.update_download(did, {
                    "status": "choice",
                    "candidates": [_candidate_payload(c) for c in candidates],
                    "progress": 0.0,
                })
                return True
            best = res.get("best") or candidates[0]
            video_id = best.get("video_id")
        if not video_id:
            client.update_download(did, {"status": "error", "error": "Vidéo introuvable."})
            return True

        client.update_download(did, {"status": "downloading", "video_id": video_id, "progress": 0.25})
        ctx.music_dir.mkdir(parents=True, exist_ok=True)
        downloader.ensure_free_space(ctx.music_dir)
        stem = ctx.music_dir / f"job-{did}"

        last_push = 0.0

        def on_progress(fraction: float) -> None:
            nonlocal last_push
            now = time.monotonic()
            if now - last_push < 1.5:
                return
            last_push = now
            pct = round(0.25 + max(0.0, min(1.0, float(fraction))) * 0.47, 3)
            try:
                client.update_download(did, {"status": "downloading", "progress": pct})
            except Exception:
                pass

        received = Path(downloader.download_audio(ctx, str(video_id), str(stem), on_progress))
        client.update_download(did, {"status": "processing", "progress": 0.75})
        ffmpeg = ctx.tools.get("ffmpeg")
        avconvert = ctx.tools.get("avconvert")
        if not audio.is_ios_playable(received):
            if not ffmpeg:
                raise downloader.ProcessError(downloader.USER_ERRORS["no_aac"])
            converted = received.with_suffix(".aac.m4a")
            audio.transcode_to_aac(received, converted, ffmpeg)
            received.unlink(missing_ok=True)
            received = converted
        audio.ensure_standard_m4a(received, ffmpeg=ffmpeg, avconvert=avconvert)
        meta = tags.read_tags(received)
        duration = job.get("duration") or meta.get("duration")
        if not duration or float(duration) < downloader.MIN_AUDIO_SECONDS:
            raise downloader.ProcessError(downloader.USER_ERRORS["unreadable"])
        lufs = loudness.measure(received, ffmpeg) if ffmpeg else None
        size = received.stat().st_size
        digest = sha256_file(received)
        r2_key = f"tracks/{digest[:2]}/{digest[:16]}.m4a"
        cover_name = None
        if job.get("thumbnail"):
            thumb = covers.bigger_thumbnail(job["thumbnail"])
            cover_name, _ = covers.save_remote_cover(ctx.covers_dir, thumb)
            if cover_name:
                cpath = ctx.covers_dir / cover_name
                if cpath.is_file():
                    client.upload_cover(cover_name, cpath)
        client.upload_track(r2_key, received, "audio/mp4")
        client.upsert_track({
            "r2_key": r2_key,
            "sha256": digest,
            "size": size,
            "mime": "audio/mp4",
            "title": job.get("title") or query,
            "artist": job.get("artist") or "Artiste inconnu",
            "album": job.get("album"),
            "duration": duration,
            "track_no": job.get("track_no"),
            "disc_no": job.get("disc_no"),
            "year": job.get("year"),
            "isrc": job.get("isrc"),
            "yt_id": video_id,
            "cover": cover_name,
            "source": job.get("source") or "search",
            "liked": True if job.get("liked") is None else bool(job.get("liked")),
            "playlist_id": job.get("playlist_id"),
            "download_id": did,
            "loudness": lufs,
        })
        return True
    except Exception as exc:
        log.warning("agent job %s failed: %s", did, exc)
        if downloader.is_no_space(exc):
            msg = downloader.disk_full_message(ctx.music_dir)
        else:
            msg = downloader.user_message(exc)
        try:
            client.update_download(did, {"status": "error", "error": msg[:300]})
        except Exception:
            pass
        if downloader.is_bot_block(exc):
            log.warning("Plateforme : blocage d’adresse détecté, pause de la boucle courante.")
            return False
        return True
    finally:
        if received is not None:
            received.unlink(missing_ok=True)


def backup_cloud(client: CloudClient, out_dir: Path | None = None, keep: int = 10) -> dict[str, Any]:
    """Télécharge un instantané JSON des métadonnées D1 en local et nettoie les anciens."""
    target_dir = out_dir or DEFAULT_BACKUP_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    snap = client.export_db()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = target_dir / f"melos-cloud-backup-{stamp}.json"
    dest.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    existing = sorted(target_dir.glob("melos-cloud-backup-*.json"), key=lambda p: p.name)
    pruned = 0
    if keep > 0 and len(existing) > keep:
        for old in existing[:-keep]:
            old.unlink(missing_ok=True)
            pruned += 1
    tables = snap.get("tables") if isinstance(snap, dict) else {}
    counts = {k: len(v) for k, v in (tables or {}).items() if isinstance(v, list)}
    return {
        "file": str(dest),
        "size_bytes": dest.stat().st_size,
        "counts": counts,
        "pruned": pruned,
    }


def _parent_alive(parent_pid: int | None) -> bool:
    if not parent_pid or parent_pid <= 1:
        return True
    try:
        os.kill(parent_pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def run_agent(client: CloudClient, interval: float = 15.0, work_dir: Path | None = None,
              covers_dir: Path | None = None) -> None:
    _prepend_pylib()
    ctx = AgentContext(work_dir or (DEFAULT_DATA_DIR / "cloud-agent"), covers_dir or (DEFAULT_DATA_DIR / "covers"))
    stop = False

    def _handle_stop(_signum: int, _frame: Any) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    raw_parent = os.environ.get("MELOS_PARENT_PID", "").strip()
    parent_pid = int(raw_parent) if raw_parent.isdigit() else None
    sleep_total = max(3.0, float(interval))
    log.info("Agent Melos Cloud démarré (intervalle %.0fs, parent=%s)", sleep_total, parent_pid or "autonome")

    while not stop:
        if not _parent_alive(parent_pid):
            log.info("Parent %s disparu : arrêt propre de l’agent.", parent_pid)
            break
        try:
            hb = client.heartbeat()
            for job in hb.get("queued") or []:
                if stop or not _parent_alive(parent_pid):
                    break
                if not _run_agent_job(client, job, ctx):
                    break
        except Exception as exc:
            log.warning("heartbeat échoué : %s", exc)
        remaining = sleep_total
        while remaining > 0 and not stop:
            if not _parent_alive(parent_pid):
                log.info("Parent %s disparu : arrêt propre de l’agent.", parent_pid)
                return
            step = min(1.0, remaining)
            time.sleep(step)
            remaining -= step
    log.info("Agent Melos Cloud arrêté proprement.")


def main(argv: list[str] | None = None) -> int:
    _prepend_pylib()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="melos.cloud_sync", description="Synchro Mac -> Melos Cloud (R2 + D1)")
    parser.add_argument("--url", help="URL du Worker (sinon MELOS_CLOUD_URL)")
    parser.add_argument("--token", help="SYNC_TOKEN (sinon MELOS_SYNC_TOKEN)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_mig = sub.add_parser("migrate", help="Migre la base locale (lecture seule) et les fichiers vers R2 + D1")
    p_mig.add_argument("--db", type=Path, default=DEFAULT_DATA_DIR / "melos.db")
    p_mig.add_argument("--covers-dir", type=Path, default=DEFAULT_DATA_DIR / "covers")
    p_mig.add_argument("--dry-run", action="store_true")
    p_mig.add_argument("--include-unliked", action="store_true")

    p_push = sub.add_parser("push", help="Envoie des fichiers audio locaux vers R2 + D1")
    p_push.add_argument("paths", nargs="+", type=Path)
    p_push.add_argument("--covers-dir", type=Path, default=DEFAULT_DATA_DIR / "covers")

    p_agent = sub.add_parser("agent", help="Dépile la file de téléchargements D1 depuis le Mac")
    p_agent.add_argument("--interval", type=float, default=15.0)

    p_bak = sub.add_parser("backup", help="Sauvegarde locale JSON des métadonnées D1")
    p_bak.add_argument("--out", type=Path, default=DEFAULT_BACKUP_DIR)
    p_bak.add_argument("--keep", type=int, default=10)

    args = parser.parse_args(argv)
    url, token = load_config(args.url, args.token)
    client = CloudClient(url, token)

    if args.cmd == "migrate":
        res = migrate_library(
            client,
            args.db,
            args.covers_dir,
            dry_run=args.dry_run,
            include_unliked=args.include_unliked,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "push":
        res = push_files(client, args.paths, covers_dir=args.covers_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "agent":
        run_agent(client, interval=args.interval)
        return 0
    if args.cmd == "backup":
        res = backup_cloud(client, out_dir=args.out, keep=args.keep)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
