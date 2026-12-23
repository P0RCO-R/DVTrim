# DVTrim 1.2.0 阶段 0：cm_offline CM 2.9 升级的架构影响与决策

> 状态：阶段 0 草稿（2026-12-23）。本文只记录架构影响、映射关系和待确认项，不涉及生产代码实现。
> 目标：在 DVTrim 1.1.0 的独立 DM 处理器架构上，用 `cm_offline` 6.0.0-alpha1 的 CM 2.9 target 1 数学替换原有 DEE 路径。

## 0. 已确认的决策

1. **默认路径切换**：1.2.0 的默认 CM 2.9 路径切换为 cm_offline；原 DEE 代码和四张固定 LUT 保留在分支中（legacy/对照），不删除、不覆盖。
2. **重新引入 65³ LUT**：使用 target 1（100-nit BT.709 BT.1886）的 `lipt2rgb` block 4，精确三线性采样。
3. **元数据规则**：固定 SDR 100 nit；`target_max_pq == 2081` 精确匹配；重复 100-nit L2 报错；局部缺失用中性 Trim；**无 L2 时支持 cm_offline CM2.9 的 L8 fallback**（L8Trim[0:6] → L2 pos3-8；L8 的 mid/clip/vectors 忽略）；有 L2 时 L8 忽略；不实现 CM4.0 的 L8 数学/multiscale。无 L2 且无 L8 时的报错/中性规则待确认。
4. **架构保留**：YUV420P12 + 外部 RPU 输入、YUV420P16 输出、libdovi、L5 逐帧信任、缓存、AVX2、输出 props、错误处理、Python 只做 VS 封装。
5. **验收基准**：内部 RGB 以 cm_offline 的 RGB16 输出为基准；最终 YUV420P16 的 RGB→YUV 转换允许有出入，但保持 DVTrim 的输出约定（BT.709、Limited、Chroma Left、10-bit 量化后左移 6 位）。

### 0.1 已确认的实施规则（2026-12-23）

- **分支**：从 `main` 新建本地分支 `v1.2.0`；不 push。原 DEE 模式保留在 `main`；`v1.2.0` 分支中也保留原 DEE 代码和四张固定 LUT，不删除；1.2.0 的默认运行路径切换为 cm_offline，DEE 路径作为 legacy/对照保留。
- **L2/L8 规则（方案 A）**：
  - 只要整部影片存在任何 L2 block（任何 target），L8 不参与；target 1 使用 `target_max_pq==2081` 的 L2；局部缺失用中性 Trim；整部影片没有任何 100-nit L2 → 报错。
  - 只有整部影片**完全没有 L2** 时，才使用 L8 fallback：`L8[TID1]` 的 `L8Trim[0:6]`（lift/gain/gamma/chroma/sat/ms）1:1 映射到 L2 pos3–8；L8 的 mid/clip/vectors 忽略。
  - 无 L2 且无 L8（或 L8 没有 TID1）→ 报错。
  - 不实现 CM 4.0 的 L8 插值/multiscale；只实现 cm_offline CM2.9 的 L8 fallback。
- **参考 XML**：采用方案 A——由同一 RPU 反推生成 cm_offline 参考 XML（L1 = `code/4095`，L2 由 RPU 码反解，mastering = inverse-PQ(`source_min_pq/source_max_pq`)）。
- **验收**：RGB 目标为 0 LSB；YUV 转换允许偏差。
- **流程**：每个小点使用一个全新 `subagent`（不复用/不 fork），`reasoning_effort=high`，同一时间仅运行一个；根代理只做实验设计、指挥、审查、记录和 commit，不亲自执行实验；实验期间不改 `DVTrim/src`、`DVTrim.py`、构建配置等正式源码；结论必须标注 `[官方实测]`/`[源码推导]`/`[实验假设]`/`[尚未确认]`；证据不足不强行下结论；争议结果交新的独立子智能体复核；每点完成后记录结果和可复现材料，并在 `v1.2.0` 分支本地 commit（不 push）。
- **实验材料**：脚本/小日志/报告提交到仓库的 `docs/v1_2/` 或 `experiments/v1_2/`；大 TIFF、GDB dump、LUT dump 放 `/mnt/data/DV/work/v1_2/`，不提交，仅在报告中记录路径/校验和。

## 1. 待确认的前提

> 以下假设如与您的意图不符，请先纠正；其中第 1、2 条会影响整个 1.2.0 的范围。

1. **“CM4.0 RGB 输出”应理解为“cm_offline 的 RGB 输出”**，不是切换到 Dolby CM 4.0 算法。1.2.0 仍只实现 CM 2.9 target 1 的数学；**支持 cm_offline CM2.9 的 L8 fallback**（仅无 L2 时），但不实现 CM 4.0 的 L8 数学/multiscale。
2. **bit-exact 的参考 XML 定义**：DVTrim 1.2.0 的输入是 RPU，而 cm_offline 的输入是 XML。RPU 无法无损还原原始 XML 的 L1 小数和 mastering nits（例如 neutral RPU 的 `source_min_pq=7`、`source_max_pq=3079` 对应 XML mastering `0.0001/1000 nits` 的 12-bit 量化值）。因此需要明确验收用的 cm_offline 参考 XML 如何从 RPU 生成：
   - 方案 A（建议）：参考 XML 由同一 RPU 反推生成：L1 = `code/4095`（按 XML 约定取 float32/小数位）；L2 的 lift/gain/gamma 由 RPU 的 slope/offset/power 反解；mastering nits = inverse-PQ(`source_min_pq/source_max_pq`)。这样 1.2.0 与 cm_offline 的输入信息一致。
   - 方案 B：参考 XML 使用原始调色工程中的 L1/mastering nits。该信息不在 RPU 中；1.2.0 只能从 RPU 量化值出发，无法保证与原始 XML 逐样本 0 LSB。
3. **RGB bit-exact 的验收口径**：目标为内部 RGB 与 cm_offline RGB16 逐样本 0 LSB。当前 Python 参考实现使用精确 ST.2084 输入，常规 ≤1 LSB、极端高饱和 ≤3 LSB；要做到 0 LSB，需要补完 cm_offline 输入 stage 的 PQ 查表/LUT2 辅助路径（见 §3）。如果“允许有一些出入”也覆盖 RGB 阶段，请明确容差。
4. **1.1.0 的四张固定 LUT**：因原 DEE 代码保留为 legacy，四张固定 LUT 也保留；cm_offline 路径新增自己的 PQ 表（932/943 项）+ 65³ LUT。1.2.0 默认路径不使用旧四表，但代码/数据不删除。
5. **L5 语义**：保留 1.1.0 的“信任 RPU、严格逐帧、动态 IMAX、不自动检测黑边”；cm_offline 的 L5 行为尚未完整逆向，1.2.0 默认不改变 1.1.0 的 L5 规则。
6. **L2/L8 fallback 的精确边界**（待确认）：cm_offline 的 CM2.9 规则是“只要存在任何 L2（全局），L8 完全忽略；只有完全没有 L2 时才用 L8 fallback；L8 fallback 是 per-target 的；无 L2 且无 L8 时用中性”。1.1.0 的严格规则是“整部影片无有效 100-nit L2 则报错”。1.2.0 需要确认：
   - 是采用 cm_offline 的“全局 L2 判断”，还是“只要目标帧没有 100-nit L2 就允许 L8 fallback”；
   - 无 L2 且无 L8（或 L8 没有 TID1）时，是报错还是使用中性 trim。

## 2. 1.1.0 → 1.2.0 模块映射

| 模块 | 1.1.0 | 1.2.0 计划 |
|---|---|---|
| API / Python 封装 | `dvt_create`/`dvt_render`；Python 只做 VS 封装 | 保留接口形态与线程/生命周期管理；内部引擎替换 |
| RPU 解析 | libdovi/Rust bridge，逐帧解析 L1/L2/L5/矩阵 | 保留；增加 cm_offline CM29Params 所需字段的映射 |
| 帧对齐/RPU 帧数规则 | 相等/多/少、CRC、短 RPU 补齐 | 保留 1.1.0 规则 |
| L5 | 逐帧 L5 有效区域；活动区外只 bypass 强度/径向步骤 | 保留 1.1.0 规则；阶段 0 核实与 cm_offline LUT 路径的交互 |
| 输入色彩 | RPU YCC→RGB、RPU `rgb_to_lms`、DEE IPT | 保留 YUV→RGB 输入路径；改用 cm_offline 固定 BT.2020 RGB→XYZ→Dolby LMS→标准 IPT |
| CM 参数 | DEE `Cm29Params` + T1/T2/T3 + 曲线 | cm_offline `CM29Params`：target/source 控制点、`sor`、`c1/c2/c3`、`slope/offset/power`、`chromaWeight/edgeWeight` |
| 最终映射 | 解析 IPT→LMS'→PQ→LMS→RGB→BT.1886 | 65³ LUT（block 4）三线性 → gamma-encoded target RGB |
| 固定数据 | 4 张固定 LUT（约 320 KiB） | 保留旧四表（legacy DEE）；cm_offline 路径新增 PQ 表（932+943 float32，约 7.5 KiB）+ 65³ LUT（见 §4） |
| 输出 | BT.1886 编码 + BT.709 limited YUV420P10 + <<6 | LUT 已输出 gamma-encoded RGB；只做 RGB→BT.709 limited YUV420P10 + <<6，不再做 BT.1886 编码 |
| 缓存 | 32 MiB per-clip LRU（T1/T2/T3） | 缓存 CM29Params/派生参数；65³ LUT 为 target 1 全局常量，不逐帧重建 |
| AVX2 | 8 像素/迭代，FMA/F16C，标量尾 | 保留 AVX2 框架；新 kernel 按 cm_offline 数学重写；标量用于开发验证 |
| 输出 props/错误处理 | BT.709、Limited、Chroma Left；清除 HDR 属性；关键错误直接报错 | 保留 |

## 3. cm_offline CM 2.9 数学与 RPU 映射

### 3.1 输入与 tone

- 输入 RGB→BT.2020 XYZ→Dolby LMS→PQ OETF（**无 0.3 缩放**）→标准 IPT。
- kernel A 不在输入处 clamp P/T；LUT 坐标阶段才 clamp。
- `CM29Params` 由 L1、mastering/target nits、L2 trim 构建；base rational curve：
  `((c1 + c2·I^sor)/(1 + c3·I^sor))^(1/3)`。
- L2 trim：`(base·slope + offset)^power`；色度：`E = C + chromaWeight·radial`，`gain = clamp(I_post(0.5E+1)/(E(0.5I_post+1)), 0.5, 2)·edgeWeight`，再按 `32/targetMax` 或饱和分支缩放 P/T。
- 65³ LUT：`[R/G/B][T][P][I]`，axis0=T、axis1=P、axis2=I；三线性；输出 `trunc(max(0,v)·65535+0.5)`。

### 3.2 RPU L1/L2 → cm_offline CM29Params（P0-2 已独立复核）

**L1 / source 锚点**
- 原始 L1：XML 顺序 `min,avg,max`；RPU JSON 顺序 `min_pq,max_pq,avg_pq`（`max_pq` 在 `avg_pq` 前）。`raw_L1 = [f32(min_pq/4095), f32(avg_pq/4095), f32(max_pq/4095)]`，**全精度**（不要 6 位小数；6 位可造成 ≤1 LSB 差异）。
- CM29Params 原始 L1 存于 idx8–10（`+0x20/+0x24/+0x28`）。
- base curve 使用的 source 锚点 idx5–7（`+0x14/+0x18/+0x1c`）：
  - `sourceMin = raw_L1.min`
  - `sourceMax = raw_L1.max`
  - `sourceMid = clamp(raw_L1.avg, raw_L1.min + 0.25*(raw_L1.max-raw_L1.min), raw_L1.min + 0.75*(raw_L1.max-raw_L1.min))`
- 中性 L1 时 sourceMid = raw avg；非中性 L1 且 avg 超出 25–75% 带时会被夹取。idx5/idx7 从不调整。
- 原始 L1 与 source 锚点均按 float32 存储。

**source range / target / base curve**
- `spq0 = source_min_pq/4095`、`spq1 = source_max_pq/4095`；`tpq0 = PQ(0.005)`、`tpq1 = PQ(100)`。参考 XML 的 mastering nits = `PQ_EOTF(code/4095)`；cm_offline 读入后与直接用 `code/4095` 等价。
- `r = sqrt((tpq0+tpq1)/(spq0+spq1))`、`sor = 3*sqrt(1/r)`、`delta = 2*((sourceMid-spq0)/(spq1-spq0))*(1-r)*sourceMid`。
- `targetMin=max(tpq0, sourceMin-delta)`、`targetMid=clamp(sourceMid-delta,targetMin,targetMax)`、`targetMax=max(tpq0,min(tpq1,sourceMax-delta))`。
- 解 `(c1+c2*X)/(1+c3*X)=T^3`，`X=S^sor`，`S=sourceMin/Mid/Max`（idx5–7），`T=targetMin/Mid/Max`。
- 已复核：L1 中性及非中性 L1 均可用 idx5–7 复现 target/c1/c2/c3（c3 残差受条件数影响，约 1e-6 量级；不要用 2e-7 作硬阈值）。

**L2**
- 直接公式（P0-2 复核逐字段 0 差）：
  ```
  slope_cm  = (trim_slope / 2048 + 1) / 2
  offset_cm = (trim_offset / 2048 - 1) / 2
  power_cm  = (trim_power / 2048 + 1) / 2
  chromaWeight = (trim_chroma_weight - 2048) / 4096
  edgeWeight   = 1 + (trim_saturation_gain - 2048) / 4096
  ms_weight    = (ms_weight - 2048) / 2048      # CM 2.9 SDR target 上惰性
  ```
- 反解 XML（用于参考 XML）：`S=trim_slope/2048-1, O=trim_offset/2048-1, P=trim_power/2048-1`；`gain=S+O`、`lift=2O/(S+2+O)`、`gamma=2*(2/(P+2)-1)`；chroma/sat/ms 用 `(code-2048)/2048`；写全精度。
- 1.1.0 的 `trim_chroma_weight`/`ms_weight` 不应用；1.2.0 采用 cm_offline 数学后 `chromaWeight`/`edgeWeight` 会生效（`ms_weight` 在 CM2.9 SDR 仍惰性）。

**参考 XML 与验收**
- L1/L2-only 参考 XML：推荐 **v2.0.5**（验证干净）；v5.1.0 + `<L254><CMVersion>2 2</CMVersion>` 输出等价（4/4 bit-identical），但 validation 需 `--disable-validation`。L8 只能由 v5.1.0+L254 2 2 承载。
- L1 全精度、L2 反解全精度、mastering nits 用 inverse PQ。
- **dovi_tool 2.3.4 的 L1 clamp**：v5.1.0 XML 被按 CM4.0 解析，`min_pq=clamp(...,0,12)`、`max_pq=clamp(...,2081,4095)`、`avg_pq` 下限 1229；v2.0.5（CM2.9）avg 下限 819。用 dovi_tool 生成测试 RPU 时，非中性/极端 L1 可能被夹取，不能把差异都归因于 12-bit 量化。
- **验收口径**：比较 DVTrim vs **cm_offline(RPU 重建参考 XML)**；不要比较原始 XML 输出。原始 XML 的十进制 L1/L2/MD 经 12-bit RPU 量化后不可精确恢复（非中性 L1/极端值下差异可远大于 1 LSB）。
- L8 fallback / TID 回退 / 按帧作用域 / 重复 L2 的**产品规则 A/B/C 仍待用户决策**；官方实测语义见 P0-1b 复核与 P0-2 复核报告。在决策前不实现元数据选择层。

### 3.3 输入 stage 的 0 LSB 问题

- cm_offline 的输入 stage 不是精确 ST.2084，而是 932 项 PQ EOTF 表 + 943 项 PQ OETF 表 + 快速 `ln/exp/cbrt/pow` 多项式；tone 子任务已给出这些多项式和 PQ 表。
- 当前 Python 参考实现使用精确 ST.2084，端到端常规 ≤1 LSB、高饱和 ≤3 LSB；LUT/P/T 阶段在给定 JIT 捕获中间量时 0 差异。
- 若 1.2.0 要求 RGB 0 LSB，阶段 0 的 P0 是补完输入 stage：LUT0/LUT1/LUT2 的索引/插值/FMA 顺序、快速数学、LMS 非线性路径。该工作只影响输入 IPT，不改变 LUT/P/T 的已验证部分。

## 4. 65³ LUT 与内存

- 只使用 target 1 的 block 4；文件偏移 `0x11c44a0`，31 字节头，`3×65³` uint16。
- 数据量：uint16 约 **1.57 MiB**；float32 约 **3.29 MiB**。建议嵌入 uint16，加载时转 float32，或直接嵌入 float32；计入内存预算。
- 65³ LUT 是 target 1 的全局常量，不需要每帧/每 clip 重新生成；与 1.1.0 的 T1/T2/T3 缓存不同。
- 1.1.0 的 32 MiB per-clip LRU 可保留用于 CM29Params/派生参数；65³ LUT 可单独作为全局静态数据。
- LUT 来自 cm_offline 内置数据，需在文档/发布说明中记录来源与分发条件；若只嵌入 target 1 的 block，数据量可控。

## 5. 输出路径

- cm_offline RGB16 是 gamma-encoded target RGB（BT.709 BT.1886）；1.2.0 不再做 BT.1886 编码。
- 输出阶段：RGB → BT.709 limited YUV420P10（10-bit 量化）→ 4:2:0 下采样 → 每样本 `<<6` 装入 YUV420P16；保留 1.1.0 的输出 props。
- RGB→YUV 转换允许与 cm_offline 的 YUV 输出有出入；验收以内部 RGB 为 bit-exact 基准，YUV 端记录最大/平均差异和视觉检查。
- 1.1.0 的 4:2:0 下采样滤波器、边缘延拓和输出量化顺序可复用；需确认它们与 cm_offline 的 RGB→YUV 路径不同是允许的（按当前决策是允许的）。

## 6. 验收与测试计划

1. **RGB 基准**：cm_offline CM 2.9 target 1 RGB16；测试集包括中性 ramp、16 色 patch、16 高饱和 patch、lift/gain/gamma/chroma/sat 变体、L2 缺失/重复、L5 动态、不同分辨率。
2. **RGB 容差**：目标 0 LSB；若输入 stage 未补完，记录当前 ≤1 LSB/≤3 LSB 的残差，并作为阶段 0 的 P0 关闭项。
3. **YUV 基准**：1.2.0 输出 YUV420P16 与 1.1.0 输出阶段/参考 YUV 的差异；记录最大/平均 10-bit 差、色度相位、边缘行。
4. **元数据回归**：RPU 帧数多/少/空、CRC、重复 100-nit L2、局部 L2 缺失、**无 L2 时的 L8 fallback（L8Trim→L2 pos3-8、mid/clip/vectors 忽略）**、L5 动态、逐帧 L5、非 8 倍数宽度、边缘像素。
5. **构建/平台**：Windows/Linux x86-64 AVX2；标量开发验证；不引入 AVX-512；FMA/舍入模式一致性检查。

## 7. 阶段 0 任务清单

**P0（必须先做）**
- 定义并固化“从 RPU 生成 cm_offline 参考 XML”的规则（L1 舍入、L2 反解、mastering nits 反量化）。
- 验证 §3.2 的 RPU→CM29Params 直接映射（与 cm_offline XML/GDB 捕获逐项对照）。
- 补完 cm_offline 输入 stage 的 0 LSB（LUT2/辅助路径、PQ 表索引/FMA/快速数学）。
- 核实 cm_offline 的 L5 行为与 1.1.0 L5 规则的交互；决定是否保留 1.1.0 L5 语义。
- 决定 1.1.0 四张固定 LUT 的去留；确定 65³ LUT 的存储/嵌入/来源记录。
- 定义 RGB→YUV 的验收指标（允许出入的范围）。

**P1**
- 验证 1.1.0 的 YUV→RGB 输入路径与 cm_offline 固定矩阵的衔接（RGB 色域/范围/偏置）。
- 验证 L2 chroma/sat/ms 映射、L1 舍入、source 端点反量化。
- 设计 C++ 数据结构：`CM29Params`、65³ LUT 加载器、逐帧缓存、AVX2 kernel 接口。
- 保留 1.1.0 的 RPU 帧数/CRC/L5/输出 props 回归。

**P2**
- AVX2 实现与标量对照；性能/内存预算；Windows/Linux 构建与打包。

## 8. 已确认问题（2026-12-23）

1. “CM4.0 RGB 输出”已确认为 **cm_offline 的 RGB 输出**，不是 Dolby CM 4.0 算法。
2. 参考 XML 采用 **方案 A**（由同一 RPU 反推生成）。
3. RGB bit-exact 按 **0 LSB** 目标执行；YUV 转换允许偏差。
4. 1.1.0 的四张固定 LUT 保留给 legacy DEE 代码；cm_offline 路径新增 PQ 表 + 65³ LUT。
5. L5 保留 1.1.0 规则；cm_offline 的 L5 行为不纳入 1.2.0，除非后续要求完全对齐。
6. L2/L8 fallback 采用 **方案 A**：有任何 L2（全局）则 L8 不参与；只有完全没有 L2 时才用 L8 fallback；无 L2 且无 L8 时报错。


## 9. 阶段 0 实验记录

- P0-1a（L2/L8 核心 fallback，alpha–kilo）：[P0_1a_L2L8_core.md](v1_2/experiments/P0_1a_L2L8_core.md)；材料 `experiments/v1_2/p0_1a/`。
- P0-1b（L2/L8 边界、TID 回退、全局/按帧作用域、重复 L2、多帧、v2.0.5，lima–tango + supp*）：[P0_1b_L2L8_boundary.md](v1_2/experiments/P0_1b_L2L8_boundary.md)；材料 `experiments/v1_2/p0_1b/`；已完成。
- P0-1b 独立复核（49 个新用例）：[P0_1b_review.md](v1_2/experiments/P0_1b_review.md)；材料 `experiments/v1_2/p0_1b_review/`；**6/6 confirmed**；新增 L8 多块选择规则、L8Trim 非零时 mid/clip/vectors 仍忽略。
- P0-2（RPU→参考 XML / RPU→CM29Params 映射）：[P0_2_mapping.md](v1_2/experiments/P0_2_mapping.md)；材料 `experiments/v1_2/p0_2/`；已完成。
- P0-2 独立复核（10 个新 case、35 次运行、29 次 GDB）：[P0_2_review.md](v1_2/experiments/P0_2_review.md)；材料 `experiments/v1_2/p0_2_review/`；**主结论 confirmed；sourceMid clamp 公式闭合**；发现 dovi_tool 2.3.4 L1 clamp。
