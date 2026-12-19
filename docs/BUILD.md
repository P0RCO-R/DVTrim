# DVTrim build guide

This document describes how to build the DVTrim native kernel, how the build
is kept numerically identical to the Python reference, and how packages are
produced. It covers Linux and Windows; other platforms are not supported by
the current scripts.

## 1. Components and requirements

| Component | Requirement |
| --- | --- |
| Python runtime | Python 3 with `numpy` and `vapoursynth` (see `requirements.txt`) |
| Native compiler | C++20: GCC 11+ or Clang (Linux), MSVC 2022 or MinGW-w64 (Windows) |
| CMake | 3.20 or newer for the one-click scripts; the plain `Makefile` needs only GNU Make |
| CPU | x86-64 with AVX2; AVX-512 is explicitly disabled |

Building the C++ kernel does not need VapourSynth headers, OpenMP, or any
third-party Python package; CMake only needs a Python 3 interpreter (standard
library only) to run `scripts/gen_embedded_data.py`, and the `Makefile` uses
`python3` (override with `PYTHON=`). The kernel is a shared library loaded
with `ctypes` by both `DVTrim.py` and `dv_cm29.py`; it exports the original
C function `convert` plus the read-only embedded data accessors
`dvtrim_verify_embedded`, `dvtrim_lut65_data`, and `dvtrim_ranges_data`.

Tested locally for this release: Linux x86-64, GCC 16.2, CMake 4.3, Python
3.14, NumPy 2.5.5, VapourSynth R82. CI uses Ubuntu 24.04 (GCC) and Windows
Server 2022 (MSVC) with Python 3.12.

## 2. Layout the loader expects

The loader in `DVTrim.py` looks for the native library next to `DVTrim.py`:

- Linux and other non-Windows systems: `libdvtrim.so`
- Windows: `dvtrim.dll` (or `libdvtrim.dll`)

The CMake build always writes the runtime library to the project root (the
`DVTRIM_OUTPUT_DIR` cache variable, default: source root), regardless of the
build directory. Import libraries, object files, PDBs, and probe binaries stay
inside the out-of-source build directory. The `Makefile` writes
`libdvtrim.so` to the project root as well.

`dv_cm29.py` loads the same native library through its own `_native_library()`
helper (which `DVTrim.py` reuses), so the Python modules and the native
library must stay in the same directory. The fixed LUT data is embedded in
the native library; `dv_cm29_data/` is only a build-time input and is not
needed at runtime. The two fixed LUT inputs in `dv_cm29_data/` are tracked by
git (the only tracked `.bin` files) and are included in the source package;
see `NOTICE.md` and `README.md`.

## 3. Building on Linux

### 3.1 CMake one-click script

```sh
scripts/build-linux.sh [build-dir]
```

- Default build directory: `build/linux`.
- Configures with `cmake -S . -B <build-dir> -DCMAKE_BUILD_TYPE=Release` and
  builds with `cmake --build <build-dir> --config Release --parallel`.
- Requires `cmake` in `PATH`. The generator is CMake's default for the
  platform (Makefiles or Ninja, depending on the environment).

### 3.2 Direct CMake commands

```sh
cmake -S . -B build/linux -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=g++
cmake --build build/linux --parallel
```

CI uses exactly these commands and then checks that `libdvtrim.so` exists and
exports the symbol `convert` (the embedded data accessors
`dvtrim_verify_embedded`, `dvtrim_lut65_data`, and `dvtrim_ranges_data` are
exported as well):

```sh
nm -D --defined-only libdvtrim.so | grep -E ' T convert$'
```

The generator runs as part of the build and writes
`<build-dir>/generated/dvtrim_embedded_data.{hpp,cpp}`. Changing
`dv_cm29_data/*.bin` or `scripts/gen_embedded_data.py` triggers regeneration
and relinking automatically.

### 3.3 Makefile (simple path)

```sh
make            # builds libdvtrim.so in the project root
make clean      # removes libdvtrim.so and libdvtrim.so.tmp
```

The `Makefile` compiles `src/planes.cpp`, `src/embedded.cpp`, and the
generated data source directly with `$(CXX)` (default `g++`) and the same
strict flags as CMake; the generated files live in `build/generated/`. It
uses `python3` unless `PYTHON` is overridden. Override `CXX` or `CXXFLAGS`
only if you keep the flags listed in section 5.

## 4. Building on Windows

### 4.1 MSVC

```bat
scripts\build-msvc.bat [build-dir]
```

- Default build directory: `build\msvc`.
- Inside a Developer Command Prompt (`cl.exe` in `PATH`) the script uses
  Ninja when available, otherwise NMake Makefiles.
- Outside a Developer Command Prompt it lets CMake locate the installed
  Visual Studio generator with `-A x64`.
- Output: `dvtrim.dll` in the project root; `.lib`, `.exp`, and `.pdb` stay
  in the build directory.
- Requires the Visual Studio Build Tools with the "Desktop development with
  C++" workload.

### 4.2 MinGW-w64

```bat
scripts\build-mingw.bat [build-dir]
```

- Default build directory: `build\mingw`.
- Requires `cmake`, `g++`, and (preferred) `ninja` in `PATH`.
- Links with `-static`, so `dvtrim.dll` does not depend on MinGW runtime DLLs.
- Output: `dvtrim.dll` in the project root.

## 5. Compiler and floating-point flags

The build must reproduce the Python reference bit for bit. Rounding depends
on separate multiply and add operations, so fast-math and floating-point
contraction are forbidden.

| Toolchain | Flags used by CMake |
| --- | --- |
| GCC / Clang (Linux, non-Windows) | `-O3 -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off -Wall -Wextra -fvisibility=hidden` |
| MinGW-w64 | same flags; link with `-static` |
| MSVC | `/std:c++20 /O2 /EHsc /arch:AVX2 /fp:precise /permissive- /W4 /utf-8` |

CMake appends the strict floating-point options last so they win over any
earlier `-O3` default. On MSVC, `/fp:precise` is repeated last for Ninja.
Do not add `-ffast-math`, `-Ofast`, `/fp:fast`, `/fp:contract`, FMA
contraction, or `/arch:AVX512`.

CI verifies the flags in `build/ci/build.ninja` and the compiler identity in
`CMakeCXXCompiler.cmake` for both platforms, so a toolchain change that drops
them fails the build.

## 6. LUT data embedded at build time

DVTrim needs two fixed LUT files in `dv_cm29_data/` next to `dv_cm29.py` as
build-time inputs:

```text
dv_cm29_data/
├── builtin_lut_65.bin   # 3 x 65 x 65 x 65 little-endian float32 cube (3,295,500 bytes)
└── lutobj_0x300.bin     # header with 9 little-endian float32 range values at offset 0x80 (at least 164 bytes)
```

CMake fails at configure time and the generator fails the build if either
input is missing or has the wrong size. During the build,
`scripts/gen_embedded_data.py` (Python standard library only) writes
`generated/dvtrim_embedded_data.hpp` and `generated/dvtrim_embedded_data.cpp`
in the build directory: the two byte images as portable `const` read-only
C++ arrays split into 4 KiB chunks (MSVC initializer limits), plus their
byte lengths and SHA-256 digests. CMake and the `Makefile` regenerate these
files automatically when the inputs or the generator change; unchanged
output keeps its timestamp so dependent objects are not rebuilt.

The runtime never opens a `.bin` file. `src/embedded.cpp` verifies both
embedded images (size and SHA-256) once, publishes the result atomically,
and returns read-only pointers and lengths through the C ABI
`dvtrim_lut65_data` / `dvtrim_ranges_data` / `dvtrim_verify_embedded`. If
verification fails the accessors return null and `convert` returns `-1`.
`DVTrim.py` and `dv_cm29.py` share the same loaded library, and both the
Python reference pipeline and the native kernel use the embedded LUT.

These input files are tracked by git (`.gitignore` ignores every other
`.bin` file and every other entry under `dv_cm29_data/`) and are included in
the source package, so a checkout or source archive builds without any
additional LUT input. Compiling the project and having L1/L2 metadata cannot
generate them. The two files, and the copies embedded in the native library,
are distributed on the basis of the project owner's own distribution rights
for that LUT data, under separate authorization; they are not covered by the
MIT License and no additional rights are granted to you. See `NOTICE.md`.

The tone LUT is separate: it is a 4096-entry float32 table generated in
memory at runtime from the L1/L2 metadata (`build_tone_lut` in `dv_cm29.py`).
It is not a file and needs no external data.

## 7. Self-test

There is no bundled test suite. After building, run a quick smoke test in
Python. This only checks that the native library loads, `convert` is exported,
and the embedded LUT data is readable and verified:

```sh
python3 -c "import ctypes, pathlib, DVTrim; lib = ctypes.CDLL(str(pathlib.Path('libdvtrim.so').resolve())); assert hasattr(lib, 'convert'); lut, ranges = DVTrim.cm.get_lut(); print('convert ok, LUT', lut.shape, len(ranges))"
```

On Windows use `dvtrim.dll` instead of `libdvtrim.so`. A full conversion
needs your own YUV420P12 BT.2020/PQ limited clip and L1/L2 JSON metadata:

```python
import DVTrim
sdr = DVTrim.DVTrim(hdr_clip, "L1.json", "L2.json")   # omit L2 for neutral trims
sdr.set_output()
```

`DVTRIM_THREADS` (or `OMP_NUM_THREADS` when unset) limits worker threads;
under VapourSynth no extra workers are used by default.

## 8. Packaging

`scripts/package.py` builds release archives from the working tree and uses
only the Python standard library. Run it from the project root after building
the native library.

```sh
python3 scripts/package.py --platform source  --out dist   # DVTrim-<version>-source.zip
python3 scripts/package.py --platform linux   --out dist   # DVTrim-<version>-linux-x86_64.zip (needs libdvtrim.so)
python3 scripts/package.py --platform windows --out dist   # DVTrim-<version>-windows-x64.zip (needs dvtrim.dll)
python3 scripts/package.py --checksums --out dist          # SHA256SUMS for all DVTrim-*.zip in dist
python3 scripts/package.py --inspect dist/DVTrim-1.0.0-linux-x86_64.zip
```

- Version: taken from `--version`, else the `DVTRIM_PACKAGE_VERSION`
  environment variable, else `project(DVTrim VERSION ...)` in `CMakeLists.txt`
  (currently `1.0.0`). A leading `v` is stripped.
- `--platform linux` requires a Linux ELF `libdvtrim.so` in the project root;
  `--platform windows` requires a PE `dvtrim.dll`. The script fails if the
  file is missing or has the wrong format.
- Each archive has a single top-level directory (`DVTrim-<version>` for
  source, `DVTrim-<version>-linux-x86_64` or `DVTrim-<version>-windows-x64`
  for binaries) and contains:
  - every package: `README.md`, `README.zh-CN.md`, `NOTICE.md`, `LICENSE`,
    `CHANGELOG.md`, `docs/BUILD.md`, `docs/ALGORITHM.md`, `DVTrim.py`,
    `dv_cm29.py`, and `requirements.txt`;
  - binary packages additionally: the native library (`libdvtrim.so` or
    `dvtrim.dll`) and nothing else: three runtime files, the documentation
    set, and `requirements.txt`. There is no `dv_cm29_data/` directory and no
    external `.bin` file;
  - source package additionally: `CMakeLists.txt`, `Makefile`, `.gitignore`,
    `.github/workflows/`, `src/`, `scripts/`, and the two original LUT inputs
    `dv_cm29_data/builtin_lut_65.bin` and `dv_cm29_data/lutobj_0x300.bin`
    (with `scripts/gen_embedded_data.py` and the build scripts, so the
    embedded arrays can be regenerated).
- After writing each archive the script re-opens it and rejects caches and
  build artifacts in every archive, rejects any `.bin` file or
  `dv_cm29_data/` entry in binary packages, and requires the source package to
  contain the two LUT inputs byte-for-byte equal to the working-tree files
  (the script fails if a LUT input is missing). For binary packages it reads
  the generated embedding header under `build/`, checks that the recorded
  sizes and SHA-256 digests match the current LUT inputs, and confirms that
  the native library contains the raw bytes of both inputs; a stale or
  mismatched library is rejected, so rebuild before packaging. It also checks
  that `NOTICE.md` documents the LUT terms and the separate LUT authorization
  and that `LICENSE` is the MIT License. A failed check deletes the archive.
  Binary packages contain the embedded LUT bytes only inside the native
  library.
- Archive timestamps come from `SOURCE_DATE_EPOCH` when set, otherwise
  1980-01-01; entries are sorted, so identical inputs give identical archives.
- The script never downloads or modifies LUT files and does not apply the
  MIT License to LUT data. It copies the two LUT inputs into the source
  archive unchanged and packages the already-built native library as is.

The binary package does not include the C++ runtime of the platform: on Linux
`libdvtrim.so` links against the system `libstdc++`, `libm`, `libgcc_s`, and
`libc`; on Windows `dvtrim.dll` uses the MSVC runtime (or is static for
MinGW-w64).

## 9. Continuous integration and release limits

`.github/workflows/ci.yml` runs on pushes (except `v*` tags), pull requests,
and manual dispatch, and is also called by the release workflow. Matrix:
Ubuntu 24.04 with GCC and Windows Server 2022 with MSVC. Steps: build with
CMake + Ninja, verify compiler identity, strict flags, and exported `convert`;
load the native library and check that `convert` is callable; verify that the
generated embedding metadata matches the tracked LUT inputs (size and
SHA-256), that `dvtrim_verify_embedded` succeeds and both embedded-data
accessors return the expected lengths and SHA-256 digests, and that the
native library contains the raw bytes of both inputs; validate the package
archives. CI does not run a conversion.

`.github/workflows/release.yml` runs only on `v*` tags. It calls the full CI
matrix first; only if every job passes does the publish job check that the
tag matches the `CMakeLists.txt` version, rebuild the source package, inspect
all three archives (source package: both original LUT files byte-for-byte;
platform packages: no `.bin` file or `dv_cm29_data/` entry, embedded metadata
and raw LUT bytes present in the native library), write `SHA256SUMS`, and
create or update the GitHub Release with generated notes that describe the
package contents and the LUT authorization notice.

Limits to be aware of:

- CI proves the build, the exported symbols, the dynamic-library load, the
  embedded LUT integrity (size and SHA-256), and the packaging checks. It
  does not run a conversion; conversions must be tested locally with a clip
  and L1/L2 metadata.
- The Windows package is produced by the MSVC CI job on a tag; the Linux
  package is built locally or on the Linux CI job.
- Nothing in this repository uploads, publishes, or pushes anything from a
  developer machine; publishing happens only through the tag-driven GitHub
  workflow when the project owner pushes a `v*` tag.
- Project code, scripts, and documentation are licensed under the MIT License
  (`LICENSE`, Copyright (c) 2026 P0RCO-R). The two fixed LUT files and their
  embedded copies are under separate authorization and are not covered by the
  MIT License; see `NOTICE.md`.
- DVTrim is an unofficial, independent project, was developed with AI, has
  not been validated for consistency against official reference output, and
  makes no certification claim. Verify the output on a short clip before
  processing a full title.
- No macOS, ARM, or non-AVX2 build is provided.
