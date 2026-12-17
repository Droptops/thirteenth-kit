#!/usr/bin/env bash
# Run on the prepared Linux lab host. Use only synthetic room aliases and counts.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export KIT="$PWD"
source agent/env.sh
exec python3 -B -u drive/run.py "$@"
