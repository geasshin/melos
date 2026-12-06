"""Reading and writing audio tags with mutagen.

Reading covers every format the library accepts. Writing is m4a only: Melos only
writes tags on files it downloaded itself (never on an imported file).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger("melos.tags")


def _first(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


def _text(value: Any) -> str | None:
    value = _first(value)
    if value is None:
        return None
    if hasattr(value, "text"):  # ID3 frames
        value = _first(value.text)
    s = str(value).strip()
    return s or None


def _int_prefix(value: Any) -> int | None:
    """'3/12' -> 3, (3, 12) -> 3, '2019-05-01' -> 2019."""
    value = _first(value)
    if value is None:
        return None
    if isinstance(value, tuple):
        value = value[0]
    if hasattr(value, "text"):
        value = _first(value.text)
    m = re.match(r"\s*(\d+)", str(value))
    return int(m.group(1)) if m else None


def read_tags(path: str | Path) -> dict[str, Any]:
    """Return title, artist, album, album_artist, track_no, disc_no, year, duration, isrc.

    Missing values are None. Never raises on a readable audio file with odd tags;
    raises ValueError when mutagen cannot open the file at all.
    """
    import mutagen

    try:
        audio = mutagen.File(str(path))
    except Exception as exc:  # mutagen raises many types on corrupt files
        raise ValueError(f"unreadable audio file: {exc}") from exc
    if audio is None:
        raise ValueError("unsupported audio file")
    out: dict[str, Any] = {
        "title": None, "artist": None, "album": None, "album_artist": None,
        "track_no": None, "disc_no": None, "year": None, "isrc": None,
        "duration": float(getattr(audio.info, "length", 0) or 0) or None,
    }
    tags = audio.tags
    if tags is None:
        return out
    kind = type(audio).__name__
    try:
        if kind in ("MP4", "M4A"):
            out["title"] = _text(tags.get("\xa9nam"))
            out["artist"] = _text(tags.get("\xa9ART"))
            out["album"] = _text(tags.get("\xa9alb"))
            out["album_artist"] = _text(tags.get("aART"))
            out["track_no"] = _int_prefix(tags.get("trkn"))
            out["disc_no"] = _int_prefix(tags.get("disk"))
            out["year"] = _int_prefix(tags.get("\xa9day"))
            isrc = tags.get("----:com.apple.iTunes:ISRC")
            if isrc:
                raw = _first(isrc)
                out["isrc"] = bytes(raw).decode("utf-8", "ignore").strip() or None
        elif hasattr(tags, "getall") and kind in ("MP3", "EasyMP3", "AIFF", "WAVE", "ID3FileType"):
            out["title"] = _text(tags.get("TIT2"))
            out["artist"] = _text(tags.get("TPE1"))
            out["album"] = _text(tags.get("TALB"))
            out["album_artist"] = _text(tags.get("TPE2"))
            out["track_no"] = _int_prefix(tags.get("TRCK"))
            out["disc_no"] = _int_prefix(tags.get("TPOS"))
            out["year"] = _int_prefix(tags.get("TDRC") or tags.get("TYER"))
            out["isrc"] = _text(tags.get("TSRC"))
        else:  # Vorbis comments (FLAC, Ogg) and anything dict-like
            def v(*keys: str) -> Any:
                for k in keys:
                    for cand in (k, k.upper(), k.lower()):
                        if cand in tags:
                            return tags[cand]
                return None
            out["title"] = _text(v("title"))
            out["artist"] = _text(v("artist"))
            out["album"] = _text(v("album"))
            out["album_artist"] = _text(v("albumartist", "album artist", "album_artist"))
            out["track_no"] = _int_prefix(v("tracknumber"))
            out["disc_no"] = _int_prefix(v("discnumber"))
            out["year"] = _int_prefix(v("date", "year", "originaldate"))
            out["isrc"] = _text(v("isrc"))
    except Exception as exc:  # odd tag payloads must not block an import
        log.warning("tag read failed for %s: %s", path, exc)
    if out["year"] is not None and not (1000 <= out["year"] <= 2999):
        out["year"] = None
    return out


def extract_cover(path: str | Path) -> tuple[bytes, str] | None:
    """Embedded artwork as (bytes, mime), or None."""
    import mutagen

    try:
        audio = mutagen.File(str(path))
    except Exception:
        return None
    if audio is None:
        return None
    try:
        pictures = getattr(audio, "pictures", None)  # FLAC
        if pictures:
            pic = pictures[0]
            return bytes(pic.data), pic.mime or "image/jpeg"
        tags = audio.tags
        if tags is None:
            return None
        if "covr" in tags and tags["covr"]:
            from mutagen.mp4 import MP4Cover
            cov = tags["covr"][0]
            mime = "image/png" if getattr(cov, "imageformat", None) == MP4Cover.FORMAT_PNG else "image/jpeg"
            return bytes(cov), mime
        if hasattr(tags, "getall"):
            apics = tags.getall("APIC")
            if apics:
                return bytes(apics[0].data), apics[0].mime or "image/jpeg"
        if "metadata_block_picture" in tags:  # Ogg
            import base64
            from mutagen.flac import Picture
            pic = Picture(base64.b64decode(tags["metadata_block_picture"][0]))
            return bytes(pic.data), pic.mime or "image/jpeg"
    except Exception as exc:
        log.warning("cover read failed for %s: %s", path, exc)
    return None


def sniff_image_mime(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def write_m4a_tags(path: str | Path, *, title: str, artist: str, album: str | None = None,
                   album_artist: str | None = None, track_no: int | None = None,
                   year: int | None = None, isrc: str | None = None,
                   cover: bytes | None = None) -> None:
    """Write tags into an m4a produced by Melos. A tag failure must not lose the file: callers catch."""
    from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

    audio = MP4(str(path))
    if audio.tags is None:  # yt-dlp/ffmpeg files usually already carry a tag container
        audio.add_tags()
    tags = audio.tags
    tags["\xa9nam"] = [title]
    tags["\xa9ART"] = [artist]
    if album:
        tags["\xa9alb"] = [album]
    tags["aART"] = [album_artist or artist]
    if track_no:
        tags["trkn"] = [(int(track_no), 0)]
    if year:
        tags["\xa9day"] = [str(year)]
    if isrc:
        tags["----:com.apple.iTunes:ISRC"] = [MP4FreeForm(isrc.encode("utf-8"))]
    if cover:
        mime = sniff_image_mime(cover)
        if mime == "image/jpeg":
            tags["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        elif mime == "image/png":
            tags["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_PNG)]
        # WebP is not valid in covr: it stays a served file only.
    audio.save()
