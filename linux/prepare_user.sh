#!/usr/bin/env bash
# Compatibility entry point; all speech choices are handled by the main installer.
set -euo pipefail
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/../install.sh" --no-services "$@"
