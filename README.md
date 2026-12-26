# DVTrim 1.2.2

[简体中文](README.zh-CN.md)

DVTrim is a VapourSynth filter that maps reconstructed PQ video to BT.709 SDR using Dolby Vision metadata from an external RPU file. The target display range is 0.005–100 nits.

## Basic usage

This example assumes that `clip` is a `YUV420P12` video node and `RPU.bin` is in the current working directory:

```python
import DVTrim
sdr = DVTrim.DVTrim(clip, "./RPU.bin")
```

The returned `sdr` node can be passed to other filters. To use it as the script output, call `sdr.set_output()`.

The full signature is `DVTrim.DVTrim(clip, rpu="RPU.bin", engine="cm_offline")`. `rpu` accepts a string, `bytes` or a `PathLike` object; relative paths resolve against the **process working directory**, which may differ from the script directory. For an RPU stored beside a `.vpy` script in a host that defines `__file__`, use:

```python
from pathlib import Path
import DVTrim

sdr = DVTrim.DVTrim(clip, Path(__file__).resolve().with_name("RPU.bin"))
```

The 1.0 JSON interface is no longer supported.

## Install

DVTrim requires Windows or Linux, an x86-64 CPU with AVX2 and FMA, Python 3.10 or later, and VapourSynth.

Copy both files from the same release to a directory on the Python search path used by VapourSynth, such as that environment's `site-packages` directory. Replace both files when upgrading.

| System | Python module | Native library |
| --- | --- | --- |
| Windows | `DVTrim.py` | `dvtrim.dll` |
| Linux | `DVTrim.py` | `libdvtrim.so` |

The module loads the library from its own directory. Prebuilt packages do not require NumPy, Rust or `dovi_tool`.

## Output format

The output is `YUV420P16`, tagged as BT.709 with limited range and left-sited chroma. Each 10-bit sample is shifted left by six bits, leaving the low six bits zero. DVTrim applies no dithering or range expansion. It preserves timing and sample aspect ratio and removes stale HDR, HDR10+ and Dolby Vision properties.

## Errors and warnings

| Message or symptom | Explanation |
| --- | --- |
| Import failure or version mismatch | Check the Python environment used by VapourSynth. After a successful import, `DVTrim.__file__` identifies the module and the directory containing its library. |
| `cannot open RPU file` | Check the filename and read permissions. Use `os.getcwd()` to verify the working directory or specify an absolute path. |
| `RPU frame 0` | The first record could not be parsed. If the message reports non-zero data before the first start code, check the file header or extract the RPU again. |
| `RPU shorter than video` | The file contains fewer records than video frames. Verify the edit and starting frame. |
| L2, L8 or `neutral trim` warnings | Reports metadata selection details; base mapping still applies when no suitable trim is available. |
| Incorrect L5 range | Can produce incorrect output or process the wrong area. Make sure the RPU L5 values match the input video's crop and active picture. |

DVTrim is an independent, AI-assisted project and is not certified by Dolby. Tested on Linux + Windows 11 x86-64 with VapourSynth R82.
