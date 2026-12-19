#!/usr/bin/env bash
# One-click Linux build for the DVTrim native kernel (C++20, AVX2, strict FP).
# Usage: scripts/build-linux.sh [build-dir]
# The shared library is written to the project root as libdvtrim.so next to
# DVTrim.py; all other build output stays in build-dir (default: build/linux).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/build/linux"

while [ "$#" -gt 0 ]; do
    case "$1" in
        -h|--help)
            echo "Usage: $0 [build-dir]"
            exit 0
            ;;
        -*)
            echo "[DVTrim] Unknown option: $1" >&2
            exit 2
            ;;
        *) BUILD="$1" ;;
    esac
    shift
done

if ! command -v cmake >/dev/null 2>&1; then
    echo "[DVTrim] cmake was not found in PATH." >&2
    exit 1
fi

case "$BUILD" in
    /*) ;;
    *) BUILD="$PWD/$BUILD" ;;
esac

echo "[DVTrim] Configuring in $BUILD"
cmake -S "$ROOT" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release

echo "[DVTrim] Building libdvtrim.so"
cmake --build "$BUILD" --config Release --parallel

if [ ! -f "$ROOT/libdvtrim.so" ]; then
    echo "[DVTrim] Build finished but libdvtrim.so is missing." >&2
    exit 1
fi
echo "[DVTrim] Built $ROOT/libdvtrim.so"
