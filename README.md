# DVTrim 1.2.1

[简体中文](README.zh-CN.md) · [Changelog](CHANGELOG.md) · [Build](docs/BUILD.md) · [Algorithm](docs/ALGORITHM.md) · [Known limitations (Chinese)](docs/V1_2_ISSUES.md)

DVTrim is a VapourSynth filter that maps reconstructed PQ video to BT.709 SDR using Dolby Vision metadata from an external RPU file. The target display range is 0.005–100 nits.

## Basic usage

This example assumes that `clip` is a `YUV420P12` video node and `RPU.bin` is in the current working directory:

```python
import DVTrim
sdr = DVTrim.DVTrim(clip, "./RPU.bin")
```

The returned `sdr` node can be passed to other filters. To use it as the script output, call `sdr.set_output()`.

## Install

DVTrim requires Windows or Linux, an x86-64 CPU with AVX2 and FMA, Python 3.10 or later, and VapourSynth.

Copy both files from the same release to a directory on the Python search path used by VapourSynth, such as that environment's `site-packages` directory. Replace both files when upgrading.

| System | Python module | Native library |
| --- | --- | --- |
| Windows | `DVTrim.py` | `dvtrim.dll` |
| Linux | `DVTrim.py` | `libdvtrim.so` |

The module loads the library from its own directory. Prebuilt packages do not require NumPy, Rust or `dovi_tool`. For source builds, see the [build guide](docs/BUILD.md).

## Input and frame alignment

The input must be a fixed-size `YUV420P12` clip with even dimensions and a known frame count. DVTrim expects PQ video with left-sited chroma and a signal matching the RPU matrices and offsets. Perform any required bit-depth conversion, FEL composition, reshaping and residual reconstruction upstream.

**Video frame zero uses RPU record zero.** DVTrim does not detect time offsets or black bars. The RPU must match the edit, grade and crop of the video.

- **Trimming:** When using the full RPU, apply DVTrim before trimming. For example, `sdr[1000:1100]` uses the metadata for frames 1000 through 1099 of the original clip.
- **Cropping:** Crop after conversion, or adjust the L5 active-area coordinates to match the cropped input.
- **Length mismatch:** Extra records are ignored. A short RPU triggers one warning. Remaining frames reuse the last valid metadata, including L5, without repeating the picture. An empty file or a corrupt record in the required range is an error.

## Parameters

```python
DVTrim.DVTrim(clip, rpu="RPU.bin", engine="cm_offline")
```

`rpu` accepts a string, `bytes` or a `PathLike` object. Relative paths resolve against the **process working directory**, which may differ from the script directory. For an RPU stored beside a `.vpy` script in a host that defines `__file__`, use:

```python
from pathlib import Path
import DVTrim

sdr = DVTrim.DVTrim(clip, Path(__file__).resolve().with_name("RPU.bin"))
```

`engine` selects the display mapping method:

| Value | Behaviour |
| --- | --- |
| `"cm_offline"` (default) | Uses the CM 2.9 100-nit target. Selects L2 trims first and considers L8 only if no L2 block is present. |
| `"dee"` | Reproduces the 1.1.0 processing path and uses the RPU `rgb_to_lms` matrix. Ignores L8 and has stricter L2 requirements. |

The two engines can produce different results. See [metadata selection](docs/ALGORITHM.md#how-cm_offline-selects-a-trim) for details. The 1.0 JSON interface is no longer supported.

## Output format

The output is `YUV420P16`, tagged as BT.709 with limited range and left-sited chroma. Each 10-bit sample is shifted left by six bits, leaving the low six bits zero. DVTrim applies no dithering or range expansion. It preserves timing and sample aspect ratio and removes stale HDR, HDR10+ and Dolby Vision properties.

## Errors and warnings

| Message or symptom | Explanation |
| --- | --- |
| Import failure or version mismatch | Check the Python environment used by VapourSynth. After a successful import, `DVTrim.__file__` identifies the module and the directory containing its library. |
| `cannot open RPU file` | Check the filename and read permissions. Use `os.getcwd()` to verify the working directory or specify an absolute path. |
| `RPU frame 0` | The first record could not be parsed. If the message reports non-zero data before the first start code, check the file header or extract the RPU again. |
| `RPU shorter than video` | The file contains fewer records than video frames. Verify the edit and starting frame. |
| L2, L8 or `neutral trim` warnings | The default engine reports which trims it selected. Base mapping still applies when no suitable trim is available. |

DVTrim is an independent, AI-assisted project and is not certified by Dolby. Local testing used Linux x86-64 and VapourSynth R82. See the [data notice](NOTICE.md) for terms governing the bundled tables.
