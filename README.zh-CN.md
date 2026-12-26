# DVTrim 1.2.2

[English](README.md) · [更新记录](CHANGELOG.md) · [构建说明](docs/BUILD.md) · [算法说明](docs/ALGORITHM.md) · [已知限制](docs/V1_2_ISSUES.md)

DVTrim 是用于 HDR 转 SDR 的 VapourSynth 滤镜。它读取外部 Dolby Vision 动态元数据（RPU），将已完成重建的 PQ 视频映射到 BT.709 SDR。目标显示亮度为 0.005–100 nit。

## 基本用法

以下示例假定 `clip` 是已准备好的 `YUV420P12` 视频节点，`RPU.bin` 位于当前工作目录：

```python
import DVTrim
sdr = DVTrim.DVTrim(clip, "./RPU.bin")
```

返回的 `sdr` 节点可继续用于后续处理。如需将其设为脚本输出，调用 `sdr.set_output()`。

## 执行与线程

默认情况下，`DVTrim()` 会从同一原生库注册 VapourSynth 滤镜 `core.dvtrim.DVTrim`，并返回该滤镜的输出节点。`cm_offline` 和 `dee` 两种引擎都在该滤镜内执行。VapourSynth 可在工作线程上并行调度多帧；每帧独立渲染，滤镜不持有全局锁。RPU 在创建节点时解析一次。插件警告（包括 RPU 过短的警告）先写入 VapourSynth 日志，再由封装在创建节点时转换为 Python warning。

若插件无法加载，或当前 VapourSynth 没有用于捕获插件警告的 `add_log_handler`，封装会回退到旧的 ctypes/`ModifyFrame` 实现。回退路径输出相同的帧和警告，但每帧都会回调一次 Python。插件创建阶段的真实错误（例如无法读取 RPU）会直接报错，不会触发回退。详见[已知限制](docs/V1_2_ISSUES.md)。

## 安装

运行环境为 Windows 或 Linux，要求 x86-64 处理器支持 AVX2 和 FMA，并已安装 Python 3.10 或更高版本及 VapourSynth。

将同一版本的两个文件放在 VapourSynth 所用 Python 的模块搜索路径下，例如该环境的 `site-packages` 目录。升级时同时替换两个文件。

| 系统 | Python 模块 | 原生库 |
| --- | --- | --- |
| Windows | `DVTrim.py` | `dvtrim.dll` |
| Linux | `DVTrim.py` | `libdvtrim.so` |

模块自动加载同目录下的原生库。使用预编译包无需安装 NumPy、Rust 或 `dovi_tool`。从源码编译请参阅[构建说明](docs/BUILD.md)。

## 输入与帧对齐

输入必须为固定分辨率的 `YUV420P12`，宽高均为偶数，帧数已知。滤镜按 PQ、左定位色度处理输入，要求信号与 RPU 的矩阵和偏置匹配。位深转换、FEL 合成、重塑和残差重建均由上游完成。

**视频第 0 帧对应 RPU 第 0 条记录。** DVTrim 不会自动查找时间偏移或检测黑边。RPU 必须与视频的剪辑、调色和裁剪范围一致。

- **截取片段：** 使用完整 RPU 时，先转换再截取。例如 `sdr[1000:1100]` 使用原片第 1000 至 1099 帧对应的元数据。
- **裁剪黑边：** 建议在转换后裁剪。若已裁剪输入视频，需将 RPU 中的 L5 有效画面坐标调整到裁剪后的尺寸。
- **帧数不同：** 超出视频长度的记录会被忽略。RPU 较短时，滤镜发出一次警告，其余帧沿用最后一条有效元数据（包括 L5），不重复画面。空文件或有效范围内的记录损坏会导致解析失败。

## 参数

```python
DVTrim.DVTrim(clip, rpu="RPU.bin", engine="cm_offline")
```

`rpu` 接受字符串、`bytes` 或 `PathLike` 路径。相对路径以**进程工作目录**为基准，不一定与脚本目录相同。若 RPU 与 `.vpy` 脚本位于同一目录，且运行环境提供 `__file__`，可使用：

```python
from pathlib import Path
import DVTrim

sdr = DVTrim.DVTrim(clip, Path(__file__).resolve().with_name("RPU.bin"))
```

`engine` 指定映射引擎：

| 取值 | 适用场景 |
| --- | --- |
| `"cm_offline"`（默认） | 按 CM 2.9 的 100 nit 目标处理，优先使用 L2；没有 L2 时使用 L8。 |
| `"dee"` | 复现 1.1.0 的处理方式，或使用 RPU 提供的 `rgb_to_lms` 矩阵。该引擎忽略 L8，对 L2 的要求更严格。 |

两种引擎的输出可能不同，详见[引擎差异与已知限制](docs/V1_2_ISSUES.md)。1.0 版的 JSON 接口已不再支持。

## 输出格式

输出为 `YUV420P16`，标记为 BT.709、有限范围、色度左定位。每个样本由 10 位结果左移 6 位写入，低 6 位为零，不添加抖动，也不拉伸范围。滤镜保留时序和像素宽高比，移除原有的 HDR、HDR10+ 和 Dolby Vision 属性。

## 常见错误与警告

| 提示 | 说明 |
| --- | --- |
| 模块导入失败或版本不匹配 | 检查 VapourSynth 所用的 Python 环境。导入成功后，可通过 `DVTrim.__file__` 确认模块位置及相邻原生库的版本。 |
| `cannot open RPU file` | 检查文件名和读取权限。可用 `os.getcwd()` 确认工作目录，或改用绝对路径。 |
| `RPU frame 0` | 第一条记录解析失败。若提示首个起始码前存在非零数据，请检查文件开头或重新提取 RPU。 |
| `RPU shorter than video` | RPU 记录数少于视频帧数。请核对剪辑版本和起始帧。 |
| L2、L8 或 `neutral trim` 警告 | 默认引擎会报告调整参数的选择情况。无可用参数时仍执行基础映射。 |

DVTrim 是由 AI 辅助开发的独立项目，未经 Dolby 认证。本地测试环境为 Linux x86-64、VapourSynth R82；Windows 构建配置已提供，但本地尚未验证。随附数据的使用与分发条件见[数据声明](NOTICE.md)。
