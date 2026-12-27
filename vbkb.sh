#!/bin/sh
# Entry point of the knowledge base: vbkb.sh <command> [arguments]
# Also called through a link (the command "vbkb" in ~/.local/bin): the code folder is the folder
# of this script after following the link (readlink -f). Python is the one of .venv in the code
# folder, otherwise one that uv finds. Search path: only the code folder; the current folder does
# not go on it (python -P) and stays the base for relative paths. The return value passes
# through (exec). Install with "uv sync".
CODE=$(dirname "$(readlink -f "$0")")
PY="$CODE/.venv/bin/python"
if [ ! -x "$PY" ]; then
    # Without venv (e.g. a copy of the code folder): a Python that uv finds.
    PY=$(uv python find --no-project 3.14 2>/dev/null)
fi
if [ -z "$PY" ] || [ ! -x "$PY" ]; then
    echo 'vbkb: no Python found. Run "uv sync" first.' >&2
    exit 3
fi
PYTHONPATH="$CODE"
export PYTHONPATH
exec "$PY" -P -X utf8 -m vbkb.cli "$@"
