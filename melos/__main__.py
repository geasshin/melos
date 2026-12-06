"""Command line: `python -m melos [--port 8642] [--host 0.0.0.0] [--data-dir DIR] [--music-dir DIR]`."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    from .config import DEFAULT_PORT, Config, default_data_dir

    parser = argparse.ArgumentParser(prog="melos", description="Melos, la musique servie par le Mac.")
    parser.add_argument("--host", default=os.environ.get("MELOS_HOST", "0.0.0.0"),
                        help="adresse d’écoute (0.0.0.0 pour l’iPhone, 127.0.0.1 pour le Mac seul)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MELOS_PORT", DEFAULT_PORT)))
    parser.add_argument("--data-dir", type=Path, default=None, help="base, pochettes, journaux")
    parser.add_argument("--music-dir", type=Path, default=None, help="dossier des morceaux téléchargés")
    parser.add_argument("--no-background", action="store_true",
                        help="sans téléchargements ni tâches quotidiennes (QA)")
    parser.add_argument("--offline", action="store_true", help="aucun appel réseau sortant (QA)")
    args = parser.parse_args(argv)

    data_dir = (args.data_dir or default_data_dir()).expanduser()
    # Updated packages (yt-dlp) live in a writable dir that shadows the bundled ones.
    pylib = data_dir / "pylib"
    pylib.mkdir(parents=True, exist_ok=True)
    if str(pylib) not in sys.path:
        sys.path.insert(0, str(pylib))

    kwargs = {"data_dir": data_dir, "host": args.host, "port": args.port,
              "background": not args.no_background, "network": not args.offline}
    if args.music_dir:
        kwargs["music_dir"] = args.music_dir
    from .server import serve
    return serve(Config(**kwargs))


if __name__ == "__main__":
    raise SystemExit(main())
