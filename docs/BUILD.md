# Building DVTrim 1.2.0

Run commands from the source root. The runtime consists of `DVTrim.py` and the
matching `libdvtrim.so` or `dvtrim.dll`. Keep them together. The old 1.0 Python
renderer and its 65³ data are not used.

## Prerequisites

- x86-64 CPU with AVX2 and FMA. The library is built with AVX2/FMA and has no
  CPUID runtime fallback. The offline AVX2 translation unit is compiled with
  `-mf16c` but emits no F16C instructions; F16C is used only by the DEE AVX2
  translation unit. The 1.1.0 DEE colour row has a CPUID check with a scalar
  fallback, but the cm29 scalar translation units still contain AVX2
  instructions, so the library as a whole is not a non-AVX2 path. CMake 3.20+,
  a C++20 compiler, Python 3.10+ and a current stable Rust/Cargo toolchain for
  the host. Linux GCC 16.2.1 was tested; Windows MSVC and MinGW-w64 are
  configured but not verified locally.
- The four fixed CM 2.9 tables and the offline data are bundled in `cm29_data/`
  and are used by default; a production build needs no extra data file. The
  bundled files are distributed under the project owner's LUT distribution
  rights; see [NOTICE](../NOTICE.md). The generators validate lengths and
  SHA-256 and emit C++ into the build tree.
- `DVTRIM_KOBJ=/absolute/path/to/kobj.bin` (optional) overrides only the four
  DEE fixed tables for the legacy engine. It never supplies the offline 65³
  LUT, PQ tables or matrices; those always come from `cm29_data/`.
- VapourSynth is required to run the filter, not to compile it. NumPy is only
  used by development tests. The Rust bridge statically links the pinned
  `dolby_vision` crate; Cargo may fetch locked dependencies on the first build.
  With a populated cache, set `CARGO_NET_OFFLINE=true`.

## Data bundled in `cm29_data/`

| file | used by | notes |
|---|---|---|
| `t_pq_in.bin`, `t_oetf.bin`, `t_pq_out.bin`, `t_bt1886.bin` | DEE (legacy) | four fixed CM 2.9 tables; optional `DVTRIM_KOBJ` override |
| `offline_lut4.u16` | cm_offline | 65³ LUT, 1,647,750 B, 3×65³ uint16 LE |
| `offline_pq.bin` | cm_offline | LUT0 (932) + LUT1 (944) + LUT2 (1025) float32 LE, 11,604 B |
| `offline_mats.bin` | cm_offline | rgb2xyz, xyz2lms, ipt float32 LE, 108 B |

`scripts/gen_cm29_fixed.py` generates `cm29_fixed_data.cpp` (DEE only);
`scripts/gen_cm_offline_data.py` generates `cm_offline_data.cpp` (offline data
plus the fixed output-stage constants). Both are generated into the build tree.

## CMake modes

```sh
# Default: production shared library with bundled data.
cmake -S . -B build/full -DCMAKE_BUILD_TYPE=Release
cmake --build build/full --parallel 4

# Full native test suite (12 CTest tests) alongside the production library.
cmake -S . -B build/full -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build build/full --parallel 4
ctest --test-dir build/full --output-on-failure

# Core-only tests (9 CTest tests); no production library, no DEE fixed tables.
cmake -S . -B build/core -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON
cmake --build build/core --parallel 4
ctest --test-dir build/core --output-on-failure
```

`DVTRIM_DATA_DIR` defaults to `<source>/cm29_data`. `DVTRIM_OUTPUT_DIR` defaults
to `<build>/runtime`; do not reuse a CMake tree belonging to a different
checkout, generator or Rust target. If temporary storage is limited, set
`TMPDIR` to an existing writable directory with free space before compiling.

`DVTRIM_CORE_TESTS_ONLY=ON` takes precedence over `DVTRIM_BUILD_TESTS`. It
compiles the cm29 and offline object libraries and the Rust bridge, but does
**not** build the shared library and does **not** generate the four DEE fixed
tables (`DVTRIM_KOBJ` is not needed). Because the offline data comes from the
repository, the offline object library and offline tests are still built and
run. Optional DEE RPU fixtures require `DVTRIM_RPU_ASSETS_DIR`,
`DVTRIM_R04_RPU_DIR` and `DVTRIM_R05_RPU_DIR`; without them the corresponding
`test_rpu` cases print SKIP and pass.

### CTest contents

Full (`-DDVTRIM_BUILD_TESTS=ON`), 12 tests:

`test_tables`, `test_cache`, `test_rpu`, `test_offline_params`,
`test_offline_core`, `test_offline_meta`, `test_offline_rpu`,
`test_offline_frame`, `test_offline_avx2`, `test_avx2`, `test_frame`,
`test_offline_api`.

Core-only (`-DDVTRIM_CORE_TESTS_ONLY=ON`), 9 tests: the same list without
`test_avx2`, `test_frame` and `test_offline_api`.

The offline tests read the small golden files in `tests/native/data/` (CI checks
them against `SHA256SUMS`); no `/mnt/data/DV/work` path is needed at test time.
`test_offline_avx2` compares the scalar and AVX2 kernels (per-stage 0 ULP,
golden vectors, random and boundary inputs). `test_offline_api` links the
production library and exercises the C ABI.

## Linux

```sh
bash scripts/build-linux.sh --build-dir build/linux --output-dir build/runtime
```

The script configures a Release build, builds the production library and copies
`DVTrim.py` next to `libdvtrim.so`. To override the DEE tables with a local
kernel-object dump, export `DVTRIM_KOBJ` first (offline data is unaffected).

## Windows

Use an x64 MSVC developer prompt with the `x86_64-pc-windows-msvc` Rust host:

```bat
scripts\build-msvc.bat
```

To override the DEE tables, set `DVTRIM_KOBJ` first. Alternatively use
`scripts\build-mingw.bat` with a MinGW-w64 compiler and the
`x86_64-pc-windows-gnu` Rust host. Both scripts place the DLL and wrapper in
`build\runtime`. Use separate build directories per toolchain. With a
multi-config generator pass `--config Release` for builds and `-C Release` for
CTest. In the full test build, `test_offline_api` copies `dvtrim.dll` next to
the test executable (Windows has no build-tree RPATH), so the C ABI test can
load the DLL. Windows builds are configured but have not been verified locally.

## Local integration tests

The Python integration tests run from the repository RPUs in
`tests/native/data/rpu/` and synthetic clips, so the built-in smoke cases need
no external data. `test_api.py` needs NumPy; `test_vs.py` needs VapourSynth.
The full asset acceptance cases additionally need `$ASSETS` with
`rpu_l2_neutral.bin`, `rpu_l2.bin`, `rpu_p3.bin`, `rpu_extra_l1.bin` and
`colorpatches.yuv`. Missing assets skip only the cases that need them, and the
summary reports passed/skipped/failed separately; a run where only skipped
asset cases were selected exits with status 77 instead of reporting a pass.
On Linux:

```sh
# Asset-free built-in cases (the default smoke path).
python3 -B tests/native/test_api.py --lib build/runtime/libdvtrim.so
python3 -B tests/test_vs.py --lib build/runtime/libdvtrim.so

# Full acceptance with the external research assets.
python3 -B tests/native/test_api.py --lib build/runtime/libdvtrim.so --assets "$ASSETS"
python3 -B tests/test_vs.py --lib build/runtime/libdvtrim.so --assets "$ASSETS"
python3 -B tests/native/test_fixed.py
python3 -B tests/reference/test_offset.py
python3 -B tests/reference/test_native12.py
python3 -B tests/reference/test_reference_cm29.py
```

- `test_api.py` is the ctypes C ABI acceptance test (version 1.2.0, `dvt_create`
  default offline, `dvt_create_ex` engines/warning modes, DEE official MD5,
  offline determinism/regression, concurrency, padding, low-6-bit zero, and
  built-in repository-RPU smoke cases for the two-line setup, frame-0 leading
  data and warning paths).
- `test_vs.py` is the real VapourSynth wrapper test (R82 verified): default
  offline, `engine="dee"`, warning modes, properties, error paths, DEE official
  MD5 and offline regression MD5, plus built-in two-line/package-directory,
  Chinese-path, concurrent out-of-order and warning-as-error release cases.
- `test_fixed.py`, `test_color.py` and `tests/reference/*` are DEE/1.1.0
  reference tests kept as legacy; they do not use the default engine.
- `test_color.py` and `test_l5.py` need the generated fixed-data object. With
  Ninja on Linux, for example:

```sh
obj=build/full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o
python3 -B tests/native/test_color.py "$obj"
python3 -B tests/reference/test_l5.py "$obj"
```

`dovi_tool` is optional for generating extra L5 test metadata. A skipped fixture
is not an accuracy pass. See [known issues](V1_2_ISSUES.md) and
[1.1.0 validation](V1_1_VALIDATION.md) for scope and limitations.

## Packaging

```sh
python3 scripts/package.py --platform source --out dist/source
python3 scripts/package.py --out dist/source --checksums
python3 scripts/package.py --inspect dist/source/DVTrim-1.2.0-source.zip
```

The source ZIP uses an explicit file list. It includes the four DEE tables, the
offline data (`cm29_data/offline_*`), the source whitelist for both engines,
the documentation set (`README*`, `NOTICE`, `LICENSE`, `CHANGELOG`,
`docs/ALGORITHM.md`, `docs/BUILD.md`, `docs/V1_1_*`, `docs/V1_2_*`,
`docs/v1_2/*.md` excluding `docs/v1_2/experiments`), the offline tests and the
small golden files under `tests/native/data/` (including the four RPU files and
`SHA256SUMS`). `docs/v1_2/*.md` is picked up from the tree, so a new report in
that directory does not require editing `package.py`. No other binary, media or
build output is accepted.

CI only builds and validates the source archive in the runner; it does not publish
a release. Platform packaging is a separate local action requiring
`--ack-data-rights` and one or more `--third-party-license` files. These flags
do not grant rights. Review [NOTICE](../NOTICE.md) before distribution.

Platform archives keep only the two runtime files and a `docs/` directory at
their root:

```text
DVTrim-<version>-linux-x86_64/
├── DVTrim.py
├── libdvtrim.so
└── docs/
    ├── README.md, README.zh-CN.md, LICENSE, NOTICE.md, CHANGELOG.md
    ├── ALGORITHM.md, BUILD.md, V1_2_ISSUES.md
    └── THIRD_PARTY_LICENSES/<supplied licence files>
```

Tests, experiments, historical reports, build caches and media data are not
included. The packaged README links are rewritten for the `docs/` layout.

## CI

`.github/workflows/ci.yml` (DVTrim v1.2.0) runs:

1. **native-tests** on Linux GCC and Windows MSVC: configure with
   `-DDVTRIM_BUILD_TESTS=ON`, build all `cm29_*` and `cm_offline_*` production
   translation units, verify compiler identity and strict-FP/AVX2 flags, check
   the generated `cm29_fixed_data.cpp` and `cm_offline_data.cpp` digests, run
   the 12-test CTest suite. On Linux it also configures and runs the 9-test
   `DVTRIM_CORE_TESTS_ONLY` build, and runs the asset-free Python integration
   tests against the production library (ctypes always; VapourSynth when it is
   importable). Missing external assets skip only the dependent cases.
2. **source-package**: `py_compile` the tracked Python sources, run
   `test_fixed.py`, build the source archive with `scripts/package.py`, inspect
   it, and check the allowed/required file lists (including the offline data,
   `tests/native/data/` golden and `docs/V1_2_*`).

CI does **not** run the full external-asset acceptance cases or the DEE
reference scripts that need research media; those assets are not in the
repository, and skipped asset cases are reported separately rather than as
passes. The workflow does not publish anything.
