"""Command line entry point: delegates to the Melos Cloud ingestion CLI (`melos.cloud_sync`)."""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from .config import default_data_dir

    pylib = default_data_dir() / "pylib"
    pylib.mkdir(parents=True, exist_ok=True)
    if str(pylib) not in sys.path:
        sys.path.insert(0, str(pylib))

    from .cloud_sync import main as cloud_main

    return cloud_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
