# DVTrim 1.2.1

[English](README.md) · [构建](docs/BUILD.md) · [算法](docs/ALGORITHM.md) · [1.2.1 已知限制](docs/V1_2_ISSUES.md) · [1.2.1 计划](docs/v1_2/V1_2_1_PLAN.md) · [1.1.0 验证记录](docs/V1_1_VALIDATION.md)

DVTrim 是 VapourSynth 的 SDR 显示映射滤镜。它读取外部 Dolby Vision RPU，将已重建的 PQ 视频映射到 BT.709 SDR。**1.2.1 不兼容 1.0 的 JSON 接口。**

本项目由 AI 辅助开发，非 Dolby 官方产品，未获认证。建议先检查短片，尤其是场景切换、动态画幅和高光颜色。

## 使用

在 x86-64 AVX2 机器上，将同一版本的 `DVTrim.py` 和 `libdvtrim.so`（Linux）或 `dvtrim.dll`（Windows）放在同一目录，确保该目录在 VapourSynth 使用的 Python 搜索路径中。不要把 1.2 的封装配上旧库。运行时不需要 NumPy、Rust 或 `dovi_tool`。

```python
import DVTrim

sdr = DVTrim.DVTrim(clip, "./RPU.bin")
```

`clip` 为已准备好的 YUV420P12 HDR 节点。`./RPU.bin` 相对于启动进程的工作目录，不是模块或脚本目录。只有需要让该节点成为输出时才调用 `sdr.set_output()`；滤镜不会自行输出。同一调用也接受 `rpu=`（str、bytes 或 PathLike）和 `engine="dee"`；完整签名为 `DVTrim.DVTrim(clip, rpu="RPU.bin", engine="cm_offline")`。`engine="cm_offline"`（默认）使用 1.2.1 的 CM 2.9 target 1 路径与 cm_offline 65³ LUT；`engine="dee"` 保留 1.1.0 的 DEE 数学与元数据策略。导入错误时先检查 `DVTrim.__file__`，避免旧文件遮挡新版。

### 输入与对齐

- 仅接受固定分辨率、宽高均为偶数、有帧数的 YUV420P12。预期为与 RPU 矩阵和偏置匹配的 PQ、左定位色度素材。滤镜不会根据帧属性自动转换输入颜色或位深。
- FEL 合成、重塑和残差重建由上游完成。可使用没有内嵌 DV 的 HDR 版本，但外部 RPU 必须匹配调色、颜色表示、剪辑和裁剪。相同片名或分辨率并不能保证匹配。
- 第 0 帧对第 0 条 RPU，不自动寻找偏移。建议先调用 DVTrim 再截取。RPU 较长时忽略尾部；较短时警告一次，缺少的帧复用末帧完整有效元数据，包括 L5，不重复画面。空文件和有效范围内的损坏不按缺帧处理。首个 Annex B 起始码之前出现非零字节时报 `RPU frame 0`；合法前导零与单条裸 NAL 仍可解析。
- 按帧使用 L5，不自动识别黑边。若在滤镜前裁去了黑边，请预先将 L5 调整到裁剪后的坐标。默认 cm_offline 引擎下，L5 几何、空有效区报错与 R07 右缘沿用 1.1.0；无 L5 的帧忽略 L5 字段但仍应用 R07（R = 0），全零 L5 与无 L5 等价（cm_offline 没有 DEE 那种“无 L5 时对正 Offset 夹取”的规则）。DEE legacy 引擎不同：在那里**零边距与删除 L5 并不总是等价**，删除 L5 还可能改变正 Offset 的效果。

### 元数据选择（cm_offline 引擎）

- 一帧中只要有 L2，该帧的 L8 就被禁用。
- L2 只识别 target_max_pq 2081、2851、3079（TID 1 > 28 > 49，同一 TID 取最后一个）；即使已知目标胜出，非白名单 L2 目标仍会发出 warning。
- 没有 L2 块时，按 RPU 顺序第一个 L8 块的 TID 锁定选择：同 TID 取最后一个，其 6 个 trim 字段对任意 TID 都 1:1 使用。无 L2 且无 L8 时使用中性 trim。
- 缺失、重复、回退和未知目标都只是 warning，不会报错；warning 在创建 clip 时（默认聚合模式）发出，不影响渲染。1.1.0 的重复 2081 / 无 2081 报错已取消。
- `DVTrim`（Python，聚合模式，内部调用 `dvt_create_ex`）在创建 clip 后通过 `warnings.warn` 发出元数据 warning；C 的 `dvt_create()` 旧回调只接收短 RPU warning，元数据 warning 只能通过 `dvt_create_ex` 获取。

### 映射与输出

- 固定目标 0.005–100 nit、BT.709/BT.1886。L5 边距只旁路 L2 trim（改用中性 trim），仍执行 base curve 与 LUT；L5 几何、空有效区报错和 R07 右缘沿用 1.1.0。
- cm_offline 引擎内部先算 RGB16：YUV420P12 → RGB16（DVTrim 约定）、kernel A/B 与 65³ LUT，再用 1.1.0 的 RGB→YUV 矩阵/偏置、色度下采样与 `<< 6` 输出 YUV420P16。低 6 位为零，无抖动或范围拉伸。
- cm_offline 引擎的 YUV→RGB 使用 RPU `ycc_to_rgb`，但 RGB→XYZ→Dolby LMS 使用 cm_offline 固定的 BT.2020/Dolby 矩阵；RPU 的 `rgb_to_lms` 只被 DEE 使用。因此仅 primaries 不同（如 P3）而 L1/L2 相同的 RPU，在默认引擎下输出与 BT.2020 相同；需要按 RPU LMS 矩阵处理时请用 `engine="dee"`。
- 输出标记为 BT.709、Limited、Chroma Left。清除过时的 HDR、HDR10+ 和 Dolby Vision 属性（带与不带一个前导下划线的两种拼写均处理），保留时序、SAR 等。由 VS 调度帧级并发。
- offline 引擎提供 AVX2 行内核（kernel A/B、65³ LUT 采样、YUV↔RGB16 行；每次 8 像素 + 标量尾部），并作为默认路径（`opts == NULL`）；`opts->kernel == 0`（`DVT_KERNEL_SCALAR`）选择标量参考内核。两条路径逐位一致（RGB16 与 YUV 输出均 0 LSB）。L5 行分段与 1.1.0 整数色度上/下采样仍为标量。

## 构建与限制

源码包已包含 `cm29_data/` 下的四张固定 CM 2.9 表以及 offline 65³ LUT/PQ/矩阵数据，正式构建不需要额外数据文件。仍可用 `DVTRIM_KOBJ` 覆盖四张 DEE 固定表；它与影片的 `RPU.bin` 是两种文件。详见[构建说明](docs/BUILD.md)和[数据声明](NOTICE.md)。

本地验证环境为 Linux x86-64、VapourSynth R82。Windows 配置尚未实机验证。RGB16 验收对比的是 cm_offline 对 RPU 重建参考 XML 的输出（P0-6 验收集 0 LSB）；YUV 路径是 DVTrim 自身约定，不声称与 cm_offline 的 YUV420 输出一致。不声称与外部 cm_offline 输出逐位一致；AVX2 与标量内核之间逐位一致（0 LSB）。1.2.1 的已知限制与非声明见 [docs/V1_2_ISSUES.md](docs/V1_2_ISSUES.md)；1.1.0 DEE 的历史限制见 [docs/V1_1_ISSUES.md](docs/V1_1_ISSUES.md)。1.1.0 的 `test_api.py`/`test_vs.py` 已更新为 1.2.1 用法（默认 cm_offline，DEE legacy 用 `engine="dee"`）；内置用例使用仓库 RPU 与合成素材，外部素材用例可选并单独报告。`test_fixed.py`、`test_color.py` 与 `tests/reference/*` 仍是 DEE 参考脚本。见[1.1.0 决策](docs/V1_1_DECISIONS.md)和 [1.2.1 计划](docs/v1_2/V1_2_1_PLAN.md)。
