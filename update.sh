#!/usr/bin/env bash
# Run as the installation owner. No sudo and no git pull.
set -euo pipefail
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if (($# == 0)); then set -- status; fi
exec python3 -B "$project/app/release_updates.py" --project "$project" "$@"
