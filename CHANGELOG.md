# Changelog

## 1.2.2 — unreleased

This release adds a native VapourSynth 4 filter to the shared library and makes it the default path of `DVTrim()`. The Python signature, C ABI and output format are unchanged from 1.2.1. When upgrading, replace `DVTrim.py` and the native library together.

### Native filter and threading

- The shared library now builds `src/dvtrim_vs.cpp` against the vendored VapourSynth 4 plugin headers in `third_party/vapoursynth/` and exports `VapourSynthPluginInit2` (plugin identifier `com.dvtrim`, namespace `dvtrim`, function `DVTrim`). The argument signature is `clip:vnode;rpu:data;engine:data:opt;` and the output is `clip:vnode;`. The filter reuses the existing C ABI and mirrors the wrapper's frame-property policy.
- `DVTrim()` loads that plugin and returns the native node by default. The filter is registered with `fmParallel`; `getFrame` calls `dvt_render` directly and holds no global lock, so VapourSynth can schedule multiple frames in parallel. Each frame is rendered from its own frame number. The RPU is still parsed once at node creation.
- The older ctypes/`ModifyFrame` implementation remains only as a fallback when the plugin cannot be loaded or the running core has no `add_log_handler`. Plugin create errors are raised as `RuntimeError` and do not trigger the fallback. Plugin warnings are forwarded to the VapourSynth log and captured by the wrapper with `core.add_log_handler`; they are re-emitted with `warnings.warn` after creation. A module-level lock only serializes node creation and log capture.
- The public C ABI is unchanged from 1.2.1; `dvt_version()` returns `"1.2.2"` and the wrapper checks the same version.

### Data file names

- The bundled tables and test fixtures were renamed to neutral names: `cm29_data/tab_a.bin` … `tab_d.bin`, `lut_a.u16`, `pq_a.bin`, `mat_a.bin`; and `tests/native/data/core_*`, `frame_*`, `params_golden.h`, `rpu_golden.h`, `rpu/rec_*.rpu`. Binary contents and their SHA-256 digests are unchanged. The golden `.h` files that embed test-data paths were updated to the new names and their entries in `tests/native/data/SHA256SUMS` were recalculated.

### Tests

- `tests/test_vs.py` now has 19 tests and covers the plugin path (registration, direct call, warnings, errors, properties, concurrent rendering) and the forced fallback, including pixel equivalence between the two paths. On Linux x86-64 with VapourSynth R82, 19/19 passed.
- `tests/bench_plugin.py` is a manual throughput benchmark, not part of CTest. On the same Linux machine with a 1920x1080 synthetic clip, the plugin went from 6.19 fps at 1 caller thread to 30.96 fps at 8; the fallback measured about 6.2 fps. These are local measurements, not a general performance claim.
- `tests/native/test_api.py` and `tests/native/test_offline_api.cpp` check `dvt_version()` `"1.2.2"`.

### Packaging, CI and docs

- `scripts/package.py` includes `src/dvtrim_vs.cpp`, the vendored VapourSynth headers and licences, `tests/bench_plugin.py` and the new `docs/v1_2/V1_2_2_PLUGIN.md` in the source archive. Platform archives still contain only `DVTrim.py`, the native library and `docs/`.
- CI checks that `VapourSynthPluginInit2` is exported on Linux and validates the new source files in the source package.
- READMEs, `docs/BUILD.md`, `docs/ALGORITHM.md` and `docs/V1_2_ISSUES.md` describe the native filter, threading, fallback, build/test steps and known limits. `docs/v1_2/V1_2_2_PLUGIN.md` records the design.
- Windows builds are configured but were not verified locally for this release.

## 1.2.1 — released

This patch keeps the 1.2.0 Python interface and C ABI. When upgrading, replace `DVTrim.py` and the native library together.

### Fixes

- Both engines now stop with an `RPU frame 0` error if non-zero data precedes the first Annex B start code. Previously, a damaged first start code could shift the metadata for the entire clip by one frame. Leading zeros and single bare NALs still work.
- SDR frames no longer carry over HDR or Dolby Vision properties just because their names lack a leading underscore. Timing, sample aspect ratio and unrelated properties are preserved.

### Setup and performance

- Platform archives now open to two runtime files and a `docs/` directory. The guides, notices and licences are all under `docs/`.
- Opening a clip no longer copies every RPU payload. Both engines read from a shared file buffer and parse only the records the video needs.
- The default engine groups warnings as it reads the timeline. In a 50,000-frame L8 test, peak memory fell from about 93 MiB to 63 MiB. This change affects clip creation, not per-frame rendering. The benchmark details are in `docs/v1_2/V1_2_1_P2_02.md` and `docs/v1_2/V1_2_1_P2_03.md` in the source tree.

### Tests

The Python suites now run with the bundled RPUs and synthetic clips. They report missing external fixtures as skips rather than stopping before the built-in tests run. See the `BUILD.md` guide for instructions.

## 1.2.0 — local build, not published

- **Default engine is now cm_offline** (CM 2.9 target 1, kernel A/B, 65³ LUT). `dvt_create()` and `DVTrim(..., engine="cm_offline")` use it; the 1.1.0 DEE math and metadata policy remain available through `dvt_create_ex(engine = DVT_ENGINE_DEE)` and `DVTrim(..., engine="dee")`.
- **Metadata selection (decision C):** any L2 block in a frame disables L8 for that frame; L2 recognises only target_max_pq {2081, 2851, 3079} (TID 1 > 28 > 49, last same-TID block wins); any non-whitelisted L2 target emits `DVT_WARN_L2_UNKNOWN_TARGET` even when a known target wins; without any L2 block the first L8 block in RPU order locks the TID (any TID, last same-TID block, its six trim fields are used 1:1); without L2 and L8 the trim is neutral. Missing, duplicate, fallback and unknown-target conditions are warnings, never errors. The 1.1.0 "no effective 2081" and "duplicate 2081" errors are removed.
- **New C ABI:** `dvt_create_ex`, `dvt_warning_event` (72 B), `dvt_warning_fn2`, `dvt_engine`, `dvt_warning_code` (1–16), `DVT_WARN_MODE_*`, `dvt_create_opts` (32 B). Warning modes: aggregate (default), per-frame, verbose, none. `dvt_create()` keeps the old `dvt_warning` callback (short RPU only, 1.1.0 text); metadata warnings are delivered only through `dvt_create_ex`. `dvt_version()` returns `"1.2.0"`. `dvt_create_ex` is exported in `cm29_exports.map`.
- **L5:** active-area geometry, empty-area errors and the R07 right-edge tail are unchanged from 1.1.0. Margin rows/columns use a neutral-trim CM29Params (slope=1, offset=0, power=1, chroma=0, edge=1) but still run the base curve and the 65³ LUT.
- **R07 without L5 (P1-B3d):** R07 applies to every frame with width ≥ 8, including frames without an L5 block (`R = 0`); `has_l5 == false` ignores the L5 offsets but still bypasses the R07 tail, matching 1.1.0. An all-zero L5 block is equivalent to no L5 under cm_offline (the DEE "no L5 clamps a positive Offset" rule does not apply). The `r07_10x6` golden now uses a non-neutral trim and bypasses its last 6 columns.
- **Audit follow-up (P1-B3d):** Windows `test_offline_api` copies `dvtrim.dll` next to the test executable; `decode_pq_A` clamps the LUT0 index to 930 (defensive, reachable domain unchanged, scalar and AVX2 agree); documentation corrected (metadata-warning ownership, L5 caveat scoped to DEE, F16C/CPUID wording, data-rights wording, create-time parameter errors, R04/R05 coverage gap, `den == 0` unconfirmed risk). See `docs/v1_2/P1_b3d_audit_fixes.md`.
- **Fixed input matrices:** the cm_offline engine uses the RPU `ycc_to_rgb` for YUV→RGB, but the fixed cm_offline BT.2020/Dolby RGB→XYZ→LMS matrices; the RPU `rgb_to_lms` matrix is consumed only by DEE. A P3-primaries RPU with the same L1/L2 therefore renders like a BT.2020 one in the default engine.
- **YUV path:** YUV420P12 → RGB16 follows DVTrim's own input convention (1.1.0 integer upsampler, RPU `ycc_to_rgb`, `(R - 0) * f32(1/65535)`, clamp, `trunc(R*65535+0.5)`); RGB16 → YUV420P16 uses `f32(rgb16) * f32(1023/65535)`, the 1.1.0 RGB→YUV matrix and offsets, the 1.1.0 chroma downsampler and `<< 6`.
- **Offline AVX2 row kernels are implemented and are the default:** `src/cm_offline_avx2.{hpp,cpp}` vectorises kernel A, kernel B, the 65³ LUT sampler and the YUV↔RGB16 rows (8 pixels per iteration with a scalar tail; `_mm256_i32gather_ps` LUT lookups). `opts == NULL` / `KernelMode::Default` runs AVX2; `opts->kernel == DVT_KERNEL_SCALAR` keeps the scalar reference kernels. Both paths are bit-exact (0 ULP per stage, 0 LSB RGB16/YUV). The offline scalar translation units compile with `-mfma`, so `std::fma` is the single-rounding hardware FMA; `-ffp-contract=off -fno-fast-math` keeps every other operation separate. The AVX2 translation unit adds `-mf16c -mno-avx512f`. L5 row segmentation and the 1.1.0 integer chroma up/downsample stages remain scalar. `opts` semantics and validation are unchanged.
- **Bundled offline data** under `cm29_data/`: `lut_a.u16` (1,647,750 B), `pq_a.bin` (11,604 B), `mat_a.bin` (108 B). `scripts/gen_cm_offline_data.py` validates length/SHA-256 and generates `cm_offline_data.cpp` into the build tree. Distribution is covered by `NOTICE.md`; the MIT License does not apply to this data.
- **Tests:** the full CTest suite is 12 tests and `DVTRIM_CORE_TESTS_ONLY` is 9 (the offline tests are built in both modes; `test_avx2`, `test_frame` and `test_offline_api` are full-only). `tests/native/test_api.py` and `tests/test_vs.py` were updated to 1.2.0: default cm_offline, `dvt_create_ex` engines and warning modes, the DEE official color-patches MD5 through `engine="dee"`, and offline determinism plus a DVTrim-only offline MD5 regression (`7b1d3e2b4b708c70c562c3716d582313`, not an official reference). `tests/native/test_fixed.py`, `tests/native/test_color.py` and `tests/reference/*` remain DEE/1.1.0 reference tests. New native tests `test_offline_params`, `test_offline_core`, `test_offline_meta`, `test_offline_rpu`, `test_offline_frame`, `test_offline_avx2` (scalar vs AVX2: per-stage 0 ULP, 1,048,576 random RGB16 pixels and LUT coordinates, golden vectors, boundary branches, YUV rows, random L5 frames) and (full builds) `test_offline_api`; the 1.1.0 `test_tables`/`test_cache`/`test_rpu`/`test_avx2`/`test_frame` remain unchanged and passing. `DVTRIM_CORE_TESTS_ONLY` still builds the DEE core tests and now also builds the offline object library and offline tests from the bundled data.
- **Packaging and CI:** `scripts/package.py` is 1.2.0; the source whitelist includes the offline sources, `scripts/gen_cm_offline_data.py`, the bundled offline data, the offline tests and the small golden files under `tests/native/data/` (including the four RPUs and `SHA256SUMS`), plus `docs/V1_2_ISSUES.md`, `docs/V1_2_PLAN.md` and `docs/v1_2/*.md` (no experiments). The archive validator allows exactly those data files and rejects other binaries. `.github/workflows/ci.yml` checks the offline production TUs, the generated `cm_offline_data.cpp` digests, 12 full tests, a Linux 9-test core-only build, the updated source-package contents and the new Python scripts in `py_compile`. `scripts/build-linux.sh`, `build-msvc.bat`, `build-mingw.bat` and the `Makefile` carry 1.2.0 comments; behaviour is unchanged.
- **Docs:** `docs/ALGORITHM.md` and `docs/BUILD.md` now describe 1.2.0 (offline pipeline, metadata selection, warning ABI, L5, AVX2 parity, DEE legacy, build modes, packaging and local integration tests); `docs/V1_2_ISSUES.md` lists known limitations and non-claims; `README.md`/`README.zh-CN.md` were checked against the final decisions.
- **Behavior change vs 1.1.0:** the default `dvt_create` / `DVTrim` output uses cm_offline and may differ from the 1.1.0 DEE output. Use `engine="dee"` (or `DVT_ENGINE_DEE`) to reproduce the 1.1.0 math and metadata policy.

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
