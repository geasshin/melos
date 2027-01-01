"""Audio container work: iOS plays AAC in a regular MP4 container, not Opus.

yt-dlp writes YouTube's AAC (format 140) as a fragmented "DASH m4a" unless ffmpeg
is present. Measured on 6 December 2026: ffmpeg remuxes it with `-c copy`, and
macOS's own `avconvert -p PresetPassthrough` does the same without re-encoding,
so ffmpeg is optional on a Mac.
"""
from __future__ import annotations

import os
import struct
import subprocess
from pathlib import Path

# Formats iOS Safari plays through <audio>. Opus/Ogg/WebM are left out on purpose.
PLAYABLE_EXTS = {
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
}
UNSUPPORTED_EXTS = {".ogg", ".oga", ".opus", ".webm", ".wma", ".ape", ".mka"}


class RemuxError(RuntimeError):
    pass


def top_level_boxes(path: str | Path, limit: int = 64) -> list[str]:
    """Names of the top-level MP4 boxes (ftyp, moov, moof, mdat...)."""
    names: list[str] = []
    size_total = os.path.getsize(path)
    with open(path, "rb") as f:
        pos = 0
        while pos + 8 <= size_total and len(names) < limit:
            f.seek(pos)
            header = f.read(16)
            if len(header) < 8:
                break
            size, kind = struct.unpack(">I4s", header[:8])
            if size == 1 and len(header) >= 16:
                size = struct.unpack(">Q", header[8:16])[0]
            elif size == 0:
                size = size_total - pos
            names.append(kind.decode("latin-1"))
            if size < 8:
                break
            pos += size
    return names


def is_ios_playable(path: str | Path) -> bool:
    """True when the file is in a format/codec iOS Safari plays (AAC in MP4/M4A, MP3, FLAC, etc.)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in PLAYABLE_EXTS:
        return False
    if ext in (".m4a", ".mp4"):
        import mutagen

        try:
            media = mutagen.File(str(p))
        except Exception:
            return False
        if media is None:
            return False
        codec = str(getattr(media.info, "codec", "") or "").lower()
        return codec.startswith("mp4a") if codec else type(media).__name__ in ("MP4", "M4A")
    return True


def is_fragmented_mp4(path: str | Path) -> bool:
    try:
        return "moof" in top_level_boxes(path)
    except OSError:
        return False


def remux_to_m4a(src: str | Path, dst: str | Path, ffmpeg: str | None = None,
                 avconvert: str | None = "/usr/bin/avconvert", timeout: int = 300) -> str:
    """Rewrite the container without re-encoding. Returns the tool used."""
    src, dst = str(src), str(dst)
    errors = []
    if ffmpeg:
        cmd = [ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", src, "-map", "0:a:0",
               "-c", "copy", "-movflags", "+faststart", "-f", "mp4", dst]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if res.returncode == 0 and os.path.getsize(dst) > 0:
            return "ffmpeg"
        errors.append(f"ffmpeg: {res.stderr.strip()[:300]}")
    if avconvert and os.path.exists(avconvert):
        cmd = [avconvert, "--source", src, "--preset", "PresetPassthrough", "--output", dst, "--replace"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if res.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) > 0:
            return "avconvert"
        errors.append(f"avconvert: {(res.stderr or res.stdout).strip()[:300]}")
    raise RemuxError("; ".join(errors) or "no remux tool available (ffmpeg or avconvert)")


def transcode_to_aac(src: str | Path, dst: str | Path, ffmpeg: str | None,
                     bitrate: str = "160k", timeout: int = 600) -> str:
    """Last resort for a non-AAC source: re-encode to AAC. Requires ffmpeg."""
    if not ffmpeg:
        raise RemuxError("Aucune piste AAC disponible et ffmpeg absent pour convertir.")
    cmd = [ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-c:a", "aac",
           "-b:a", bitrate, "-movflags", "+faststart", "-f", "mp4", str(dst)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RemuxError(f"ffmpeg: {res.stderr.strip()[:300]}")
    return "ffmpeg-aac"


def ensure_standard_m4a(path: str | Path, ffmpeg: str | None = None,
                        avconvert: str | None = "/usr/bin/avconvert") -> str | None:
    """Make sure an m4a is a regular (non-fragmented) MP4. Returns the tool used, or None if already fine."""
    path = str(path)
    if not is_fragmented_mp4(path):
        return None
    tmp = path + ".remux.m4a"
    try:
        tool = remux_to_m4a(path, tmp, ffmpeg=ffmpeg, avconvert=avconvert)
        if is_fragmented_mp4(tmp):
            raise RemuxError("remuxed file is still fragmented")
        os.replace(tmp, path)
        return tool
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
