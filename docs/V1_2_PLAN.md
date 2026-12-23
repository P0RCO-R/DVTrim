# DVTrim 1.2.0 阶段 0：cm_offline CM 2.9 升级的架构影响与决策

> 状态：1.2.0 已实现、测试、文档并本地提交（分支 `v1.2.0`，未 push）；§0–§10 为阶段 0 决策与实验记录，§11–§20 为 P1 设计、实现、验收、独立审计与 P1-B3d 修复记录；最终 HEAD 的验收数字见 §20 与 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`（不进入源码包）。
> 目标：在 DVTrim 1.1.0 的独立 DM 处理器架构上，用 `cm_offline` 6.0.0-alpha1 的 CM 2.9 target 1 数学替换原有 DEE 路径。

## 0. 已确认的决策

1. **默认路径切换**：1.2.0 的默认 CM 2.9 路径切换为 cm_offline；原 DEE 代码和四张固定 LUT 保留在分支中（legacy/对照），不删除、不覆盖。
2. **重新引入 65³ LUT**：使用 target 1（100-nit BT.709 BT.1886）的 `lipt2rgb` block 4，精确三线性采样。
3. **元数据规则（2026-12-23 决策 C：官方语义 + warning）**：固定 SDR 100 nit；CM2.9 only；按帧生效元数据；L2 TID 优先级 TID1>TID28>TID49；任何 L2 使该帧 L8 不参与；无 L2 才用 L8 fallback；重复 L2 后者生效；无 L2/L8 中性；不因缺失/重复/回退报错。完整规则与 warning 列表见 §10。
4. **架构保留**：YUV420P12 + 外部 RPU 输入、YUV420P16 输出、libdovi、L5 逐帧信任、缓存、AVX2、输出 props、错误处理、Python 只做 VS 封装。
5. **验收基准**：内部 RGB 以 cm_offline 的 RGB16 输出为基准；最终 YUV420P16 的 RGB→YUV 转换允许有出入，但保持 DVTrim 的输出约定（BT.709、Limited、Chroma Left、10-bit 量化后左移 6 位）。

### 0.1 已确认的实施规则（2026-12-23）

- **分支**：从 `main` 新建本地分支 `v1.2.0`；不 push。原 DEE 模式保留在 `main`；`v1.2.0` 分支中也保留原 DEE 代码和四张固定 LUT，不删除；1.2.0 的默认运行路径切换为 cm_offline，DEE 路径作为 legacy/对照保留。
- **L2/L8 规则（2026-12-23 决策 C：官方语义 + warning）**：按 cm_offline 官方 CM2.9 语义渲染（按帧生效元数据；L2 TID1>TID28>TID49；任何 L2 使该帧 L8 不参与；无 L2 才用 L8 fallback；重复后者生效；无 L2/L8 中性），并对异常情况发 warning、不报错。完整规则见 §10。
- **参考 XML**：采用方案 A——由同一 RPU 反推生成 cm_offline 参考 XML（L1 = `code/4095`，L2 由 RPU 码反解，mastering = inverse-PQ(`source_min_pq/source_max_pq`)）。
- **验收**：RGB 目标为 0 LSB；YUV 转换允许偏差。
- **流程**：每个小点使用一个全新 `subagent`（不复用/不 fork），`reasoning_effort=high`，同一时间仅运行一个；根代理只做实验设计、指挥、审查、记录和 commit，不亲自执行实验；实验期间不改 `DVTrim/src`、`DVTrim.py`、构建配置等正式源码；结论必须标注 `[官方实测]`/`[源码推导]`/`[实验假设]`/`[尚未确认]`；证据不足不强行下结论；争议结果交新的独立子智能体复核；每点完成后记录结果和可复现材料，并在 `v1.2.0` 分支本地 commit（不 push）。
- **实验材料**：脚本/小日志/报告提交到仓库的 `docs/v1_2/` 或 `experiments/v1_2/`；大 TIFF、GDB dump、LUT dump 放 `/mnt/data/DV/work/v1_2/`，不提交，仅在报告中记录路径/校验和。

## 1. 已确认的前提与剩余设计项

2026-12-23 已确认：
1. **“CM4.0 RGB 输出” = cm_offline 的 RGB 输出**，不是切换到 Dolby CM 4.0 算法；1.2.0 只实现 CM 2.9 target 1 的数学，不实现 CM 4.0 的 L8 插值/multiscale。
2. **参考 XML** 由同一 RPU 反推生成：L1 = `float32(code/4095)`（全精度），L2 由 RPU 码反解，mastering nits = inverse-PQ(`source_min_pq/source_max_pq`)；详见 P0-2/P0-2 review。
3. **RGB bit-exact** 目标为 0 LSB；YUV 转换允许偏差；验收比较 DVTrim vs cm_offline(RPU 重建参考 XML)。**2026-12-23 18:15 用户直接确认最终验收 A：RGB16 0 LSB + YUV 允许偏差；不以 cm_offline YUV420 输出为 bit-exact 基准。**
4. **四张固定 LUT** 保留给 legacy DEE 代码；cm_offline 路径新增 PQ 表 + 65³ LUT。
5. **L5** 保留 1.1.0 规则；cm_offline 的 L5 行为不纳入 1.2.0。
6. **L2/L8** 采用 2026-12-23 决策 C（官方语义 + warning），详见 §10。

剩余设计/技术项：
- 输入 stage 0 LSB（P0-3a 进行中）。
- warning 的传输机制（扩展现有 `dvt_warning_fn`、每帧 warning 回调或 VS log）。
- RGB→YUV 验收指标（允许偏差范围）。
- 65³ LUT 的嵌入/来源/分发记录。
- 元数据选择层与 1.1.0 帧对齐/缓存/L5 的集成。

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
- L8 fallback / TID 回退 / 按帧作用域 / 重复 L2 的产品规则已决策为 **C（官方语义 + warning）**，详见 §10；官方实测语义见 P0-1b 复核与 P0-2 复核报告。

### 3.3 输入 stage（kernel A）——已闭合（P0-3b / P0-3b review）

- 精确模型：`input_exact_v2.py`（P0-3b）；独立复核见 `P0_3b_review.md`。
- LUT0：932 项 PQ EOTF（0..931）；LUT1：944 项 `930.909*PQ_OETF((exp(i/83.4796219)-1)/8)`（0..943）；LUT2：1025 项 PQ EOTF（0..1024，LUT0 的扩展版）。
- 最终 z 来自 LUT2 反演：`u = fast_ln(1+8c) * 83.4796219`；`j0 = trunc(u)`；`z0 = LUT1[j0] + frac*(LUT1[j0+1]-LUT1[j0])`；`j = trunc(z0)`；由 c 与 `LUT2[j]/LUT2[j+1]` 比较选 `idx=j-1/j/j+1`；`z = idx + (c-lo)/(hi-lo)`；**回退条件 `frac(u) <= 1e-4 OR frac(u) >= 0.9999` → z0**（对 L/M/S 均成立；不是 `idx<0`）。
- fast_ln：kernel-A 多项式（t^8 系数 **-0.117939234**）；range reduction + FMA 顺序按 JIT。旧模型误用 `+0.117939234`，是 P0-3a 自身推导错误（独立复核 live 探针确认 kernel-B 的有效 t^8 也是负，不是 kernel-B 的性质）；旧模型的 odd/最终加法顺序也与 JIT 不完全相同，v2 一并修正。
- 矩阵精确 float32；M 通道不融合：`M = fma(M_Y, Y, (X*M_X)+(Z*M_Z))`；IPT 矩阵预乘 `s=1/930.909`；JIT 累加顺序 S→L→M。
- 验证：`input_exact_v2.py` 在 P0-3a 64、P0-3a review 3×64、P0-3b 新 64、P0-3b review 新 64 上 pre-tone IPT **0.0**；端到端 neutral 与 L2（lift=0.4+gamma=0.4）均 **0 LSB**。
- 旧模型（`input_exact.py`）在近整数 u 边界上 11/64 或 21/64 非零（max 8.68e-6），已由 v2 修正。
- 未确认：kernel-B 完整 range reduction/FMA（仅确认有效多项式）；`idx==1024`/`den==0` 非回退分支（未触发）；其他 target/L1/L2；A 每帧执行两遍的原因。
- 跨会话交叉复核（P0-3b cross-review）：65536 中性码×3 通道 + 64×64 混色探针，v2 0 反例；回退阈值是 f32(1e-4)/f32(0.9999) 且两端闭区间（不是无限精度 1e-4/0.9999）。
- 已接入主 Python 参考（`cm_offline_reverse/python/cm_offline_input_exact.py`，由 `cm29_tone.py` 调用）：neutral patches、field_6/7/3、satcolors 均 0 LSB；1080 行 neutral ramp 仍有 7/1080 行差 1 LSB，需 P0-3c 继续闭合 tone curve（base curve/L2 trim 的 JIT fast cbrt/pow 与 c1/c2/c3 求解精度）。
- 下一步：P0-3c 闭合 tone curve 后，C++/AVX2 按同一顺序实现。

### 3.4 Tone curve 精确性（P0-3c，已闭合，待独立复核）

- 根因：kernel-B tone 链的 JIT fast-math：`fast_pow(I_adj,sor)`、float32 FMA 的 rational/除法、`fast_cbrt`（`vfmsub231ps` 单次 FMA）、以及**即使 `power==1` 也无条件执行 `fast_pow(y,power)`**；c1/c2/c3/sor 与 JIT param struct 位模式一致（不是求解/舍入问题）。
- 精确模型：`tone_exact.py`（已集成到 `cm_offline_reverse/python/cm_offline_tone_exact.py`，`cm29_tone.py` 调用）。与 GDB 捕获的 `I_adj/fast_ln/x/rational/ln/cbrt/z/y/If` 全部 0 ULP；540 个偶数行直接 `If` 0 ULP。
- 端到端：neutral ramp 1080 行、patches×4、satcolors、lift/gain/gamma/lift+gamma 1080 行、P0-3b 两组 4096 像素（neutral/L2）均 **0 LSB**（`cm_offline_reverse/tests/test_e2e.py` 当前 0/1080）。
- 修正：P0-3b 的 0 LSB 只覆盖 64-case 集合；旧 tone pipeline 在 1080 行 ramp 上仍有 3 行 1 LSB（旧 `cm29_tone` 7 行）；已由 P0-3c 精确模型修复。
- 独立复核补充：全部 1080 行（含 540 奇数行）直接 `If` 0 ULP（奇数行由第二条 tone 链 `0x7ffff778a982` 处理）；新 L2 lift+gamma=0.25、gain=0.25 均 0 LSB；**tone base curve 在 `fast_ln` 前 `clamp(I_adj,0,1)`**（主参考已修复；高饱和 field_6 0 LSB）。
- 未确认：第三条 tone 链 `0x7ffff779d7c0` 用途；其他 target/L1、lift+gain/gain+gamma 组合；`ramp_Ipost.npy` 是 LUT 反解而非直接 JIT If。
- 下一步：P0-3c 独立复核；确认后进入 C++/AVX2 实现。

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
- **YUV420 参考限制**：见用户提交的 [YUV420_reference_review.md](v1_2/experiments/YUV420_reference_review.md)。cm_offline 的 YUV420 TIFF 输出存在半幅/采样不明确问题，外部 YUV420 参考不可作为全幅 420 验收基准；1.2.0 的 RGB bit-exact 基准仍用 RGB16，YUV 输出阶段按 DVTrim 自身约定检查。

## 6. 验收与测试计划

1. **RGB 基准**：cm_offline CM 2.9 target 1 RGB16；测试集包括中性 ramp、16 色 patch、16 高饱和 patch、lift/gain/gamma/chroma/sat 变体、L2 缺失/重复、L5 动态、不同分辨率。
2. **RGB 容差**：目标 0 LSB；输入 stage 已闭合（P0-3b/P0-3b review），在已验证域（target 1、neutral/L2）pre-tone 0.0、端到端 0 LSB；其他 L1/L2/target 需扩展测试。
3. **YUV 基准**：1.2.0 输出 YUV420P16 与 1.1.0 输出阶段/参考 YUV 的差异；记录最大/平均 10-bit 差、色度相位、边缘行。
4. **元数据回归**：RPU 帧数多/少/空、CRC、重复 100-nit L2、局部 L2 缺失、**无 L2 时的 L8 fallback（L8Trim→L2 pos3-8、mid/clip/vectors 忽略）**、L5 动态、逐帧 L5、非 8 倍数宽度、边缘像素。
5. **构建/平台**：Windows/Linux x86-64 AVX2；标量开发验证；不引入 AVX-512；FMA/舍入模式一致性检查。

## 7. 阶段 0 任务清单（2026-12-23 更新，P0 数学已闭合，进入 P1）

**P0**
- [已完成] 参考 XML 生成规则（P0-2 / P0-2 review）。
- [已完成] RPU→CM29Params 直接映射、CM29Params 布局与 sourceMid clamp（P0-2 / P0-2 review）。
- [已完成] L2/L8 官方语义与 TID/按帧/重复/L8 多块规则（P0-1a/P0-1b/P0-1b review）。
- [已完成，已独立复核] P0-3a 输入 stage 常规域（kernel A 64/64 0.0；LUT2 为最终 z 来源）。
- [已完成，已独立复核 + 跨会话 65536 码交叉复核] P0-3b 输入 stage 边界（v2 fast_ln/frac(u)；0.0；f32 阈值/闭区间）。
- [已完成，已独立复核] P0-3c tone curve（fast cbrt/pow、无条件 fast_pow；全部 1080 行 If 0 ULP；端到端 0 LSB）。
- [已完成，已修复] P0-3c review 补充 `clamp(I_adj,0,1)`；主参考已修复；satcolors+field_6 0 LSB。
- [已决策] 四张固定 LUT 保留为 legacy；cm_offline 新增 PQ 表 + 65³ LUT。
- [已决策] L5 保留 1.1.0 规则。
- [进行中/由另一会话] P0-5 输出阶段（RGB→YUV420P16）与 L5 集成审计（只做审计/spec，不写生产 C++）。

**P1**
- [待做] 实现官方语义 + warning 的元数据选择层：按帧生效元数据、L2 TID1>TID28>TID49、L8 多块规则、重复后者、无 L2/L8 中性。
- [待做] 设计 warning 传输机制（扩展现有 `dvt_warning_fn`、每帧 warning 回调或 VS log）。
- [待做] C++/AVX2 核心移植：CM29Params、精确 input/tone（按 JIT fast math/FMA 顺序）、65³ LUT 加载/采样、逐帧缓存、输出阶段。
- [待做] 保留 1.1.0 的 RPU 帧数/CRC/L5/输出 props 回归。
- [待做] 扩展测试：TID28/TID49 回退、按帧 L2/L8、重复 L2、无 L2/L8、L8 多块、L8Trim 非零、shot/frame 覆盖、非 8 倍数宽度、边缘像素。

**P2**
- [待做] AVX2 性能/内存预算；Windows/Linux 构建与打包。

## 8. 已确认问题（2026-12-23）

1. “CM4.0 RGB 输出”已确认为 **cm_offline 的 RGB 输出**，不是 Dolby CM 4.0 算法。
2. 参考 XML 采用 **方案 A**（由同一 RPU 反推生成）。
3. RGB bit-exact 按 **0 LSB** 目标执行；YUV 转换允许偏差。
4. 1.1.0 的四张固定 LUT 保留给 legacy DEE 代码；cm_offline 路径新增 PQ 表 + 65³ LUT。
5. L5 保留 1.1.0 规则；cm_offline 的 L5 行为不纳入 1.2.0，除非后续要求完全对齐。
6. L2/L8 采用 **2026-12-23 决策 C（官方语义 + warning）**：按帧生效元数据；L2 TID1>TID28>TID49；任何 L2 使该帧 L8 不参与；无 L2 才用 L8 fallback；重复后者生效；无 L2/L8 中性；不报错；异常发 warning。详见 §10。


## 9. 阶段 0 实验记录

- P0-1a（L2/L8 核心 fallback，alpha–kilo）：[P0_1a_L2L8_core.md](v1_2/experiments/P0_1a_L2L8_core.md)；材料 `experiments/v1_2/p0_1a/`。
- P0-1b（L2/L8 边界、TID 回退、全局/按帧作用域、重复 L2、多帧、v2.0.5，lima–tango + supp*）：[P0_1b_L2L8_boundary.md](v1_2/experiments/P0_1b_L2L8_boundary.md)；材料 `experiments/v1_2/p0_1b/`；已完成。
- P0-1b 独立复核（49 个新用例）：[P0_1b_review.md](v1_2/experiments/P0_1b_review.md)；材料 `experiments/v1_2/p0_1b_review/`；**6/6 confirmed**；新增 L8 多块选择规则、L8Trim 非零时 mid/clip/vectors 仍忽略。
- P0-2（RPU→参考 XML / RPU→CM29Params 映射）：[P0_2_mapping.md](v1_2/experiments/P0_2_mapping.md)；材料 `experiments/v1_2/p0_2/`；已完成。
- P0-2 独立复核（10 个新 case、35 次运行、29 次 GDB）：[P0_2_review.md](v1_2/experiments/P0_2_review.md)；材料 `experiments/v1_2/p0_2_review/`；**主结论 confirmed；sourceMid clamp 公式闭合**；发现 dovi_tool 2.3.4 L1 clamp。
- P0-3a（kernel A 精确输入 stage）：[P0_3a_input_exact.md](v1_2/experiments/P0_3a_input_exact.md)；材料 `experiments/v1_2/p0_3a/`；已完成。
- P0-3a 独立复核（3 组新输入）：[P0_3a_review.md](v1_2/experiments/P0_3a_review.md)；材料 `experiments/v1_2/p0_3a_review/`；**常规域 6/6 confirmed**；新增 `frac(u)` 回退条件与 `fast_ln` caveat；全局位精确需 P0-3b。
- P0-3b（输入 stage 边界闭合）：[P0_3b_input_boundary.md](v1_2/experiments/P0_3b_input_boundary.md)；材料 `experiments/v1_2/p0_3b/`；已完成。
- P0-3b 独立复核（64 个新 case）：[P0_3b_review.md](v1_2/experiments/P0_3b_review.md)；材料 `experiments/v1_2/p0_3b_review/`；**数值结论 confirmed**；修正 kernel-B t^8 符号叙述（旧模型 + 号是 P0-3a 推导错误）。
- P0-3b 跨会话交叉复核（64×64 探针 + 65536 中性码×3 通道）：[P0_3b_cross_review.md](v1_2/experiments/P0_3b_cross_review.md)；材料 `experiments/v1_2/p0_3b_cross_review/`；**v2 0 反例**；f32 阈值/闭区间确认。
- P0-3c（tone curve 精确闭合）：[P0_3c_tone.md](v1_2/experiments/P0_3c_tone.md)；材料 `experiments/v1_2/p0_3c/`；已完成。
- P0-3c 独立复核（新 ramp/全部 1080 行 If/新 L2）：[P0_3c_review.md](v1_2/experiments/P0_3c_review.md)；材料 `experiments/v1_2/p0_3c_review/`；**6 条 confirmed（声明范围）**；新增 `clamp(I_adj,0,1)` 发现并已修复；高饱和 field_6 0 LSB。


## 10. 产品规则决策（2026-12-23，选项 C：官方语义 + warning）

用户已确认：DVTrim 1.2.0 采用 **C：cm_offline 官方 CM2.9 语义 + warning**。

### 10.1 渲染语义（与 cm_offline 对齐）

- 固定 target 1（100-nit BT.709 BT.1886）；CM 2.9 only；不实现 CM 4.0 的 L8 插值/multiscale。
- **按帧生效元数据**：shot 级 + 该帧 frame 级合并；同 TID 的 frame 级覆盖 shot 级；shot 级 L2 对该 shot 所有帧生效。
- 如果该帧生效元数据中存在**任何 L2 block**（任何 TID、任何值，包括 neutral）：
  - 按 TID 优先级选择 L2：**TID1 > TID28 > TID49**；同 TID 重复时**后者生效**（与块出现顺序无关的 TID 优先级；同 TID 内后者）。
  - 该帧**不使用 L8**。
- 如果该帧没有任何 L2 block：
  - 使用 L8 fallback：单 L8 块时 TID1/28/49 均可作用于 target 1；
  - **多 L8 块规则**（官方观测）：取文档顺序（shot→frame）中**第一个 L8 块的 TID**，再取该 TID 下**最后一个块**的值（frame 覆盖 shot）；其他 TID 忽略；机制为 `[实验假设]`，观测为 `[官方实测]`。
  - `L8Trim[0:6]`（lift/gain/gamma/chroma/sat/ms）1:1 映射到 L2 pos3–8；L8 的 mid/clip/vectors 忽略（即使 L8Trim 非零）。
- 无 L2 且无 L8：中性 trim，不报错。
- 无 100-nit L2 / 无 L8 TID1：不报错；按上述 TID 回退使用 TID28/TID49；若没有任何可用 L2/L8 则中性。
- 重复 L2 TID1：不报错，后者生效。
- 不因 metadata 缺失/重复/回退而报错；仅 RPU 解析/CRC/输入格式等关键错误报错（保留 1.1.0 的错误处理）。

### 10.2 Warning（不改变渲染）

对以下情况发 warning（不报错）：
- target 1 使用了 TID28/TID49 的 L2 或 L8 回退；
- 同一 TID 的 L2/L8 重复（取了后者）；
- 该帧无 L2、使用了 L8 fallback；
- 该帧无 L2 且无 L8（使用中性）；
- 多 L8 块并存（按第一个 L8 块 TID + 同 TID 后者生效）；
- L8 fallback 时 mid/clip/vectors 被忽略（可选，低噪声）。

Warning 传输机制待 P1 设计：可扩展现有 `dvt_warning_fn`、增加每帧 warning 回调，或通过 VS log/stderr；需保持 C ABI 清晰。

### 10.3 验收

- RGB bit-exact 仍以 cm_offline(RPU 重建参考 XML) 为准；warning 不影响输出。
- 测试需覆盖：TID28/TID49 回退、按帧 L2/L8 混合、重复 L2、无 L2/L8、L8 多块、L8Trim 非零时 mid/clip/vectors 忽略、shot/frame 覆盖。


## 11. P1 设计（P1-A，2026-12-23，独立复核完成；用户决策已确认，部分待修订）

设计报告：[P1_design.md](v1_2/P1_design.md)；材料 `experiments/v1_2/p1_design/`。核心设计：

- **并行 cm_offline 路径**：新增 `cm_offline_*` 模块；`dvt_create` 默认 cm_offline，`dvt_create_ex(engine=1)` 保留 1.1.0 DEE；旧 `cm29_rpu`/`cm29_tables`/四张固定 LUT/`select_trims` 不动。
- **RPU 是逐帧的**：libdovi/RPU 没有 shot/frame 作用域；shot 级元数据由编码器铺到每帧，frame 级同 TID 通过替换覆盖。DVTrim 按该帧 RPU 块列表选择。
- **TID 推断**：L2 没有 TID 字段，由 `target_max_pq` 推断：TID1=2081、TID28=2851（600 nit）、TID49=3079（1000 nit）；L8 TID 是显式 `target_display_index`。
- **L8Trim 与 L2 Trim 同一 12-bit 编码**：RPU 只有 6 个 trim 字段；C++ 直接 1:1 映射；`ms_weight` L2 13-bit signed、L8 12-bit unsigned，target 1 惰性。
- **L8 多块顺序**：dovi_tool 写出 RPU 前按 `(level,target)` 排序，L8 实际按 TID 升序；原始 XML 文档顺序不可从 RPU 恢复。规则必须按 **RPU 位流顺序**；参考 XML 重建也必须保留 RPU 顺序。`[源码推导]`；用户已确认（2026-12-23 19:27）。
- **Warning ABI**：新增 `dvt_warning_event` + `dvt_warning_fn2` + `dvt_create_ex`；不修改旧 `dvt_warning`；所有元数据 warning 在 create 时计算并回调；旧 `dvt_create` 继续只发短 RPU warning；16 个 warning code。
- **Bridge v2**：必须读 `cmv40_metadata`（当前 bridge 只读 `DmData::V29`）；新函数 `dvt_rpu_parse_nal_v2` 暴露全量 L2 列表、全量 L8 列表、has_v29/v40、计数/overflow、DM IDs；旧函数保留。
- **模块布局**：`cm_offline_types/select/rpu/params/fastmath/input/tone/lut/color/frame/avx2` + 数据 `cm_offline_data`；`cm29_api.*`、`cm29_exports.map`、`DVTrim.py`、`CMakeLists.txt` 最小改动。
- **L5/输出**：新 row kernel 输出 RGB16；`RGB16→YUV420P16` 与 L5 bypass 数学等 P0-5 报告。
- **输入**：1.1.0 `norm_scale` 实际是 1/65535（与 cm_offline 一致）；建议先做 test-only RGB16→RGB16 验收，解耦 YUV 输入量化。
- **1.1.0 冲突**：R05（重复 2081 报错、整片无 2081 报错、只认 2081、忽略 L8）在 1.2.0 offline 路径全部按决策 C 反转；DEE legacy 保留旧策略。

**已确认（2026-12-23 19:27 用户）**：
1. L8 多块按 **RPU 位流顺序**；参考 XML 重建保留 RPU 顺序。
2. 未知 L2 target / 未知 L8 TID：**视为不可用**；无已知 TID 则 **中性 + warning**；不报错。
3. 65³ LUT（1,647,750 B）+ PQ 表（932+944+1025 float32，约 11.3 KiB）：**允许嵌入并分发**，按现有四表同样方式，附来源/NOTICE；提交 `cm29_data/offline_lut4.u16`（或等价）与 PQ 表。
4. 输入验收：先 **test-only RGB16→RGB16**，再 YUV420P12→RGB16。
5. warning ABI：**`dvt_create_ex` / `dvt_warning_event`**；旧 `dvt_create` 默认 cm_offline；DEE legacy 通过 `engine=1`。
6. L5 bypass：等 P0-5 报告。
7. CM29Params C++ 求解器：与 Python 参考网格对照；c3 条件数 260–1120；实现时验证。
8. 构建模式：`DVTRIM_CORE_TESTS_ONLY` 下 offline 数据/测试的处理在 P1-B 实现时确定。

**P1-A 独立复核（2026-12-23，`p1-design-review`）**：10 条关键事实性声明全部 **confirmed**；详见 [P1_design_review.md](v1_2/P1_design_review.md)。需修正/补充：
1. 65³ LUT：`0x11c44a0` 是**含 31 字节头的块起点**；payload 在 `0x11c44bf`，1,647,750 B 的 sha256 `c0ecf235…` 才匹配。
2. 参考 XML 重建必须把 **shot/frame 扁平化到同一作用域** 并保留 RPU 顺序；原始 XML 对 shot+frame 混合 TID 会与 DVTrim 不一致（如 shot T28 + frame T1：原始 XML→0.4，RPU 顺序→0.2）。验收不能用原始 XML。
3. 官方对非 `{1,28,49}` target 并不视为“不可用”：L2 T42/T37/T16、L8 TID16/27/37/42/48 都会被使用；L2 近似“较小 target 优先”，T16 组合可能插值（`[尚未确认]`）；任何 L2（含未知 target）都禁用 L8。用户决策 ② 的“未知→中性”是**有意偏差**；L8 白名单 `{1,28,49}` 会误伤标准 TID27/48。建议 L8 至少纳入标准 TID27/48（或首块 TID 一律使用）；L2 对任何非 `{1,28,49}` target 发 warning（不仅无已知 TID 时）。
4. L2 TID 映射非单射：27/28→2851、48/49→3079、16/18/21→1787、42→2112、37/38→3388；L2 优先级宜表述为 target 优先并注明非单射。
5. libdovi validate 上限 L2=8、L8=5；bridge `MAX=16` 的 overflow 不可达，建议改 8/5 或注明。
6. `dvt_create_ex(engine=DEE)` 只发 SHORT_RPU；旧 `dvt_create` 默认 offline 会静默改变旧 C 调用方输出，需在 CHANGELOG/README 说明。
7. 无 L5 夹具仍需更干净的官方签收（当前无 L5 XML 触发 validation FAIL，但 cm_offline 输出与有 L5 相同）。

**已确认（2026-12-23 19:52 用户）**：
1. **未知 target / L8 TID：选项 A**：**L8 首块 TID 一律使用**（TID16/27/37/42/48 等都生效）；**L2 仍只认 {1,28,49}**（target 2081/2851/3079），其他 L2 target 不用于 trim + warning（任何非白名单 L2 target 都发 warning，即使同时存在已知 L2）。**任何 L2（含未知 target）仍禁用该帧 L8**；若没有已知 L2 则中性 + warning。非标准 L2 target 的官方行为（T42/T37/T16、可能插值）作为**有意偏差**记录，不在 1.2.0 验收范围。
2. **L5 bypass：选项 A**：L5 区外使用 **neutral L2 trim**（slope=1/offset=0/power=1/chromaWeight=0/edgeWeight=1），但**仍应用 base rational curve + 65³ LUT**；L5 几何/R07 沿用 1.1.0。
3. **RGB16→0..1023 归一化**：采用 `f32(rgb16) * f32(1023.0/65535.0)`（单次 float32 乘），随后走 1.1.0 的矩阵/偏移/量化顺序；scalar/AVX2 一致。
4. **其他技术修正**：65³ LUT 块起点 `0x11c44a0`（含 31 B 头）/payload `0x11c44bf`；参考 XML 重建必须扁平化 shot/frame + 保留 RPU 顺序；bridge max L2=8/L8=5；`dvt_create_ex(engine=DEE)` 只发 SHORT_RPU；旧 `dvt_create` 默认 offline 的静默行为变化写入 CHANGELOG/README。

确认后进入 P1-B 实现。


## 12. P0-5 输出阶段与 L5 审计（2026-12-23，另一会话 spec-only）

报告：[P0_5_output_L5.md](v1_2/P0_5_output_L5.md)；材料 `experiments/v1_2/p0_5/`；只读审计，未改生产源码。

关键事实：
- 1.1.0 的 RGB→YUV 矩阵/量化/4:2:0 下采样嵌在 `color_row` + `render_frame` 中，无独立 output-stage 函数；新路径应从 step 12 开始，不能整行复用旧 `color_row`（会重复 BT.1886）。
- 1.1.0 固定输出常量：`rgb_to_yuv` 3×3、`out_scale=1023`、`out_off=0`、`y_off=64`、`u/v_off=512`、clamp `[0,1023]`；顺序：`R/G/B = fma(RGB,1023,0)` → 3 次乘/FMA → +offsets → clamp → +0.5/trunc → 10-bit 4:4:4 → **先量化后下采样** → H 9-tap（`>>12`、clamp）→ V 12-tap（`+256>>9`、clamp）→ `<<6`；边缘 replicate；全帧下采样。
- L5：active rect 内完整 tone；区外 1.1.0 只旁路 DEE step 7（T1/T2/T3+增益），其余仍执行；空有效区在写前报错；原始 L5 不取偶/不裁剪；R07 右缘 `right_eff` 只影响 tone 分段；全帧 chroma 下采样会串扰约 3 个色度样本。
- `select_trims` 的无 L5 `trim_offset>2048` 夹取是 DEE 专属；offline 不采用（P0-2 的 lift=0.4 无 L5 用例与 P1-A 复核支持）。
- 新路径的 L5 bypass 数学**未定义**：1.1.0 的“跳过 DEE tone”不能直接套到 base rational/L2 trim/65³ LUT。
- RGB16→0..1023 的归一化顺序需唯一化；P0-5 建议写死一个公式（如 `f32(rgb16) * f32(1023.0/65535.0)`）并做 scalar/AVX2 一致性。
- 新路径输出常量建议嵌入 offline 数据（与 1.1.0 fixed tables 同 bit pattern），加相等性测试；不运行时依赖 DEE 数据。

**建议（待用户确认）**：
- L5 区外：使用 **neutral L2 trim**（slope=1/offset=0/power=1/chromaWeight=0/edgeWeight=1），但**仍应用 base rational curve + 65³ LUT**；L5 几何/R07 沿用 1.1.0。这样 L5 限制 L2 trim，保留 CM2.9 基础映射；与 1.1.0“跳过整个 DEE tone”不同，需明确记录。
- RGB16 归一化：`f32(rgb16) * f32(1023.0/65535.0)`（单次 float32 乘），随后走 1.1.0 的矩阵/偏移/量化顺序。
- 输出阶段不感知 L5；上游按 full/bypass 行模式给出 RGB16 行。


## 13. P1-B1 C++ 标量核心原型（2026-12-23，已完成）

报告：[P1_core_prototype.md](v1_2/P1_core_prototype.md)；材料 `experiments/v1_2/p1_core/`；未改生产源码。

结果：
- CM29Params：17/17 XML 逐位一致；Python JSON 网格 1018 case 中 1004/1018 逐位一致（14 个 target==source 恒等映射仅 c1/c3 ~1e-19/~1e-15 double 求解噪声，base curve 差 ≤1.8e-15，1080 行 ramp 0 LSB）；P0-2 GDB 10 case 与 Python 一致（继承 Python 对 GDB 1–21 ULP 残差，非移植引入）。
- Kernel A：96,990 像素（290,970 通道）0 ULP；P0-3b/P0-3b review GDB 各 4096 像素 0 ULP。
- Kernel B：11 XML × 96,990 点 = 1,066,890 点 0 ULP；P0-3c review 1080 行 If 0 ULP。
- 65³ LUT：31,509 坐标 0 差；端到端 RGB16→RGB16 15/15 case **0 LSB**（22,825,984 像素，bad=0/maxdiff=0）；FMA_HW 变体 0 差。
- 输出量化：本原型按 `cm29_lut.py` 两步舍入；扫描两步 vs FMA 0 差异（823,875 LUT + 2M 随机）；生产建议按 JIT 用单舍入硬件 FMA。

未解决/未验证：
- 非中性 L1 端到端未验证（继承 Python 对 GDB 的 1–21 ULP；需另生成 cm_offline 参考并闭合求解器顺序）。
- YUV420P12 输入、L5、AVX2、RPU/metadata selection、warning ABI 不在本任务范围。
- 输出量化两步 vs FMA 的最终生产选择待 lead 按 JIT 证据确认（建议单舍入硬件 FMA）。
- `idx==1024`/z clamp 等防御分支在有效 RGB16 域不可达。

生产建议：标量/AVX2 统一单舍入硬件 FMA；`-ffp-contract=off`；M 非融合；`fast_pow(y,1)` 不短路；`clamp(I_adj,0,1)` 与未 clamp I_adj 分开；LUT 采样真 `fmaf`；常量用十六进制浮点字面量。


## 14. P1-B2a Bridge v2 原型（2026-12-23，已完成，待集成）

报告：[P1_bridge_v2.md](v1_2/P1_bridge_v2.md)；材料 `experiments/v1_2/p1_bridge_v2/`；未改正式源码。

- `DvtRpuInfoV2` 444 B；`DvtL2BlockV2` 20 B×8；`DvtL8BlockV2` 36 B×5；上限 **L2=8/L8=5**（与 libdovi validate 一致）；旧 `DvtRpuInfo` 96 B / `dvt_rpu_parse_nal` 未改（前 184 行逐字节一致）。
- v29 全量 L2、v40 全量 L8，**保持位流顺序不排序**；`has_v29/v40`、`l1_count/l5_count`、DM ids/scene、counts/overflow；`has_dm==0` → default。
- 验证：与 dovi_tool export JSON 88 RPU/92 帧 **0 差异**；与 `block_order_summary.json` 59 RPU/63 帧 **0 差异**；旧函数 vs v2 派生字段 142+6 帧 **0 差异**；L8 length 10/12/13/19/25 缺省 2048/128 正确；错误/参数 7 类 rc/文本 0 差异（仅 `_v2` 前缀）；未排序/重复/compressed/no-DM 等专项 0 差异；性能 1.3–1.6 µs/NAL。
- 语义注记（写入 §3.4 实现注记）：`l2_count/l8_count` = 已存条目数（≤上限；C++ 先检查 overflow）；DM ids/scene 为 u32（>u32::MAX 钳制）；L8 `length` u8（>255 钳到 255）；隐式填充 4 B，不要 memcmp 整结构；`has_v29` 在 DM 帧恒为 1。
- 集成：把 `rpu_bridge/src/lib.rs` 的 v2 追加部分合入 `DVTrim/rpu_bridge/src/lib.rs`，`cm_offline_rpu.hpp` 作为 C++ 镜像；`cm29_rpu.cpp` 未来切换（本点未做）。


## 15. P1-B2b 离线时间线 + 选择层 + warning（2026-12-23，已完成）

报告：[P1_b2b_meta.md](v1_2/P1_b2b_meta.md)；材料 `experiments/v1_2/p1_b2b_meta/`；未改正式源码。

- **时间线**：短 RPU 补齐（复制最后有效帧完整元数据 + 一次 `SHORT_RPU`）、长 RPU 尾部忽略、no-DM 继承、compressed DM（base 继承，扩展本帧）、缺 L1/首帧无 DM 报错；1.1.0 的重复 2081/无 2081 报错按决策 C 取消。
- **选择**：任何 L2 禁用 L8；L2 只认 {2081,2851,3079}，TID1>TID28>TID49、同 TID 取最后；**任何非白名单 L2 target 都发 `L2_UNKNOWN_TARGET`**；无已知 L2 → neutral；无 L2 → L8 首块 TID 锁定（任意 TID 一律使用）、同 TID 取最后；无 L2/L8 → neutral。
- **Warning**：16 个 code；aggregate/per-frame/verbose/none；`dvt_warning_event` 72 B、`dvt_create_opts` 32 B；`WarningCollector`；`dvt_create_ex` 流程草案。
- **测试**：51 单测/274 断言 0 失败；语料 59 RPU/63 帧/101 块与 bridge/block_order 及独立 Python 重算 0 差异；cm_offline 31 用例 match 15、xml_order_deviation 4、intentional_deviation_unknown_target 8、official_nonstandard_combination 4、unexpected 0；1.1.0 错误文本/短 RPU 字段对齐；时间线 17 用例全过。

**lead 决策（对报告 §3.2 的确认，2026-12-23）**：
1. `L2_UNKNOWN_TARGET`：`tid` = 选中的已知 TID（无已知=0）；`value0` = 首个未知 target；`block_count` = 未知 target 块总数；消息按原型两套变体。**接受**。
2. `L8_UNKNOWN_TID`：消息改为“using its L8 trim”（决策 A）；仍为默认信息性 warning。**接受**。
3. `L8_TID_FALLBACK`：选中 TID != 1（含 28/49 及其他）都发；`L8_UNKNOWN_TID` 表示 TID ∉ {1,28,49}（信息性；TID27/48 是标准 600/1000-nit，仅告警措辞）。**接受**。
4. `SHORT_RPU` 在 per-frame 模式仍为 clip 级事件（count=padded、frame_index=rpu_frames、frame_end=video-1）。**接受**。
5. per-frame cap 默认 65536（不进 ABI）；`TRUNCATED` 语义按原型；`warning_mask` 为全部条件位（含 verbose，与 mode 无关）；no-DM 帧复制完整 meta（含计数）。**接受**。
6. `dvt_create_ex(engine=DEE)` 生产只发 `SHORT_RPU`（不发元数据 warning）；原型拒绝 DEE 仅为原型限制。
7. 生产实现时：长 RPU 只解析 active 前缀（`min(nals, video_frames)`），尾部错误忽略；`OfflineRawFrame::parse_error` 改为解析层错误处理。


## 16. P0-6 RPU→cm_offline 参考 XML 重建（2026-12-23，另一会话，已完成）

报告：[P0_6_refxml.md](v1_2/P0_6_refxml.md)；材料 `experiments/v1_2/p0_6/`；未改生产源码。

- **重建规则**：每帧一个 `<Shot>`（无 `<Frame>`）扁平化 shot/frame；L2/L8 按 RPU 位流顺序写出（不排序、不合并）；L1=`%.12g` 的 `code/4095`（float32 等价）；L2/L8 trim 用 cm_offline 参数化反解（gain=S+O、lift=2O/(S+2+O)、gamma=2(2/(P+2)-1)、chroma/sat/ms=(code-2048)/2048）；mastering nits=PQ_EOTF(source code/4095)；L2 target→TID `{2081→1,2851→28,3079→49}`（多对一；非标准 target 仅 research TID 并排除）；含 L8 → v5.1.0+L254 2 2，仅 L1/L2 → v2.0.5；L8 extras 四子节点必写（缺省 2048/128）。
- **验证**：69/69 cm_offline 运行成功、69/69 RPU↔XML roundtrip；31 个 acceptance-eligible case 与 Python 参考 0 LSB；**29 个可作 1.2.0 RGB16 0-LSB 夹具候选**（16 id_accept、5 flatten_accept、3 rpu_order_accept、5 extras）；2 个 dedup DOC-ONLY；**26 个 unknown_target 排除**（L2 1787/2112/3388 或 L8 TID 16/27/37/42/48）。
- **关键差异**：原 XML 与重建 XML 对 L8 多块/shot+frame 混合 TID 不一致（原 XML 按文档顺序、重建按 RPU 顺序）；`rv_l8_order_t1_t28` 原 XML 因 12-bit 量化仍差 66 LSB → 验收必须用重建 XML。
- **注意**：`rv_l2_ms_minus1` 的 cm_offline 日志有 `FAIL ... expected -1 <= MultiScale <= 1` 但 rc=0、输出 0 LSB（ms 惰性）。
- 验收夹具位置：`experiments/v1_2/p0_6/{xml,results}`；`results/acceptance_matrix.tsv` 列出每 case 分类。


## 17. P1-B3a 生产集成（2026-12-23，已完成并合入）

报告：[P1_b3a_integration.md](v1_2/P1_b3a_integration.md)；材料 `experiments/v1_2/p1_b3a/`。

- **生产代码**：`rpu_bridge/src/lib.rs` 追加 v2；`src/cm_offline_{constants,data,params,lut,kernels,meta,rpu,frame,clip,warning}`；`src/cm29_api.{h,cpp}`（`dvt_create` 默认 cm_offline、`dvt_create_ex` engine/warning、`dvt_render` 分发、`dvt_version` 1.2.0）；`cm29_exports.map`；`DVTrim.py` 1.2.0（`engine="cm_offline"|"dee"`、事件 warning）；`CMakeLists.txt` 1.2.0；`NOTICE.md`/`CHANGELOG.md`/`README*`；`cm29_data/offline_lut4.u16`（1,647,750 B）、`offline_pq.bin`（11,604 B）、`offline_mats.bin`（108 B）；`scripts/gen_cm_offline_data.py`。
- **YUV 输入**：1.1.0 整数上采样 + RPU ycc 矩阵 + `(R-0)*f32(1/65535)` + clamp [0,1.5] + `trunc(R*65535+0.5)` → RGB16（DVTrim 输入约定）。
- **YUV 输出**：`f32(rgb16)*f32(1023/65535)` + 1.1.0 RGB→YUV 矩阵/偏移/量化 + 1.1.0 色度下采样 + `<<6`；offline 自带输出常量（与 1.1.0 fixed tables 位模式一致）。
- **L5**：1.1.0 几何/R07；区外 neutral-trim CM29Params（仍做 base curve + LUT）；空区报错；全帧下采样。
- **测试**：`test_offline_{params,core,meta,rpu,frame}`（两模式）+ `test_offline_api`（完整构建）+ `render_rgb16_cli`；`tests/native/data/` golden（sha256 校验）；旧 5 个 DEE 测试不变。
- **lead 复核**：全新构建 CTest 11/11；core-only 8/8；RGB16 验收（P0-6 参考）43 case/192,512 px bad=0 maxdiff=0；YUV 结构检查通过。
- **未完成/风险**：offline AVX2（B3b）；1.1.0 遗留 `tests/native/test_api.py` 未更新；非中性 L1 的 sourceMid 为 P0-2 继承项（P0-6 `p02_other_*` 已 0 LSB）；数据分发需项目所有者确认授权。
- **验收口径说明**：P1-B1/P0-3c 的原始 XML 参考不是 RPU 路径可达参考（P0-2 规则 7）；0-LSB 验收用 P0-6 的 RPU 重建参考 XML。原始 XML 参考与 RPU 路径可差 1–6 LSB（neutral vramp 1、patcolors 6、satcolors 1、newcases 5、review 5），由 `test_offline_core` 的 code-derived metadata 覆盖。


## 18. P1-B3b offline AVX2（2026-12-23，已完成并合入）

报告：[P1_b3b_avx2.md](v1_2/P1_b3b_avx2.md)；材料 `experiments/v1_2/p1_b3b/`。

- **AVX2 覆盖**：kernel A、kernel B、65³ LUT 采样（gather，R/G 与 B 的 FMA 顺序）、YUV→RGB16 行、RGB16→YUV 行、融合 core row；8 像素/迭代 + 标量尾；无近似指令。
- **保持标量**：L5 行分段、1.1.0 整数色度上/下采样、`<<6`。
- **默认路径**：`opts==NULL`/`KernelMode::Default` → AVX2；`kernel==0`/`Scalar` → 标量；DEE 未动。
- **对拍**：`test_offline_avx2` 16,099,583 samples/pixels 全部 0 ULP/0 LSB（kernel A/B、LUT、YUV 行、core row、160 随机 YUV 帧、216 随机 RGB16 帧）；黄金数据 0 LSB；43 case × 2 内核 0 LSB。
- **CTest**：完整 12/12；core-only 9/9；旧 DEE 5 项通过（lead 复核：全新构建复跑）。
- **性能**（1920×1080，10 帧，3 次中位）：YUV 全流程 496.21 → 169.87 ms（2.92×）；RGB16 core 428.68 → 144.71 ms（2.96×）；L5 同量级。LUT 3,295,500 B（3.14 MiB）float32；AVX2 不复制表；每帧分配与标量相同。
- **编译选项**：`cm_offline_avx2.cpp` 用 `-mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off`；**标量 offline TU 增加 `-mfma`**（`std::fma` → `vfmadd`，单舍入，符合“统一硬件 FMA”决策；全部黄金仍 0 LSB）。
- **测试钩子**：`DVTRIM_OFFLINE_TEST_HOOKS` 分支计数器仅在 `test_offline_avx2` 编译；生产库无计数器。
- **风险**：无 CPUID 运行时回退（库按 `-mavx2` 构建，与 1.1.0 一致）；MSVC 配置已改但未在本机验证；性能受负载影响 ±10%。


## 19. P1-B3c 文档/打包/CI/Python 集成测试与收尾验证（2026-12-23，完成）

- **文档**：`docs/ALGORITHM.md`、`docs/BUILD.md` 更新为 1.2.0；新增 `docs/V1_2_ISSUES.md`（有意偏差、非声明、平台/数据/测试状态）；`README.md`/`README.zh-CN.md`/`CHANGELOG.md` 与最终决策核对；本节记录收尾状态。
- **打包/CI**：`scripts/package.py` 升到 1.2.0（offline 源码/数据、`tests/native/data/` golden、`docs/V1_2_*` 与 `docs/v1_2/*.md`；二进制白名单同步）；`.github/workflows/ci.yml` 检查 offline 生产 TU、`cm_offline_data.cpp` 摘要、完整 12 项 / Linux core-only 9 项 CTest、源码包内容与 `py_compile`；`build-linux.sh`/`build-msvc.bat`/`build-mingw.bat`/`Makefile` 仅更新版本注释。
- **Python 集成测试**：`tests/native/test_api.py`、`tests/test_vs.py` 更新为 1.2.0（默认 cm_offline；DEE legacy 经 `engine="dee"` 保留官方 `colorpatches` MD5；新增 `dvt_create_ex` 引擎/警告模式、短 RPU 事件、offline 确定性/回归检查）；`test_fixed.py`/`test_color.py`/`tests/reference/*` 保留为 DEE 参考测试。
- **验收状态**：实现完成；全新完整构建 12/12、core-only 9/9、官方 `scripts/build-linux.sh`、P0-6 43 case × 2 内核 0 LSB、源码包 `--inspect`、`test_api.py`/`test_vs.py`/`test_fixed.py` 均已运行。逐项命令、结果与风险见 [P1_b3c_finalize.md](v1_2/P1_b3c_finalize.md)（`experiments/v1_2/p1_b3c/`）。
- **lead 复核（2026-12-23 22:40）**：全新构建 CTest 12/12；`test_api.py` 13/0；`test_vs.py` 12/0；`test_fixed.py` 11 OK；源码包 `--inspect` OK（文件数/大小/哈希随文档编辑变化；最终 HEAD 的实测值记录在 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`，不进入源码包）；RGB16 43 case × 2 内核 0 LSB；CI YAML 可解析。
- **已知限制/未完成**：见 `docs/V1_2_ISSUES.md`；Windows 构建与 GitHub Actions 未在本机实机运行；数据分发口径见 `NOTICE.md`（项目所有者已确认 offline 数据与四张固定表同口径；再分发者需自行确认权利）。


## 20. P1-B3 独立审计与 P1-B3d 修复（2026-12-23，完成并提交）

- **独立审计**：`p1-b3-review`（只读，对象 HEAD `a6a6d11`）结论 **Critical 0 / Major 1 / Minor 8 / Nit 2**；报告 [P1_b3_review.md](v1_2/P1_b3_review.md)，材料 `experiments/v1_2/p1_b3_review/`。审计后 lead 另发现一处 R07/`has_l5 == false` 与 1.1.0 不一致（审计未覆盖），一并由 P1-B3d 修复。
- **P1-B3d 修复**（仓库记录 [P1_b3d_audit_fixes.md](v1_2/P1_b3d_audit_fixes.md)；完整报告与材料 `experiments/v1_2/p1_b3d/`）：
  - **A（R07/无 L5，正确性）**：`compute_l5_geometry` 在 `has_l5 == false` 时也应用 R07（R=0），与 1.1.0 逐条一致；`offline_frame` golden 重新生成，`r07_10x6` 改用非中性 trim 以真正覆盖“最后 6 列 bypass”；`test_offline_frame` 新增无 L5 R07（width 12/10）、全零 L5 等价、忽略非零字段等断言（RGB16 与 YUV 路径）。RGB16 验收（64×64，pad=0）不受影响。
  - **B（M-1，Windows CI）**：`if(WIN32)` 下为 `test_offline_api` 增加 POST_BUILD，把 `$<TARGET_FILE:dvtrim>` 复制到 `$<TARGET_FILE_DIR:test_offline_api>`；未在 Windows 实机验证，Linux 构建/测试不变。
  - **C（n-1，防御性）**：`decode_pq_A` 的 LUT0 索引上界由 1023 改为 930（标量与 AVX2 一致）；可达域（`v ≤ 1.0`，`i ≤ 930`）不变，仅修复 `v > 1.0` 不可达路径的越界读；0 ULP/0 LSB 不变。
  - **D（文档）**：m-1 README 元数据 warning 归属；m-2 源码包数字改为不随文档编辑变化的描述（最终 HEAD 实测值只在 `experiments/v1_2/p1_b3d/`）；m-3 L5 零边距 caveat 限定 DEE；m-4 F16C/CPUID 精确化；m-5 数据许可措辞与 NOTICE 统一；m-6 历史实验材料不删除；m-7 create 时报错时机；m-8 R04/R05 SKIP；U-1 `den == 0` 未确认风险；n-2 `.gitignore` 版本；时间戳/计划头；新增本节与 `docs/v1_2/P1_b3d_audit_fixes.md`。
- **P1-B3d 最终验收（2026-12-23，最新工作区）**：全新完整构建 CTest **12/12**（0 编译告警）；core-only **9/9**；RGB16 验收 **43 accept × 2 内核 = 86 次 / 385,024 px，bad=0 maxdiff=0**（26 unknown_target 按决策 C 排除；YUV 结构检查 ok）；`test_offline_frame` 新断言通过；`test_offline_avx2` 16,099,583 samples/pixels 0 LSB；`test_api.py` **13/0**；`test_vs.py` **12/0**；`test_fixed.py` 11 OK；`test_l5.py`（DEE legacy）全 PASS；`test_rpu`（有 assets）124 checks、R04/R05 SKIP；源码包 `--inspect` **OK**（最终文件数/大小/sha256 记录在 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`，不写入归档文档以避免自引用）；文档链接 0 失效；CI YAML 可解析。
- **未完成/风险**：Windows CI/构建仍未实机验证（M-1 按机制修复）；U-1 `den == 0` 仍未确认；R04/R05 参考目录缺失导致 `test_rpu` 124 checks（非 1.2.0 回归）；`experiments/v1_2` 历史材料约 22.5 MB 未清理（m-6）；性能数字未由 P1-B3d 复测。
