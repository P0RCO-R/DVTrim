# DVTrim 1.2.1 notices

DVTrim is an independent, AI-assisted project. It is not a Dolby product and makes no claim of certification, endorsement or universal bit-exactness. Product names identify formats and comparison tools.

## Source and data

The project code and documentation are covered by [LICENSE](LICENSE). That licence does not grant rights to third-party data, software, video or metadata.

The four fixed CM 2.9 table files are bundled in `cm29_data/`:

```text
cm29_data/t_pq_in.bin    65,536 bytes
cm29_data/t_oetf.bin    131,072 bytes
cm29_data/t_pq_out.bin   65,536 bytes
cm29_data/t_bt1886.bin   65,536 bytes
```

They are included in the source package and embedded (with the fixed matrices and scalar constants) in the native library. The project owner confirms that these four tables have the same distribution permission as the two LUT data files in DVTrim 1.0, and they are distributed on that basis. The MIT License does not apply to the four table files or to their copies embedded in the native library. Nothing in this repository, the `LICENSE` file, the packages or the build scripts grants any additional right, licence or permission to the table data or to any other LUT data. Whether you may use, copy, forward or redistribute the table files or a library containing them depends on their own source and on the authorization of the rights holder; confirm that authorization yourself before doing so.

DVTrim 1.2.1 also bundles the offline CM 2.9 (cm_offline) data in `cm29_data/`:

```text
cm29_data/offline_lut4.u16   1,647,750 bytes  65^3 gamut LUT (3 x 65^3 uint16 LE)
cm29_data/offline_pq.bin        11,604 bytes  LUT0 (932) + LUT1 (944) + LUT2 (1025) float32 LE
cm29_data/offline_mats.bin         108 bytes  rgb2xyz[9], xyz2lms[9], ipt[9] float32 LE
```

`offline_lut4.u16` is the 1,647,750-byte payload of the cm_offline 6.0.0-alpha1 built-in target-1 block 4 (31-byte block header at file offset `0x11c44a0`, payload at `0x11c44bf`; SHA-256 `c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3`). `offline_pq.bin` and `offline_mats.bin` are the PQ lookup tables and kernel A matrices recovered for the validated cm_offline CM 2.9 reference. They are included in the source package and embedded in the native library (the LUT as uint16, converted to float32 at first use; the PQ tables and matrices as float32) together with the fixed output-stage constants. The project owner confirms that these files have the same distribution permission as the four fixed CM 2.9 tables above, and they are distributed on that basis. The MIT License does not apply to the offline LUT, PQ tables or matrices, or to their copies embedded in the native library. Nothing in this repository, the `LICENSE` file, the packages or the build scripts grants any additional right, licence or permission to this data. Whether you may use, copy, forward or redistribute it, or a library containing it, depends on its own source and on the authorization of the rights holder; confirm that authorization yourself before doing so. The cm_offline binary itself is not included or required by the build.

The full kernel-object dump from which the tables were originally extracted is not included. The small fixed matrices and scalar constants needed to regenerate `cm29_fixed_data.cpp` are embedded as constants in `scripts/gen_cm29_fixed.py`; `scripts/gen_cm29_fixed.py` validates all fixed data against the canonical SHA-256 digests. A local kernel-object dump may still be supplied with `DVTRIM_KOBJ` to override the bundled tables; it is never stored in this repository.

## Dependencies

The native library links the Rust `dolby_vision` crate (libdovi, quietvoid, MIT) and its dependencies statically. Versions are pinned by `rpu_bridge/Cargo.lock`. Retain the applicable licence and copyright notices for the exact dependencies and toolchain linked into a binary. The local packaging acknowledgement does not establish licence compliance or automatically obtain notices.

Python, VapourSynth, platform runtime libraries and optional test tools are separate dependencies. NumPy is for development tests only. No Dolby renderer is needed to run the filter.

## VapourSynth plugin headers

`third_party/vapoursynth/` contains the unmodified VapourSynth 4 plugin development headers `VapourSynth4.h`, `VSHelper4.h` and `VSConstants4.h`, taken from VapourSynth R82 (commit `e0fadcc1c8977e99b11ce2e478996a867a939874`). They are used only to compile the native filter; VapourSynth itself, including its runtime libraries, is a separate dependency and is not bundled.

Per their own headers, `VapourSynth4.h` (Copyright (c) 2012-2026 Fredrik Mellbin) and `VSConstants4.h` (Copyright (c) 2021 Fredrik Mellbin) are licensed under the GNU Lesser General Public License, version 2.1 or later, and `VSHelper4.h` (Copyright (c) 2012-2020 Fredrik Mellbin) is licensed under the WTFPL, version 2. The full licence texts are in `third_party/vapoursynth/LICENSE.LGPL-2.1` and `third_party/vapoursynth/LICENSE.WTFPL-2.0`; `third_party/vapoursynth/README.md` records the source and file hashes. These headers are not covered by the project's MIT License.
