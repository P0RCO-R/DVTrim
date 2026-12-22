# Building DVTrim 1.1.0

Run commands from the source root. The runtime consists of `DVTrim.py` and the matching `libdvtrim.so` or `dvtrim.dll`. Keep them together. The old Python renderer and its 65³ data are not used.

## Prerequisites

- x86-64 AVX2 CPU, CMake 3.20+, C++20 compiler, Python 3.10+ and a current stable Rust/Cargo toolchain for the host. Linux GCC was tested. Windows MSVC and MinGW-w64 are configured but not verified locally.
- The four fixed CM 2.9 tables are bundled in `cm29_data/` and are used by default. They are distributed under the project owner's LUT distribution rights; see [NOTICE](../NOTICE.md). A local `sdr_100_10` kernel-object dump can still override them with `DVTRIM_KOBJ=/absolute/path/to/kobj.bin` (optional). The generator checks the [fixed data manifest](V1_1_DECISIONS.md) and emits C++ into the build tree. It ignores per-title parameters.
- VapourSynth is required to run the filter, not to compile it. NumPy is only used by development tests. The Rust bridge statically links the pinned `dolby_vision` crate. Cargo may fetch locked dependencies on the first build. With a populated cache, set `CARGO_NET_OFFLINE=true`.

## Linux

```sh
bash scripts/build-linux.sh --build-dir build/linux --output-dir build/runtime
```

To override the bundled tables with a local kernel-object dump, export `DVTRIM_KOBJ` first.

For CMake directly, including the full native tests:

```sh
cmake -S . -B build/full -DCMAKE_BUILD_TYPE=Release \
  -DDVTRIM_BUILD_TESTS=ON -DDVTRIM_OUTPUT_DIR="$PWD/build/runtime"
cmake --build build/full --parallel 4
ctest --test-dir build/full --output-on-failure
```

The default CMake output is `<build>/runtime`. Do not reuse a CMake tree belonging to a different checkout, generator or Rust target. If temporary storage is limited, set `TMPDIR` to an existing writable directory with free space before compiling.

## Windows

Use an x64 MSVC developer prompt with the `x86_64-pc-windows-msvc` Rust host:

```bat
scripts\build-msvc.bat
```

To override the bundled tables with a local kernel-object dump, set `DVTRIM_KOBJ` first.

Alternatively, use `scripts\build-mingw.bat` with a MinGW-w64 compiler and the `x86_64-pc-windows-gnu` Rust host. The scripts place the DLL and wrapper in `build\runtime`. Use separate build directories per toolchain. With a multi-config generator pass `--config Release` for builds and `-C Release` for CTest.

## Core tests without external data

```sh
cmake -S . -B build/core -DDVTRIM_CORE_TESTS_ONLY=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build/core --parallel 4
ctest --test-dir build/core --output-on-failure
```

This compiles the production translation units and runs the table, cache and synthetic RPU tests. It does **not** build a filter, invent dummy LUTs or verify rendered frames. Optional RPU fixtures require `DVTRIM_RPU_ASSETS_DIR`, `DVTRIM_R04_RPU_DIR` and `DVTRIM_R05_RPU_DIR` respectively. The CI matrix instead builds the production library with the bundled tables and runs all five native tests.

## Local integration tests

With local research fixtures in `$ASSETS` (not shipped), Linux:

```sh
python3 -B tests/native/test_api.py --lib build/runtime/libdvtrim.so --assets "$ASSETS"
python3 -B tests/test_vs.py --lib build/runtime/libdvtrim.so --assets "$ASSETS"
python3 -B tests/native/test_fixed.py
python3 -B tests/reference/test_offset.py
python3 -B tests/reference/test_native12.py
python3 -B tests/reference/test_reference_cm29.py
```

For the standalone colour and L5 drivers, pass the generated fixed-data object as their first argument. For example, with Ninja on Linux:

```sh
obj=build/full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o
python3 -B tests/native/test_color.py "$obj"
python3 -B tests/reference/test_l5.py "$obj"
```

`dovi_tool` is optional for generating extra L5 test metadata. A skipped fixture is not an accuracy pass. See [validation](V1_1_VALIDATION.md) for scope and limitations.

## Packaging

```sh
python3 scripts/package.py --platform source --out dist/source
python3 scripts/package.py --out dist/source --checksums
python3 scripts/package.py --inspect dist/source/DVTrim-1.1.0-source.zip
```

The source ZIP uses an explicit file list and includes the four fixed tables under `cm29_data/`, so it builds without an extra data file. The manual CI workflow creates only a source artifact; it does not publish a release. Platform packaging is a separate local action requiring `--ack-data-rights` and one or more `--third-party-license` files. These flags do not grant rights. Review [NOTICE](../NOTICE.md) before distribution.
