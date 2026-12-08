#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
exec "$project_root/.venv/bin/python" -B "$project_root/linux/install_generic.py" --project "$project_root" --component manager "$@"
