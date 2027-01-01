"""Runtime configuration for the Melos Cloud ingestion agent: paths and external tools.

The Mac no longer runs a local HTTP server or SQLite library. This module resolves
default cache/backup directories and locates optional local tools (`ffmpeg`,
`avconvert`, JS runtime for yt-dlp).
"""
from __future__ import annotations

import glob
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PORT = 8642
HOME = Path.home()
PACKAGE_DIR = Path(__file__).resolve().parent


def default_data_dir() -> Path:
    env = os.environ.get("MELOS_DATA")
    if env:
        return Path(env).expanduser()
    return HOME / "Library" / "Application Support" / "Melos"


def default_music_dir() -> Path:
    env = os.environ.get("MELOS_MUSIC")
    if env:
        return Path(env).expanduser()
    return HOME / "Music" / "Melos"


def default_static_dir() -> Path:
    env = os.environ.get("MELOS_STATIC")
    if env:
        return Path(env).expanduser()
    return PACKAGE_DIR.parent / "static"


def _first_existing(candidates: list[str]) -> str | None:
    for pattern in candidates:
        expanded = os.path.expanduser(pattern)
        matches = sorted(glob.glob(expanded), reverse=True) if any(c in expanded for c in "*?[") else [expanded]
        for path in matches:
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def detect_tools() -> dict[str, str | tuple[str, str] | None]:
    """Locate local audio/runtime tools once per agent session."""
    return {
        "ffmpeg": find_ffmpeg(),
        "avconvert": find_avconvert(),
        "js_runtime": find_js_runtime(),
    }


def find_ffmpeg() -> str | None:
    """ffmpeg is optional on macOS: avconvert can remux. Prefer it when present (faster)."""
    env = os.environ.get("MELOS_FFMPEG")
    if env and os.path.isfile(env):
        return env
    return shutil.which("ffmpeg") or _first_existing([
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "~/.hermes/tools/ffmpeg-*/ffmpeg",
    ])


def find_avconvert() -> str | None:
    return _first_existing(["/usr/bin/avconvert"])


def find_js_runtime() -> tuple[str, str] | None:
    """A JS runtime lets yt-dlp solve YouTube challenges. Used only as a fallback."""
    env = os.environ.get("MELOS_NODE")
    if env and os.path.isfile(env):
        return ("node", env)
    deno = shutil.which("deno") or _first_existing(["/opt/homebrew/bin/deno", "~/.deno/bin/deno"])
    if deno:
        return ("deno", deno)
    node = shutil.which("node") or _first_existing([
        "/opt/homebrew/bin/node",
        "/usr/local/bin/node",
        "~/.local/bin/node",
        "~/.volta/bin/node",
        "~/.nvm/versions/node/*/bin/node",
    ])
    if node:
        return ("node", node)
    return None


def detect_tools() -> dict[str, str | tuple[str, str] | None]:
    """Locate local audio/runtime tools once per agent session."""
    return {
        "ffmpeg": find_ffmpeg(),
        "avconvert": find_avconvert(),
        "js_runtime": find_js_runtime(),
    }


@dataclass
class Config:
    data_dir: Path = field(default_factory=default_data_dir)
    music_dir: Path = field(default_factory=default_music_dir)
    static_dir: Path = field(default_factory=default_static_dir)
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT
    # Background threads (download worker, daily scheduler). Tests turn them off.
    background: bool = True
    # Outbound network (YouTube Music, Deezer, Spotify, image proxy). Tests turn it off.
    network: bool = True

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir).expanduser().resolve()
        self.music_dir = Path(self.music_dir).expanduser()
        self.static_dir = Path(self.static_dir).expanduser().resolve()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "melos.db"

    @property
    def covers_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def pylib_dir(self) -> Path:
        """Writable site dir that shadows bundled packages (yt-dlp updates land here)."""
        return self.data_dir / "pylib"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.covers_dir, self.cache_dir, self.logs_dir, self.pylib_dir):
            path.mkdir(parents=True, exist_ok=True)
