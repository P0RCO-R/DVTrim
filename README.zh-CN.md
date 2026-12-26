# DVTrim 1.2.2

[English](README.md)

DVTrim 是用于 HDR 转 SDR 的 VapourSynth 滤镜。它读取外部 Dolby Vision 动态元数据（RPU），将已完成重建的 PQ 视频映射到 BT.709 SDR。目标显示亮度为 0.005–100 nit。

## 基本用法

以下示例假定 `clip` 是已准备好的 `YUV420P12` 视频节点，`RPU.bin` 位于当前工作目录：

```python
import DVTrim
sdr = DVTrim.DVTrim(clip, "./RPU.bin")
```

返回的 `sdr` 节点可继续用于后续处理。如需将其设为脚本输出，调用 `sdr.set_output()`。

完整签名为 `DVTrim.DVTrim(clip, rpu="RPU.bin", engine="cm_offline")`。`rpu` 接受字符串、`bytes` 或 `PathLike` 路径；相对路径以**进程工作目录**为基准，不一定与脚本目录相同。若 RPU 与 `.vpy` 脚本位于同一目录，且运行环境提供 `__file__`，可使用：

```python
from pathlib import Path
import DVTrim

sdr = DVTrim.DVTrim(clip, Path(__file__).resolve().with_name("RPU.bin"))
```

1.0 版的 JSON 接口已不再支持。

## 安装

运行环境为 Windows 或 Linux，要求 x86-64 处理器支持 AVX2 和 FMA，并已安装 Python 3.10 或更高版本及 VapourSynth。

将同一版本的两个文件放在 VapourSynth 所用 Python 的模块搜索路径下，例如该环境的 `site-packages` 目录。升级时同时替换两个文件。

| 系统 | Python 模块 | 原生库 |
| --- | --- | --- |
| Windows | `DVTrim.py` | `dvtrim.dll` |
| Linux | `DVTrim.py` | `libdvtrim.so` |

模块自动加载同目录下的原生库。使用预编译包无需安装 NumPy、Rust 或 `dovi_tool`。

## 输出格式

输出为 `YUV420P16`，标记为 BT.709、有限范围、色度左定位。每个样本由 10 位结果左移 6 位写入，低 6 位为零，不添加抖动，也不拉伸范围。滤镜保留时序和像素宽高比，移除原有的 HDR、HDR10+ 和 Dolby Vision 属性。

## 常见错误与警告

| 提示 | 说明 |
| --- | --- |
| 模块导入失败或版本不匹配 | 检查 VapourSynth 所用的 Python 环境。导入成功后，可通过 `DVTrim.__file__` 确认模块位置及相邻原生库的版本。 |
| `cannot open RPU file` | 检查文件名和读取权限。可用 `os.getcwd()` 确认工作目录，或改用绝对路径。 |
| `RPU frame 0` | 第一条记录解析失败。若提示首个起始码前存在非零数据，请检查文件开头或重新提取 RPU。 |
| `RPU shorter than video` | RPU 记录数少于视频帧数。请核对剪辑版本和起始帧。 |
| L2、L8 或 `neutral trim` 警告 | 提示元数据选择情况；无可用参数时仍执行基础映射。 |
| L5 范围不正确 | 会导致处理区域错误或输出不正确。请确认 RPU 中的 L5 与输入视频的裁剪及有效画面一致。 |

DVTrim 是由 AI 辅助开发的独立项目，未经 Dolby 认证。测试环境为 Linux + Windows 11 x86-64、VapourSynth R82。
