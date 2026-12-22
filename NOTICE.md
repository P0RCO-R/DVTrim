# DVTrim 1.1.0 notices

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

The full kernel-object dump from which the tables were originally extracted is not included. The small fixed matrices and scalar constants needed to regenerate `cm29_fixed_data.cpp` are embedded as constants in `scripts/gen_cm29_fixed.py`; `scripts/gen_cm29_fixed.py` validates all fixed data against the canonical SHA-256 digests. A local kernel-object dump may still be supplied with `DVTRIM_KOBJ` to override the bundled tables; it is never stored in this repository.

## Dependencies

The native library links the Rust `dolby_vision` crate (libdovi, quietvoid, MIT) and its dependencies statically. Versions are pinned by `rpu_bridge/Cargo.lock`. Retain the applicable licence and copyright notices for the exact dependencies and toolchain linked into a binary. The local packaging acknowledgement does not establish licence compliance or automatically obtain notices.

Python, VapourSynth, platform runtime libraries and optional test tools are separate dependencies. NumPy is for development tests only. No Dolby renderer is needed to run the filter.
