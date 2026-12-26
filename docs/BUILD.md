# Building DVTrim 1.2.2

This guide covers source builds, testing and packaging. For prebuilt libraries, see [installation](../README.md#install).

Run all commands from the source root. The build scripts place both runtime files in `build/runtime/`. Direct CMake builds use `<build-directory>/runtime/` by default.

## Prerequisites

- An x86-64 CPU with AVX2 and FMA. The scalar test kernel is not a fallback for older CPUs.
- CMake 3.20 or later, a C++20 compiler, Python 3.10 or later, and a current stable Rust toolchain with Cargo.
- Internet access on the first build unless Cargo already has the dependencies pinned in `rpu_bridge/Cargo.lock`. With a populated cache you can set `CARGO_NET_OFFLINE=true`.

Compilation does not require VapourSynth, NumPy or an RPU file. The native filter is compiled against the VapourSynth 4 plugin headers vendored in `third_party/vapoursynth/`; a VapourSynth installation is only needed to run `tests/test_vs.py` and the plugin. Cargo builds the Rust bridge as a static library. The build embeds all required tables from `cm29_data/`.

## Build the filter

### Linux

```sh
bash scripts/build-linux.sh --build-dir build/linux --output-dir build/runtime
```

The result is `build/runtime/DVTrim.py` alongside `build/runtime/libdvtrim.so`. The shared library also contains the native VapourSynth 4 filter (`src/dvtrim_vs.cpp`), which exports `VapourSynthPluginInit2`; it uses the vendored headers and adds no VapourSynth link dependency. Local testing used GCC 16.2.1 and VapourSynth R82.

### Windows

Open an x64 MSVC developer prompt. With the `x86_64-pc-windows-msvc` Rust host installed, run:

```bat
scripts\build-msvc.bat
```

For MinGW-w64, use `scripts\build-mingw.bat` and the `x86_64-pc-windows-gnu` Rust host instead. Both scripts put `DVTrim.py` and `dvtrim.dll` in `build\runtime`. Keep separate build directories for different compilers. Windows builds are configured but haven't been verified locally.

## Build and run the tests

The following Linux commands build the library and the native tests together. All commands in this section use the same build tree, `build/full`.

```sh
cmake -S . -B build/full -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build build/full --parallel 4
ctest --test-dir build/full --output-on-failure
```

For multi-configuration generators, add `--config Release` to the build command and `-C Release` to CTest. On Windows, CMake copies the DLL next to the C API test executable.

The full build runs 12 CTest targets. They exercise the RPU readers, metadata selection, tables, cache, colour mapping, frame processing, scalar and AVX2 kernels, and the public C API. The small reference files live in `tests/native/data/`. Some DEE cases inside `test_rpu` print `SKIP` unless you provide `DVTRIM_RPU_ASSETS_DIR`, `DVTRIM_R04_RPU_DIR` and `DVTRIM_R05_RPU_DIR`. A passing CTest target doesn't mean those optional cases ran.

### Python integration tests

Run the first command with NumPy installed and the second in a Python environment with VapourSynth. If you used the Linux build script above, substitute `build/runtime/libdvtrim.so` for the path shown here.

```sh
python3 -B tests/native/test_api.py --lib build/full/runtime/libdvtrim.so
python3 -B tests/test_vs.py --lib build/full/runtime/libdvtrim.so
```

The first script calls the C API through ctypes. The second imports the wrapper and requests real frames from VapourSynth. It covers both the default native-plugin path and the forced ctypes/`ModifyFrame` fallback, including pixel equivalence, warnings, error paths and concurrent rendering. Both use the tiny RPUs shipped in `tests/native/data/rpu/` and synthetic inputs, so no film is needed.

For the full integration suite, add `--assets "$ASSETS"` to each command. The directory must contain `rpu_l2_neutral.bin`, `rpu_l2.bin`, `rpu_p3.bin`, `rpu_extra_l1.bin` and `colorpatches.yuv`. The scripts report passes, skips and failures separately. If every selected case is skipped, the exit status is 77.

### Plugin throughput benchmark

`tests/bench_plugin.py` is a manual benchmark, not a pass/fail test and not part of CTest. It copies `DVTrim.py` and the selected library to a temporary directory, builds a synthetic YUV420P12 clip and reports frames per second for 1, 2, 4 and 8 Python caller threads. It measures the fallback first and then the plugin, because a VapourSynth core cannot unregister a plugin. Use `--fallback` to measure only the legacy path.

```sh
python3 -B tests/bench_plugin.py --lib build/full/runtime/libdvtrim.so \
    --rpu tests/native/data/rpu/rec_01.rpu \
    --width 1920 --height 1080 --frames 16 --threads 1,2,4,8
```

The script only needs the standard library and VapourSynth and never asserts a speedup. One local measurement is recorded in `docs/v1_2/V1_2_2_PLUGIN.md`.

### Smaller builds and DEE reference tests

For just the shared library, omit `-DDVTRIM_BUILD_TESTS=ON` in a fresh build tree. For the nine core tests **without** the shared library or the four generated DEE tables, use:

```sh
cmake -S . -B build/core -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON
cmake --build build/core --parallel 4
ctest --test-dir build/core --output-on-failure
```

Core-only mode takes precedence over `DVTRIM_BUILD_TESTS`. It still builds the Rust bridge and the offline data, but omits `test_avx2`, `test_frame` and `test_offline_api`.

The older `test_fixed.py`, `test_color.py` and `tests/reference/` scripts check DEE, not the default engine. Some require external reference material. For tests that take the generated DEE object, a typical Linux Ninja build uses:

```sh
obj=build/full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o
python3 -B tests/native/test_color.py "$obj"
python3 -B tests/reference/test_l5.py "$obj"
```

## Build paths and data

| Setting | Default | When to change it |
| --- | --- | --- |
| `DVTRIM_OUTPUT_DIR` | `<build>/runtime` | Put the library and wrapper in a different directory. |
| `DVTRIM_DATA_DIR` | `<source>/cm29_data` | Read the bundled tables from another location. |
| `DVTRIM_KOBJ` | Unset | Override only the four DEE tables with a local kernel-object dump. This is not a movie RPU. |

The generators check the input sizes and SHA-256 digests, then write C++ sources into the build tree. `gen_cm29_fixed.py` reads the four DEE tables (`tab_a.bin`, `tab_b.bin`, `tab_c.bin`, `tab_d.bin`). `gen_cm_offline_data.py` reads the 65³ LUT (`lut_a.u16`), PQ tables (`pq_a.bin`) and matrices (`mat_a.bin`). A `DVTRIM_KOBJ` override never supplies the offline data.

## Package a build

To create and inspect a source archive:

```sh
python3 scripts/package.py --platform source --out dist/source
python3 scripts/package.py --out dist/source --checksums
python3 scripts/package.py --inspect dist/source/DVTrim-1.2.2-source.zip
```

The source archive includes both engines, the native VapourSynth filter, the vendored plugin headers and their licences, the bundled tables, test data (including `tests/bench_plugin.py`) and documentation. The packager uses an explicit file list and also picks up Markdown reports directly under `docs/v1_2/`. It excludes experiment directories, media and local build output.

A platform archive contains just `DVTrim.py`, the matching native library and `docs/` at the top level. The documentation directory holds the READMEs, build and algorithm guides, known limitations, changelog, licence, data notice and `THIRD_PARTY_LICENSES/`.

Before distributing a platform archive, read the [data notice](../NOTICE.md). The packager requires `--ack-data-rights` and at least one `--third-party-license` file. These flags do not grant distribution rights. Run `python3 scripts/package.py --help` for the platform and library options.

## Continuous integration

CI builds on Linux with GCC and Windows with MSVC, checks compiler flags, generated data digests and the exported `VapourSynthPluginInit2` entry point (Linux), and runs CTest. The Windows jobs use the active MSVC toolchain for both C++ and Rust. Git attributes keep the reference headers in LF format on both platforms so that CI can verify the original bytes against `tests/native/data/SHA256SUMS`.

Linux also runs the core-only build and built-in Python tests (VapourSynth only when available). A separate job checks Python syntax, runs `test_fixed.py` and validates the source ZIP. CI does not supply external reference media or publish a release.
