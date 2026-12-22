#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
sandbox=$(mktemp -d)
trap 'rm -rf -- "$sandbox"' EXIT
env -i PATH=/usr/bin:/bin HOME="$sandbox" XDG_RUNTIME_DIR="$sandbox" PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tests "$@"
