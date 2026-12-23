# Changelog

## 1.2.1 — local build, not published

- **P1-01 damaged first start code:** the offline and DEE readers now share one Annex B splitter and reject any non-zero byte before the first start code as an `RPU frame 0` parse error instead of promoting the next record. Legal zero padding, a single bare NAL, genuine short RPUs and damaged tails outside the active prefix keep their previous behaviour. Regression coverage covers 3/4-byte start codes, leading zeros, bare NALs, damaged first start codes, empty NALs, short RPUs and damaged tails in both engines.
- **P1-02 SDR property cleanup:** `DVTrim` now clears `MasteringDisplay*`, `ContentLightLevel*`, `MaxCLL`, `MaxFALL`, `HDR10*` and `DolbyVision*` in both plain and one-leading-underscore spellings, while keeping the legacy `_ColorRange` rule separate. Unrelated underscore properties and business keys that merely contain `HDR` are preserved. The property test runs both engines with mixed spellings.
- **P2-01 built-in integration tests:** `tests/native/test_api.py` and `tests/test_vs.py` now run built-in smoke cases from repository RPUs and synthetic clips, without external research assets. The built-in cases cover the two-line/package-directory call, default and explicit RPU paths, PathLike and Chinese paths, property cleanup, missing-path and damaged-first-start-code errors, concurrent out-of-order frames, and warning-as-error resource release. Asset-dependent cases are reported as SKIP; the summary reports passed/skipped/failed separately and a run with only skipped cases exits 77. CI runs the asset-free Linux smoke tests.
- **P2-03 RPU reading:** the two engines share the RPU file reader and splitter. NAL payloads are zero-copy views into the file buffer, and only the active prefix `min(nals, video_frames)` is parsed; tail NALs are counted but not parsed. 500-record short-video/full-parse and damaged-tail regressions cover both engines, and the long-RPU short-video render is byte-identical to the single-record render. Recorded 1080p/2160p render throughput is in `docs/v1_2/V1_2_1_P2_03.md`; it is not presented as a per-frame speedup from this change.
- **P2-02 warning aggregation:** NONE mode no longer collects per-frame events, aggregate mode updates groups while walking frames, per-frame mode only counts suppressed events after the cap, and message strings are formatted when delivered. Event order, counts, frame ranges, truncation and short-RPU wording are unchanged (51 before/after cases, 0 mismatches). On 50,000-frame samples the L8 peak RSS dropped from 95,096 KiB to 64,092 KiB and creation time from 0.2085 s to 0.1736 s; the L2 sample changed from 64,180 KiB / 0.1454 s to 63,204 KiB / 0.1361 s. See `docs/v1_2/V1_2_1_P2_02.md`.
- **Packaging and layout:** platform archives now have only `DVTrim.py`, the matching native library and a `docs/` directory at the root; documentation, licence/data notices and supplied third-party licences live under `docs/` (third-party licences under `docs/THIRD_PARTY_LICENSES/`). Packaged relative links are rewritten for that layout. Source archives keep the explicit whitelist and now include `src/cm_annexb.hpp`, `src/cm_rpu_file.hpp` and the 1.2.1 reports.
- **Version:** `dvt_version()`, `DVTrim.__version__`, `DVTrim.EXPECTED_VERSION`, the CMake project version, package names, CI names, build-script comments and test assertions are `1.2.1`. `dvt_create_ex` keeps the 1.2.0 C ABI; this is a patch release with no ABI break.
- **Verification (Linux x86-64, GCC 16.2.1, VapourSynth R82):** full native CTest 12/12; asset-free Python runs 11 passed/3 skipped (ctypes) and 10 passed/4 skipped (VapourSynth); full asset runs 14/14 and 14/14; extracted source archive builds and passes CTest 12/12; the Linux platform archive is built and its two-line example is exercised from the extracted package. Windows builds are configured but not verified locally.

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
- **Bundled offline data** under `cm29_data/`: `offline_lut4.u16` (1,647,750 B), `offline_pq.bin` (11,604 B), `offline_mats.bin` (108 B). `scripts/gen_cm_offline_data.py` validates length/SHA-256 and generates `cm_offline_data.cpp` into the build tree. Distribution is covered by `NOTICE.md`; the MIT License does not apply to this data.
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
