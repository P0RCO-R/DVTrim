# DVTrim 1.2.1

[简体中文](README.zh-CN.md) · [Build](docs/BUILD.md) · [Algorithm](docs/ALGORITHM.md) · [1.2.1 issues](docs/V1_2_ISSUES.md) · [1.2.1 plan](docs/v1_2/V1_2_1_PLAN.md) · [1.1.0 validation](docs/V1_1_VALIDATION.md)

DVTrim is a VapourSynth display mapper for reconstructed PQ video. It reads an external Dolby Vision RPU and produces BT.709 SDR. **The 1.0 JSON interface is not compatible with 1.2.1.**

Independent, AI-assisted project; not an official or certified Dolby product. Check a short sequence before encoding a title, including cuts, changing aspect ratios and saturated highlights.

## Use

On x86-64 with AVX2, put `DVTrim.py` beside the matching `libdvtrim.so` (Linux) or `dvtrim.dll` (Windows). Add that directory to the Python search path used by VapourSynth. Do not mix a new wrapper with an old library. NumPy, Rust and `dovi_tool` are not needed at runtime.

```python
import DVTrim

sdr = DVTrim.DVTrim(clip, "./RPU.bin")
```

`clip` is an existing YUV420P12 HDR node. `./RPU.bin` is resolved against the process working directory, not the module or script directory. Call `sdr.set_output()` only if this node should be the output; the filter does not set an output itself. The same call accepts `rpu=` (str, bytes or PathLike) and `engine="dee"`; the full signature is `DVTrim.DVTrim(clip, rpu="RPU.bin", engine="cm_offline")`. `engine="cm_offline"` (default) selects the 1.2.1 CM 2.9 target-1 path with the cm_offline 65³ LUT; `engine="dee"` keeps the legacy 1.1.0 DEE math and metadata policy. Check `DVTrim.__file__` if you suspect an older module shadows the new one.

### Input and alignment

- Supply a fixed-size YUV420P12 clip with even dimensions and a known frame count. Expect PQ video with left-sited chroma and a signal matching the RPU matrices and offsets. Frame properties do not trigger implicit colour or depth conversions.
- Complete FEL reconstruction and reshaping upstream. HDR material without embedded DV can use an external RPU if grading, signal representation, edit and crop match. Equal titles or dimensions alone are insufficient.
- Video frame zero maps to RPU frame zero. Trim the clip **after** DVTrim or align the metadata yourself. Surplus records are ignored. A short stream emits one warning and extends the last resolved metadata, including L5, not the picture. Empty or corrupt records in the used interval are errors. Non-zero bytes before the first Annex B start code are reported as `RPU frame 0`; legal zero padding and a single bare NAL keep working.
- L5 is taken as supplied per frame. If cropping upstream, correct the RPU coordinates first. In the default cm_offline engine the L5 geometry, empty-area errors and R07 right-edge tail follow 1.1.0; a frame without L5 ignores the L5 fields but still applies R07 with R = 0, and an all-zero L5 block is equivalent to no L5 (cm_offline has no DEE-style clamp of a positive Offset when L5 is absent). In the DEE legacy engine explicit zero margins are not always equivalent to removing L5: removing it can change positive Offset behaviour.

### Metadata selection (cm_offline engine)

- Any L2 block in a frame disables L8 for that frame.
- L2 recognises target_max_pq 2081, 2851 and 3079 only (TID 1 > 28 > 49; the last block of the selected TID wins). A non-whitelisted L2 target emits a warning even when a known target wins.
- Without any L2 block, the first L8 block in RPU order locks the selection: the last block with that TID wins and its six trim fields are used 1:1 for any TID. Without L2 and L8 the trim is neutral.
- Missing, duplicate, fallback and unknown-target conditions are warnings, never errors. Warnings are delivered during clip creation (aggregate by default) and do not change rendering. Duplicate L2/L8 blocks no longer raise the 1.1.0 errors.
- `DVTrim` (Python, aggregate; it calls `dvt_create_ex` internally) emits metadata warnings through `warnings.warn` after clip creation. The C `dvt_create()` entry point only calls the old `dvt_warning` callback and only for the short-RPU warning; metadata warnings are available only through `dvt_create_ex`.

### Output

- The target is fixed at 0.005–100 nits, BT.709/BT.1886. L5 margin pixels bypass only the L2 trim (neutral trim) while keeping the base curve and the LUT; L5 geometry, empty-area errors and the R07 right-edge tail follow 1.1.0.
- The cm_offline engine computes RGB16 internally: YUV420P12 → RGB16 (DVTrim convention), kernel A/B and the 65³ LUT, then RGB16 → 10-bit YUV 4:4:4 with the 1.1.0 RGB→YUV matrix/offsets, the 1.1.0 chroma downsampler and `<< 6` into YUV420P16. Low six bits are zero; there is no range expansion or dithering.
- The cm_offline engine uses the RPU `ycc_to_rgb` for YUV→RGB, but the fixed cm_offline BT.2020/Dolby RGB→XYZ→LMS matrices. The RPU `rgb_to_lms` matrix is consumed only by DEE, so a P3-primaries RPU with the same L1/L2 renders the same as a BT.2020 one in the default engine; use `engine="dee"` if the RPU LMS matrix must be honoured.
- Output properties are BT.709, limited range and left chroma siting. Stale HDR, HDR10+ and Dolby Vision metadata are removed in both plain and one-leading-underscore spellings; timing and SAR are retained. VapourSynth schedules concurrent frames.
- The offline engine has AVX2 row kernels (kernel A/B, 65³ LUT sampler and YUV↔RGB16 rows; 8 pixels per iteration with a scalar tail) and they are the default (`opts == NULL`). `opts->kernel == 0` (`DVT_KERNEL_SCALAR`) selects the scalar reference kernels. Both paths are bit-exact (0 LSB for RGB16 and YUV output). L5 row segmentation and the 1.1.0 integer chroma up/downsample stages remain scalar.

## Building and limitations

The source archive includes the four fixed CM 2.9 tables and the offline 65³ LUT/PQ/matrix data under `cm29_data/`, so a production build needs no extra data file. A local kernel-object dump can still override the four DEE tables with `DVTRIM_KOBJ`. These tables are **not** the per-title `RPU.bin`. See the [build guide](docs/BUILD.md) and [data notice](NOTICE.md).

Locally tested on Linux x86-64 with VapourSynth R82. Windows builds are configured but not verified locally. RGB16 acceptance is against cm_offline output from RPU-reconstructed reference XML (0 LSB on the P0-6 acceptance set); the YUV path is DVTrim's own convention and is not claimed to match cm_offline's YUV420 output. No blanket bit-exactness claim is made against external cm_offline output; the AVX2 and scalar kernels are bit-exact with each other (0 LSB). Known limitations and non-claims are collected in [docs/V1_2_ISSUES.md](docs/V1_2_ISSUES.md); 1.1.0 DEE limitations remain in [docs/V1_1_ISSUES.md](docs/V1_1_ISSUES.md). The 1.1.0 `test_api.py`/`test_vs.py` scripts were updated to 1.2.1 usage (default cm_offline, DEE legacy via `engine="dee"`); built-in cases now use repository RPUs and synthetic clips, and external asset cases are optional and reported separately. `test_fixed.py`, `test_color.py` and `tests/reference/*` remain DEE reference tests. See [1.1.0 decisions](docs/V1_1_DECISIONS.md) and the [1.2.1 plan](docs/v1_2/V1_2_1_PLAN.md).
