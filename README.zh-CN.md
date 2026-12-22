# DVTrim 1.1.0

[English](README.md) · [构建](docs/BUILD.md) · [算法](docs/ALGORITHM.md) · [验证记录](docs/V1_1_VALIDATION.md)

DVTrim 是 VapourSynth 的 SDR 显示映射滤镜。它读取外部 Dolby Vision RPU，使用 CM 2.9 L1 和 100 nit L2，将已重建的 PQ 视频映射到 BT.709 SDR。**1.1.0 不兼容旧的 JSON 接口。**

本项目由 AI 辅助开发，非 Dolby 官方产品，未获认证。建议先检查短片，尤其是场景切换、动态画幅和高光颜色。

## 使用

在 x86-64 AVX2 机器上，将同一版本的 `DVTrim.py` 和 `libdvtrim.so`（Linux）或 `dvtrim.dll`（Windows）放在同一目录，确保该目录在 VapourSynth 使用的 Python 搜索路径中。不要把 1.1 的封装配上旧库。运行时不需要 NumPy、Rust 或 `dovi_tool`。

```python
from pathlib import Path
import DVTrim

# clip 为已准备好的 YUV420P12 HDR 节点
sdr = DVTrim.DVTrim(clip, rpu=Path(__file__).with_name("RPU.bin"))
sdr.set_output()
```

接口只有 `DVTrim.DVTrim(clip, rpu="RPU.bin")`。相对路径按进程工作目录解析。模块不会自行调用 `set_output()`。导入错误时先检查 `DVTrim.__file__`，避免工作目录里旧文件遮挡新版。

### 输入与对齐

- 仅接受固定分辨率、宽高均为偶数、有帧数的 YUV420P12。预期为与 RPU 矩阵和偏置匹配的 PQ、左定位色度素材。滤镜不会根据帧属性自动转换输入颜色或位深。
- FEL 合成、重塑和残差重建由上游完成。可使用没有内嵌 DV 的 HDR 版本，但外部 RPU 必须匹配调色、颜色表示、剪辑和裁剪。相同片名或分辨率并不能保证匹配。
- 第 0 帧对第 0 条 RPU，不自动寻找偏移。建议先调用 DVTrim 再截取。RPU 较长时忽略尾部；较短时警告一次，缺少的帧复用末帧完整有效元数据，包括 L5，不重复画面。空文件和有效范围内的损坏不按缺帧处理。
- 按帧使用 L5，不自动识别黑边。若在滤镜前裁去了黑边，请预先将 L5 调整到裁剪后的坐标。**零边距与删除 L5 并不总是等价**：删除 L5 还可能改变正 Offset 的效果。

### 映射与输出

- 固定目标 0.005–100 nit、BT.1886，仅取 `target_max_pq=2081`，忽略其他目标与 L8。解析继承关系后，局部没有 2081 时仍按 L1 做基础映射，使用中性 Trim。整段无有效 2081、同帧重复 2081 或必须的 L1 缺失时会报错。
- 全程保留 12 位输入参与运算。输出按 10 位量化、下采样后左移 6 位装入 YUV420P16；低 6 位为零，无抖动或范围拉伸。16 位容器适合后续滤镜，但不代表有 16 位有效输出精度。
- 输出标记为 BT.709、Limited、Chroma Left。清除过时的 HDR、HDR10+ 和 Dolby Vision 属性，保留时序、SAR 等。由 VS 调度帧级并发。

## 构建与限制

源码包已包含 `cm29_data/` 下的四张固定 CM 2.9 表，正式构建不需要额外数据文件。仍可用 `DVTRIM_KOBJ` 指定本地对象覆盖这些表；它与影片的 `RPU.bin` 是两种文件。详见[构建说明](docs/BUILD.md)和[数据声明](NOTICE.md)。

本地验证环境为 Linux x86-64、VapourSynth R82。Windows 配置尚未实机验证。官方工具只接受 10 位输入，原生 12 位是扩展路径。极端、近退化 Offset 仍有少量人工样本差异；当前实际影片参数范围已逐组合对齐，不保证任意素材逐位一致。见[已知问题](docs/V1_1_ISSUES.md)和[决策依据](docs/V1_1_DECISIONS.md)。
