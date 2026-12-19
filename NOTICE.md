# DVTrim notices and LUT data authorization

## Project code

The DVTrim source code, scripts, and documentation are licensed under the MIT
License (Copyright (c) 2026 P0RCO-R); see `LICENSE`. That license does not
apply to the LUT data described below, including the copies embedded in the
native library.

Third-party runtime dependencies (Python, NumPy, VapourSynth, the C++ runtime
of the platform toolchain) are not included in the packages and remain under
their respective licenses. VapourSynth is LGPL-2.1-or-later; NumPy uses the
BSD-3-Clause license.

## Project status

DVTrim is an unofficial, independent project. It has not been validated for
consistency against official reference output and makes no certification
claim.

## LUT data: two fixed files

DVTrim needs two fixed binary LUT files:

```text
dv_cm29_data/
├── builtin_lut_65.bin   # 3 x 65 x 65 x 65 little-endian float32 cube (3,295,500 bytes)
└── lutobj_0x300.bin     # header with 9 little-endian float32 range values at offset 0x80
```

These two files are the **only binary files tracked by git**, and they are the
only `.bin` files allowed by `.gitignore`. Every other file under
`dv_cm29_data/` and every other `.bin` file stays local.

Where the bytes appear:

- **Source package**: contains the original `dv_cm29_data/builtin_lut_65.bin`
  and `dv_cm29_data/lutobj_0x300.bin` byte-for-byte, together with
  `scripts/gen_embedded_data.py` and the build files needed to regenerate the
  embedded C++ arrays. The source package is the complete source tree and can
  be built without any additional LUT input.
- **Platform packages** (`linux-x86_64`, `windows-x64`): contain exactly three
  runtime files (`DVTrim.py`, `dv_cm29.py`, and `libdvtrim.so` or
  `dvtrim.dll`)
  plus the necessary documentation and licence notices. They contain no
  external `.bin` file and no `dv_cm29_data/` directory; the two LUT images are
  embedded inside the native library as copies of the LUT data and are
  verified by size and SHA-256 when the library is built, packaged, and
  loaded.

The tone LUT is not a file: it is a 4096-entry table generated at runtime
from L1/L2 metadata.

## Authorization

The two fixed LUT files, and the copies embedded in the native library, are
distributed with the project on the basis of the project owner's own
distribution rights for that LUT data. Nothing in this repository, the
`LICENSE` file (including its MIT License), the packages, or the build scripts
grants any additional right, license, or permission to the LUT data or to any
other LUT data. The LUT files and their embedded copies are not licensed under
the MIT License. Whether you may use, copy, forward, or redistribute a LUT
file depends on its own source and on the authorization of its rights holder;
confirm that authorization yourself before doing so.

## Media and metadata

No film, video, or per-title L1/L2 metadata is bundled. Users supply their
own L1/L2 metadata JSON files.
