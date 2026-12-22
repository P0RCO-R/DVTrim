# Changelog

## 1.1.0 — local build, not published

- **Breaking:** replace JSON paths and display knobs with `DVTrim.DVTrim(clip, rpu="RPU.bin")`. Input is YUV420P12 only. Rebuild the native library; the 1.0 ABI is incompatible.
- Read external metadata with libdovi, apply per-frame source PQ, matrices, biases, L1, 100-nit L2 and dynamic L5. Warn and repeat final metadata on a short valid stream.
- Replace the fixed 65³ pipeline with dynamic tone tables and an AVX2 colour kernel. Output 10-bit SDR codes left-aligned in YUV420P16. Preserve timing, remove stale HDR properties.
- Bundle the four fixed CM 2.9 tables under `cm29_data/` (distributed under the project owner's LUT distribution rights; see `NOTICE.md`), so a default production build needs no extra data file. `DVTRIM_KOBJ` remains an optional local override. Data-free core tests and source-only packaging remain available.
- See `docs/V1_1_ISSUES.md` for remaining extreme-input discrepancies and `docs/V1_1_VALIDATION.md` for scope.

## 1.0.0 — historical notes (not current usage)

### Project and naming

- The project is named **DVTrim**. `DVTrim.py` is the only module entry point:
  `import DVTrim; DVTrim.DVTrim(clip, ...)`. No other module name is provided.
- The native library is `libdvtrim.so` on Linux and `dvtrim.dll` on Windows,
  loaded from the directory that contains `DVTrim.py`. The exported C
  function is still named `convert`.
- The environment variable `DVTRIM_THREADS` (or `OMP_NUM_THREADS` if unset)
  limits worker threads.

### Algorithm and runtime

- Converts an already FEL-baked YUV420P12 BT.2020/PQ limited clip to
  YUV420P16 BT.709 SDR limited using Dolby Vision CM 2.9 L1/L2 metadata.
- Python reference pipeline (`dv_cm29.py`) and C++20 native kernel
  (`src/planes.cpp`, `src/color.hpp`) produce identical pixels. See
  `docs/ALGORITHM.md`.
- L1/L2 metadata is validated strictly at graph construction; missing L2
  raises when a path is given, neutral trims are used when it is omitted.
- The two fixed LUT inputs (`dv_cm29_data/builtin_lut_65.bin` and
  `dv_cm29_data/lutobj_0x300.bin`) are embedded byte-for-byte into the native
  shared library at build time by `scripts/gen_embedded_data.py` (Python
  standard library only) as portable read-only C++ arrays with size and
  SHA-256 metadata. The runtime never reads `.bin` files from disk; the
  native library verifies both embedded images once (thread-safe) and exposes
  read-only pointers and lengths through the C ABI (`dvtrim_lut65_data`,
  `dvtrim_ranges_data`, `dvtrim_verify_embedded`) while keeping the original
  `convert` ABI. `DVTrim.py` and `dv_cm29.py` share one loaded library, and
  both the Python reference and the native kernel read the embedded data.
  The two original `.bin` files are the only binary files tracked by git
  (`.gitignore` allows exactly those two) and are included byte-for-byte in
  the source package; compiling the project or having L1/L2 metadata cannot
  generate them. The tone LUT is generated dynamically at runtime from the
  metadata.
- Native library: strict floating point, AVX2 only, no AVX-512, no OpenMP
  dependency.

### Build, CI and packaging

- Unified CMake configuration (`CMakeLists.txt`) for GCC/Clang, MinGW-w64,
  and MSVC with one-click scripts `scripts/build-linux.sh`,
  `scripts/build-msvc.bat`, and `scripts/build-mingw.bat`; the simple
  `Makefile` remains. See `docs/BUILD.md`.
- CI matrix (`.github/workflows/ci.yml`): Ubuntu 24.04 GCC and Windows
  Server 2022 MSVC, native build, strict-flag checks, exported `convert`
  check, dynamic-library load check, embedded-data export check (generated
  size/SHA-256 metadata against the tracked LUT inputs, `dvtrim_verify_embedded`,
  accessor lengths and digests, raw input bytes present in the native
  library), and packaging validation.
- Release workflow (`.github/workflows/release.yml`) publishes packages and
  `SHA256SUMS` only after the full CI matrix passes on a `v*` tag; the source
  package carries the two original LUT files and the platform packages carry
  no `.bin` file and no `dv_cm29_data/` directory.
- `scripts/package.py` builds source, Linux, and Windows archives and
  `SHA256SUMS`. Every package contains the documentation set (`README.md`,
  `README.zh-CN.md`, `NOTICE.md`, `LICENSE`, `CHANGELOG.md`, `docs/BUILD.md`,
  `docs/ALGORITHM.md`). Platform packages contain only the three runtime files
  (`DVTrim.py`, `dv_cm29.py`, and `libdvtrim.so` or `dvtrim.dll`) plus the
  documentation and `requirements.txt`; their embedded LUT is verified
  against the inputs during packaging. The source package contains the full
  source tree, the build scripts, and both original LUT `.bin` files. Caches
  and build artifacts are rejected during packaging and validation.

### Documentation and licensing

- Added `README.zh-CN.md`, `docs/BUILD.md`, `docs/ALGORITHM.md`,
  `CHANGELOG.md`, and a commented `requirements.txt`.
- `LICENSE` is the MIT License (Copyright (c) 2026 P0RCO-R) for the project
  source code, scripts, and documentation.
- Both READMEs state on their first line that the project was developed with
  AI and recommend verifying the output on a short clip before processing a
  full title. The project is unofficial and independent, has not been
  validated for consistency against official reference output, and makes no
  certification claim.
- The two fixed LUT files, and their copies embedded in the native library,
  are distributed with the project on the basis of the project owner's own
  distribution rights for that LUT data, under separate authorization. They
  are not covered by the MIT License, and no additional rights or license to
  LUT data are granted. Use, copying, forwarding, or redistribution of LUT
  data depends on its own source and on the authorization of its rights
  holder. See `NOTICE.md`.
