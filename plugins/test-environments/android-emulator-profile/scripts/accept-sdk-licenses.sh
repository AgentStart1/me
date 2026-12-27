#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
binary="$(node "$root/android-tools.mjs" android-emulator-profile path)"
exec "$binary" accept-sdk-licenses "$@"
