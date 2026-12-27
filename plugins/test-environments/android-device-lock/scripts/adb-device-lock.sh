#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
binary="$(node "$root/android-tools.mjs" android-device-lock path)"
export MSYS2_ARG_CONV_EXCL="/data/local/tmp;--lock-path=/data/local/tmp"
exec "$binary" "$@"
