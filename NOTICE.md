# DVTrim 1.1.0 notices

DVTrim is an independent, AI-assisted project. It is not a Dolby product and makes no claim of certification, endorsement or universal bit-exactness. Product names identify formats and comparison tools.

## Source and data

The project code and documentation are covered by [LICENSE](LICENSE). That licence does not grant rights to third-party data, software, video or metadata.

The source package contains no kernel-object files, LUT images, generated fixed tables, RPU streams, movie frames or external renderer. Production builds require a separately supplied, authorized local object. The resulting library embeds four float tables and fixed constants. The authorization described for the old 1.0 cube and range header does not establish permission to distribute these new data or a library containing them. A matching digest is an integrity check, not a licence. Confirm the relevant rights before redistributing any binary. No such authorization is asserted here.

## Dependencies

The native library links the Rust `dolby_vision` crate (libdovi, quietvoid, MIT) and its dependencies statically. Versions are pinned by `rpu_bridge/Cargo.lock`. Retain the applicable licence and copyright notices for the exact dependencies and toolchain linked into a binary. The local packaging acknowledgement does not establish licence compliance or automatically obtain notices.

Python, VapourSynth, platform runtime libraries and optional test tools are separate dependencies. NumPy is for development tests only. No Dolby renderer is needed to run the filter.
