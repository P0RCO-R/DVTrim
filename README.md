# DVTrim 1.1.0

[简体中文](README.zh-CN.md) · [Build](docs/BUILD.md) · [Algorithm](docs/ALGORITHM.md) · [Validation](docs/V1_1_VALIDATION.md)

DVTrim is a VapourSynth display mapper for reconstructed PQ video. It uses an external Dolby Vision RPU, CM 2.9 L1 and the 100-nit L2 trims to produce BT.709 SDR. **The 1.0 JSON interface is not compatible with 1.1.0.**

Independent, AI-assisted project; not an official or certified Dolby product. Check a short sequence before encoding a title, including cuts, changing aspect ratios and saturated highlights.

## Use

On x86-64 with AVX2, put `DVTrim.py` beside the matching `libdvtrim.so` (Linux) or `dvtrim.dll` (Windows). Add that directory to the Python search path used by VapourSynth. Do not mix a new wrapper with an old library. NumPy, Rust and `dovi_tool` are not needed at runtime.

```python
from pathlib import Path
import DVTrim

# clip is an existing YUV420P12 HDR node
sdr = DVTrim.DVTrim(clip, rpu=Path(__file__).with_name("RPU.bin"))
sdr.set_output()
```

The only public call is `DVTrim.DVTrim(clip, rpu="RPU.bin")`. Relative paths resolve against the process working directory. The module does not set an output itself. Check `DVTrim.__file__` if you suspect an older module shadows the new one.

### Input and alignment

- Supply a fixed-size YUV420P12 clip with even dimensions and a known frame count. Expect PQ video with left-sited chroma and a signal matching the RPU matrices and offsets. Frame properties do not trigger implicit colour or depth conversions.
- Complete FEL reconstruction and reshaping upstream. HDR material without embedded DV can use an external RPU if grading, signal representation, edit and crop match. Equal titles or dimensions alone are insufficient.
- Video frame zero maps to RPU frame zero. Trim the clip **after** DVTrim or align the metadata yourself. Surplus records are ignored. A short stream emits one warning and extends the last resolved metadata, including L5, not the picture. Empty or corrupt records in the used interval are errors.
- L5 is taken as supplied per frame. If cropping upstream, correct the RPU coordinates first. Explicit zero margins are not always equivalent to removing L5: the latter can change positive Offset behaviour.

### Output

- The target is fixed at 0.005–100 nits, BT.1886. Only `target_max_pq=2081` is selected. Other targets and L8 are ignored. After resolving inheritance, a frame missing that target uses neutral trims with its L1. No matching block anywhere in the used interval, duplicate 2081 blocks in one frame, or missing required L1 cause errors.
- All 12 input bits participate. The renderer quantizes and subsamples at 10 bits, then shifts each plane left by six into YUV420P16. Low bits are zero. There is no range expansion or dithering, and the container does not imply 16 bits of precision.
- Output properties are BT.709, limited range and left chroma siting. Stale HDR, HDR10+ and Dolby Vision metadata are removed; timing and SAR are retained. VapourSynth schedules concurrent frames.

## Building and limitations

The source archive includes the four fixed CM 2.9 tables under `cm29_data/`, so a production build works without an extra data file. A local kernel-object dump can still override them with `DVTRIM_KOBJ`. These tables are **not** the per-title `RPU.bin`. See the [build guide](docs/BUILD.md) and [data notice](NOTICE.md).

Locally tested on Linux x86-64 with VapourSynth R82. Windows builds are configured but not verified locally. The comparison renderer only accepts 10-bit input; native 12-bit processing is an extension. A few deliberately near-degenerate extreme-offset probes still differ by 1–2 10-bit codes; all 1,074 independent parameter combinations found in the tested title match. No blanket bit-exactness claim is made. See [known issues](docs/V1_1_ISSUES.md) and [decisions](docs/V1_1_DECISIONS.md).
