This project was developed with AI. Verify the output on a short clip before processing a full title.

# DVTrim

A VapourSynth plugin for Dolby Vision CM 2.9 HDR-to-SDR tone mapping using L1/L2 metadata.

**DVTrim v1.0.0 does not yet support Dolby Vision CM 4.0 or L8 metadata.**

Converts an already FEL-baked YUV420P12 BT.2020/PQ limited clip to YUV420P16
BT.709 SDR limited. Python handles
metadata and VapourSynth wiring; a C++20 kernel performs pixel processing.

- [docs/BUILD.md](docs/BUILD.md): dependencies, build scripts, compiler
  flags, packaging, CI and release limits
- [docs/ALGORITHM.md](docs/ALGORITHM.md): metadata rules, CM parameters,
  pixel pipeline, native kernel, LUT formats
- [CHANGELOG.md](CHANGELOG.md): project status and changes
- [NOTICE.md](NOTICE.md): unofficial-project status, LUT authorization and packaging notices
- [LICENSE](LICENSE): MIT License (source code, scripts, and documentation); LUT data is excluded
- Chinese documentation: [README.zh-CN.md](README.zh-CN.md)

DVTrim is an unofficial, independent project. It has not been validated for
consistency against official reference output and makes no certification
claim.

## Layout

```text
DVTrim/
├── DVTrim.py            # Only module entry point: DVTrim.DVTrim(clip, l1_path, l2_path=None, ...)
├── dv_cm29.py           # CM 2.9 metadata parsing and Python reference pipeline
├── src/
│   ├── planes.cpp       # C++20 pixel kernel (exports convert)
│   ├── embedded.cpp     # Embedded LUT accessors and SHA-256 verification
│   ├── color.hpp        # Colour helpers
│   ├── export.hpp       # C ABI export macro
│   └── kernel.hpp       # C ABI declarations
├── dv_cm29_data/        # Two fixed LUT inputs tracked by git (the only tracked .bin files)
├── scripts/
│   ├── gen_embedded_data.py  # Generates portable read-only C++ arrays
│   ├── build-linux.sh   # One-click CMake build for GCC/Clang (Linux)
│   ├── build-msvc.bat   # One-click CMake build for MSVC
│   ├── build-mingw.bat  # One-click CMake build for MinGW-w64
│   └── package.py       # Source/binary release archives and SHA256SUMS
├── docs/BUILD.md        # Build, packaging, CI and release notes
├── docs/ALGORITHM.md    # Algorithm notes
├── .github/workflows/
│   ├── ci.yml           # Ubuntu GCC + Windows MSVC matrix (push/PR)
│   └── release.yml      # v* tag: CI gate, then publish packages + SHA256SUMS
├── CMakeLists.txt       # Unified C++20 AVX2 strict-FP CMake configuration
├── Makefile
├── NOTICE.md            # Project status, LUT authorization and packaging notices
├── LICENSE              # MIT License (project code, scripts, docs; excludes LUT data)
├── CHANGELOG.md
├── README.zh-CN.md
└── requirements.txt     # numpy, vapoursynth
```

## Entry points

| Entry point | Status |
| --- | --- |
| `import DVTrim; DVTrim.DVTrim(clip, l1_path, l2_path=None, ...)` | Only public module entry point |
| `dv_cm29.hdr_to_sdr(clip, ...)` | Lower-level function; uses the Python reference pipeline and accepts `_renderer` |
| `libdvtrim.so` / `dvtrim.dll` | Native library loaded next to `DVTrim.py` (shared by `DVTrim.py` and `dv_cm29.py`); exports `convert`, `dvtrim_verify_embedded`, `dvtrim_lut65_data`, `dvtrim_ranges_data` |
| `DVTRIM_THREADS`, `OMP_NUM_THREADS` | Thread-limit variables (`DVTRIM_THREADS` wins when both are set) |

The native library must be rebuilt on the target platform; no prebuilt
library is committed to the repository.

## Dependencies

Runtime (`requirements.txt`): Python 3, `numpy`, and `vapoursynth` (Python
bindings and native core). The file has no version pins; CI uses Python 3.12
and local verification used Python 3.14, NumPy 2.5.5, and VapourSynth R82.
Building the native kernel needs a C++20 compiler (GCC 11+ or Clang, MSVC
2022, or MinGW-w64), CMake 3.20+ for the one-click scripts (or just GNU Make
for the simple path), and an x86-64 CPU with AVX2. No VapourSynth headers,
OpenMP, or Python package is needed for the C++ build.

```sh
python3 -m pip install -r requirements.txt   # only if NumPy/VapourSynth are missing
```

## Build and self-test

```sh
scripts/build-linux.sh [build-dir]      # CMake, default build/linux
scripts\build-msvc.bat [build-dir]      # CMake, default build\msvc
scripts\build-mingw.bat [build-dir]     # CMake, default build\mingw
make                                    # simple Linux path, no CMake
```

Each CMake script writes `libdvtrim.so` or `dvtrim.dll` to the project root
next to `DVTrim.py`; import libraries, PDBs, and object files stay in the
build directory. The build uses C++20, AVX2, no AVX-512, and strict floating
point (`-fno-fast-math -ffp-contract=off` for GCC/MinGW, `/fp:precise` for
MSVC); do not enable fast-math or FP contraction, because rounding must match
the reference. The loader looks for `dvtrim.dll` or `libdvtrim.dll` on
Windows and `libdvtrim.so` elsewhere. Full build details and flags are in
[docs/BUILD.md](docs/BUILD.md).

No test suite is bundled. After building, a quick self-test checks that the
native library loads, `convert` is exported, and the embedded LUT data is
readable:

```sh
python3 -c "import ctypes, pathlib, DVTrim; lib = ctypes.CDLL(str(pathlib.Path('libdvtrim.so').resolve())); assert hasattr(lib, 'convert'); lut, ranges = DVTrim.cm.get_lut(); print('convert ok, LUT', lut.shape, len(ranges))"
```

## LUT data embedding

Two **fixed LUT files** are build-time inputs. They live in `dv_cm29_data/`
next to `dv_cm29.py`, are the only binary files tracked by git, and are the
only `.bin` files allowed by `.gitignore`; every other file in that directory
stays local:

```text
dv_cm29_data/
├── builtin_lut_65.bin   # 3 x 65 x 65 x 65 little-endian float32 cube (3,295,500 bytes)
└── lutobj_0x300.bin     # header with 9 little-endian float32 range values at offset 0x80
```

At build time `scripts/gen_embedded_data.py` (Python standard library only)
converts both files into portable read-only C++ byte arrays in the build
directory, together with their byte lengths and SHA-256 digests. The shared
library embeds the arrays in read-only memory; the native runtime verifies
both lengths and digests once, and `DVTrim.py` and `dv_cm29.py` both obtain
the data through the same loaded library and C ABI
(`dvtrim_lut65_data`, `dvtrim_ranges_data`, `dvtrim_verify_embedded`). No LUT
file is read from disk at runtime, so the Python modules, the native library,
and any other files can be copied together without `dv_cm29_data/`.
Missing or malformed input files fail the build. Compiling the project and
having L1/L2 metadata cannot generate these two fixed files; the original
files are distributed in the source package.

The **tone LUT** is different: it is a 4096-entry table generated dynamically
in memory at runtime from the L1/L2 metadata (`build_tone_lut` in
`dv_cm29.py`). It is not a file and needs no external data.

Distribution: the **source package** contains the original
`dv_cm29_data/builtin_lut_65.bin` and `dv_cm29_data/lutobj_0x300.bin`
byte-for-byte, together with `scripts/gen_embedded_data.py` and the build
scripts. The **platform packages** contain no external `.bin` file and no
`dv_cm29_data/` directory: they ship three runtime files (`DVTrim.py`,
`dv_cm29.py`, and `libdvtrim.so` or `dvtrim.dll`) plus the necessary
documentation and licence notices, with the LUT bytes embedded inside the
native library. The two files, including their embedded copies, are
distributed with the project on the basis of the project owner's own
distribution rights for that LUT data. **This project does not grant you any
additional right or license to the LUT data; the MIT License in `LICENSE`
does not cover it.** Any use, copying, forwarding, or redistribution of LUT
data depends on its own source and on the authorization of its rights holder;
see [NOTICE.md](NOTICE.md).

## Usage

```python
from pathlib import Path
import sys
sys.path.insert(0, '/path/to/DVTrim')

import DVTrim

base = Path(__file__).resolve().parent
sdr = DVTrim.DVTrim(hdr, base / 'L1.json', base / 'L2.json')
sdr.set_output()
```

`hdr` must be a YUV420P12 VideoNode already aligned to the metadata frame
numbers. Omit `l2_path` for neutral trims. `md_min`, `md_peak`, `tgt_min`,
`tgt_peak` are in nits; `diag_m` and `diag_t` are in inches. No L6 is read;
the fixed gamut LUT files are used even for custom target peaks. See
[docs/ALGORITHM.md](docs/ALGORITHM.md) for the metadata rules.

Optional environment variable `DVTRIM_THREADS` (or `OMP_NUM_THREADS` when
unset) limits worker threads; under VapourSynth the default is no extra
workers.

## CI and release

`.github/workflows/ci.yml` runs on pushes (except `v*` tags), pull requests,
and manual dispatch, with a two-platform matrix: Ubuntu 24.04 GCC and
Windows Server 2022 MSVC with the real Visual Studio C++ toolchain
(`ilammy/msvc-dev-cmd`). It compiles the native kernel with CMake + Ninja,
verifies compiler identity, strict FP flags, and the exported `convert`
symbol, checks that the native library loads and exposes `convert`, and
smoke-tests `scripts/package.py` without publishing anything. Both platform
jobs check that the generated embedding metadata matches the tracked LUT
inputs (size and SHA-256), that the exported embedded-data accessors return
both images with matching length and digest, and that the native library
contains the input bytes. CI runs no conversion.

`.github/workflows/release.yml` runs for `v*` tags (for example `v1.0.0`). It
first runs the full CI matrix through `workflow_call`; only if both platform
jobs pass does it build and validate the source package, check the Linux and
Windows packages built by the matrix, write `SHA256SUMS`, and publish a GitHub
Release. The tag version must match the `project(DVTrim VERSION ...)` value in
`CMakeLists.txt` (currently `1.0.0`).

Release packages (all contain the documentation set `README.md`,
`README.zh-CN.md`, `NOTICE.md`, `LICENSE`, `CHANGELOG.md`, `docs/BUILD.md`,
`docs/ALGORITHM.md`, `DVTrim.py`, `dv_cm29.py`, and `requirements.txt`):

```text
DVTrim-<version>-linux-x86_64.zip   # 3 runtime files + docs: DVTrim.py, dv_cm29.py, libdvtrim.so (embedded LUT)
DVTrim-<version>-windows-x64.zip    # 3 runtime files + docs: DVTrim.py, dv_cm29.py, dvtrim.dll (embedded LUT)
DVTrim-<version>-source.zip         # full source tree, build scripts, and both original LUT .bin files
SHA256SUMS                          # SHA-256 of the three archives
```

Platform packages have no `dv_cm29_data/` directory and no `.bin` file.
`scripts/package.py` validates every archive after creation: it rejects
caches and build artifacts in all archives, rejects any `.bin` file or
`dv_cm29_data/` entry in platform packages, and requires the source package
to carry the two LUT inputs byte-for-byte. For platform packages it checks the
generated embedding metadata (size and SHA-256) against the LUT inputs and
confirms that the native library contains the input bytes. The local release
command sequence is:

```sh
scripts/build-linux.sh
python3 scripts/package.py --platform source  --out dist
python3 scripts/package.py --platform linux   --out dist
python3 scripts/package.py --checksums --out dist
```

Release limits:

- **LUT data is shipped only as described above, under separate authorization.**
  The source package carries the two original LUT files; platform packages
  carry them only embedded in the native library. The MIT License in
  `LICENSE` does not cover the LUT files or their embedded copies. No other
  LUT file is included, and no additional rights to LUT data are granted.
- The Windows package requires a Windows build (`dvtrim.dll` from MSVC CI or
  a local Windows build); it cannot be produced on Linux. A Linux package
  contains `libdvtrim.so` built on Linux x86-64 with AVX2.
- The workflows publish only from GitHub when a `v*` tag is pushed by the
  project owner; nothing is uploaded from a developer machine, and the
  version tag must match `CMakeLists.txt`.
- macOS, ARM, and non-AVX2 CPUs are not supported.

See [docs/BUILD.md](docs/BUILD.md) for details.

## License

The DVTrim source code, scripts, and documentation are licensed under the MIT
License (Copyright (c) 2026 P0RCO-R); see `LICENSE`. Third-party runtime
dependencies remain under their own licenses (VapourSynth LGPL-2.1-or-later,
NumPy BSD-3-Clause). The two fixed LUT files, and their copies embedded in
the native library, are third-party LUT data under separate authorization;
they are not covered by `LICENSE` and no additional rights to them are
granted; see [NOTICE.md](NOTICE.md).
