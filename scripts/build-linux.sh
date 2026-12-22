#!/usr/bin/env bash
# DVTrim 1.1.0 Linux build helper (thin wrapper around CMake).
# Usage: scripts/build-linux.sh [build-dir] [output-dir]
#   build-dir   CMake binary directory (default: build/linux)
#   output-dir  directory for libdvtrim.so and DVTrim.py (default: build/runtime)
# The default output is independent of the build directory: the CMake tree
# stays in build/linux while the runtime files go to build/runtime.
# The four fixed tables are bundled in cm29_data/.  A local kernel-object dump
# can still override them with DVTRIM_KOBJ=/path/to/kobj.bin (optional).
# The source root is never used as the default output, so an existing
# libdvtrim.so there is left untouched.
# Cargo is invoked by CMake; set CARGO_NET_OFFLINE=true to build offline.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/build/linux"
OUT="$ROOT/build/runtime"
POSITIONAL=0
CMAKE_ARGS=()

while [ "$#" -gt 0 ]; do
    case "$1" in
        -h|--help)
            echo "Usage: $0 [build-dir] [output-dir]"
            echo "  build-dir   default: build/linux"
            echo "  output-dir  default: build/runtime (receives libdvtrim.so and DVTrim.py)"
            exit 0
            ;;
        --build-dir)
            [ "$#" -ge 2 ] || { echo "[DVTrim] --build-dir needs a value" >&2; exit 2; }
            BUILD="$2"; shift ;;
        --output-dir)
            [ "$#" -ge 2 ] || { echo "[DVTrim] --output-dir needs a value" >&2; exit 2; }
            OUT="$2"; shift ;;
        -*)
            echo "[DVTrim] Unknown option: $1" >&2
            exit 2 ;;
        *)
            if [ "$POSITIONAL" -eq 0 ]; then
                BUILD="$1"; POSITIONAL=1
            elif [ "$POSITIONAL" -eq 1 ]; then
                OUT="$1"; POSITIONAL=2
            else
                echo "[DVTrim] Too many positional arguments: $1" >&2
                exit 2
            fi ;;
    esac
    shift
done

KOBJ_ARGS=()
if [ -n "${DVTRIM_KOBJ:-}" ]; then
    if [ ! -f "$DVTRIM_KOBJ" ]; then
        echo "[DVTrim] DVTRIM_KOBJ does not name an existing file: $DVTRIM_KOBJ" >&2
        exit 1
    fi
    KOBJ_ARGS=(-DDVTRIM_KOBJ="$DVTRIM_KOBJ")
fi

if ! command -v cmake >/dev/null 2>&1; then
    echo "[DVTrim] cmake was not found in PATH." >&2
    exit 1
fi

[ -n "$OUT" ] || OUT="$ROOT/build/runtime"
case "$BUILD" in /*) ;; *) BUILD="$PWD/$BUILD" ;; esac
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT" ;; esac

mkdir -p "$BUILD" "$OUT"

echo "[DVTrim] Configuring in $BUILD (output: $OUT)"
cmake -S "$ROOT" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release \
    "${KOBJ_ARGS[@]}" \
    -DDVTRIM_OUTPUT_DIR="$OUT"

echo "[DVTrim] Building libdvtrim.so"
cmake --build "$BUILD" --config Release --parallel

if [ ! -f "$OUT/libdvtrim.so" ]; then
    echo "[DVTrim] Build finished but $OUT/libdvtrim.so is missing." >&2
    exit 1
fi
cp -f "$ROOT/DVTrim.py" "$OUT/DVTrim.py"
echo "[DVTrim] Runtime files in $OUT: libdvtrim.so DVTrim.py"
