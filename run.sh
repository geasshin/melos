#!/bin/bash
# Lance la CLI d’ingestion Melos Cloud : ./run.sh [agent|push|backup|migrate] ...
# Sans argument, démarre l’agent (./run.sh agent).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "Melos : préparation de l’environnement Python…"
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.13 .venv >/dev/null 2>&1 || uv venv .venv
    uv pip install --python .venv/bin/python -r requirements.txt
  else
    PY=""
    for cand in python3.14 python3.13 python3.12 python3.11 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
      if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
        PY="$cand"; break
      fi
    done
    if [ -z "$PY" ]; then
      echo "Python 3.11 ou plus récent est requis (ou uv : https://docs.astral.sh/uv/)." >&2
      exit 1
    fi
    "$PY" -m venv .venv
    .venv/bin/python -m pip install --quiet --upgrade pip
    .venv/bin/python -m pip install --quiet -r requirements.txt
  fi
fi

if [ $# -eq 0 ]; then
  exec .venv/bin/python -m melos agent
fi
exec .venv/bin/python -m melos "$@"
