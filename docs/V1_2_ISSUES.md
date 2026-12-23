# DVTrim 1.2.1 已知限制、非声明与未确认项

本文列出 1.2.1（默认 cm_offline 引擎 + DEE legacy，沿用 1.2.0 的引擎与元数据策略）在交付时仍未覆盖或明确不作声明的范围。1.2.1 修复见 [CHANGELOG](../CHANGELOG.md)；1.1.0 DEE 的历史限制见 [V1_1_ISSUES.md](V1_1_ISSUES.md)；验收口径与证据见 [V1_2_PLAN.md](V1_2_PLAN.md) §16–§20 和 [docs/v1_2/](v1_2/)；P1-B3 独立审计与 P1-B3d 修复见 [P1_b3_review.md](v1_2/P1_b3_review.md) 与 [P1_b3d_audit_fixes.md](v1_2/P1_b3d_audit_fixes.md)。

## 0. 1.2.1 修复

- 首个 Annex B 起始码之前的非零内容现在在创建阶段报 `RPU frame 0`，不会把下一条记录当作第 0 帧，也不会进入短 RPU 补帧；合法前导零、单条裸 NAL、真正短 RPU 和有效范围外的损坏尾条保持原行为。
- SDR 输出同时清除带与不带一个前导下划线的 HDR/DV 属性（`MasteringDisplay*`、`ContentLightLevel*`、`MaxCLL`、`MaxFALL`、`HDR10*`、`DolbyVision*`）；旧 `_ColorRange` 单独处理，未扩大到其他下划线属性或包含 HDR 的业务键。
- Python 集成测试的内置用例只使用仓库 RPU 与合成素材；外部素材缺失只跳过依赖用例并单独统计。长 RPU 只解析活动前缀，NAL 改为指向文件缓冲区的零复制视图；警告聚合按模式收集，消息在投递时格式化。详见 [V1_2_1_P2_02.md](v1_2/V1_2_1_P2_02.md) 与 [V1_2_1_P2_03.md](v1_2/V1_2_1_P2_03.md)。
- 其余 1.2.0 限制、偏差与非声明继续适用。

## 1. 有意偏差（不在 0-LSB 验收内）

- **非标准 L2 target**（T16/T42/T37/38 等，target_max_pq 1787/2112/3388 等）：cm_offline 官方可能使用或插值这些 L2；DVTrim 1.2.1 沿用 1.2.0 的决策 C，只认 `{2081, 2851, 3079}`，其它 target 不用于 trim，并在**任何**非白名单 L2 出现时发 `DVT_WARN_L2_UNKNOWN_TARGET`（即使同帧有已知 target 胜出）。若该帧没有已知 L2，则使用中性 trim，且任何 L2 仍禁用该帧 L8。P0-6 的 26 个 `unknown_target` 用例按此排除，不参与 0-LSB 验收。
- **未知 L8 TID**（TID 16/27/37/42/48 等）：按最终决策 A，**L8 首块 TID 一律使用**（任意 TID 的 6 个 trim 均 1:1 生效），并额外发信息性 `DVT_WARN_L8_UNKNOWN_TID`；这与“未知即不可用”不同，是有意选择。TID 27/48 本身是标准 600/1000-nit 目标，仅告警措辞。
- **L8 多块顺序**：以 RPU 位流顺序（bridge v2 保持，不排序）为准；参考 XML 重建也必须保留该顺序。原始 XML 的 shot/frame 文档顺序不能用于判定。
- 上述差异只影响元数据选择与 warning，不影响解析/CRC/输入格式等关键错误的报错行为。

## 2. 输出与验收范围

- **RGB16 是 0-LSB 验收基准**：对 cm_offline 从 **RPU 重建参考 XML**（P0-6）得到的 RGB16 输出比较。P0-6 的 43 个可接受 case（P0-2 12 个 + P0-6 已知 TID/接受类 31 个）在 AVX2 与标量内核上均为 0 LSB。
- **YUV420 输出是 DVTrim 自身约定**：`RGB16 → 10-bit YUV 4:4:4 → 1.1.0 色度下采样 → <<6`。不声称与 cm_offline 的 YUV420 输出逐位一致；P0-5 已指出 cm_offline 的 YUV420 参考存在半幅/采样不明确问题。YUV 路径只做结构/一致性验证（低 6 位为 0、padding 不写、越界报错、AVX2 与标量逐样本一致、L5/R07 分段）。
- **没有 L5 夹具的 YUV 参考**：L5 只做结构、oracle（独立 Python 实现）与逐像素 full/bypass 对照；没有与外部 cm_offline 的 L5 YUV 参考对比。L5 几何、空有效区报错与 R07 右缘沿用 1.1.0；区外使用 neutral trim 但保留 base curve + 65³ LUT，这一点与 DEE 不同。R07 对 width ≥ 8 始终生效，无 L5 时 R = 0（仍 bypass 尾部 `max(0, min(pad, 8))` 列，与 1.1.0 逐条一致）；cm_offline 下全零 L5 与无 L5 等价（DEE 的“无 L5 时正 Offset 夹取”不适用）；RGB16 验收集为 64×64（pad = 0），R07 不影响验收。
- **原始 XML 参考（P1-B1 / P0-3c）与 RPU 路径存在 1–6 LSB 差异**（neutral ramp 1、patcolors 6、satcolors 1、newcases 5、review 5；P0-2 规则 7 指出可达 107 LSB）。原因是原始 XML 的十进制元数据经 12-bit RPU 量化后不可精确恢复；这些文件不作为 0-LSB 验收。同样的输入已由 `test_offline_core` 的 code-derived metadata 覆盖。
- 非中性 L1 的 `sourceMid` 缺口是 **P0-2 继承项**（`sourceMid` 夹取公式已由 P0-2 review 闭合）；P0-6 的 `p02_other_*` 等非中性 L1 case 已 0 LSB 覆盖，但不构成对任意 L1/source 组合的泛化证明。
- 不声称与外部 cm_offline 二进制在任何输入上普遍逐位一致；`test_offline_*` 的黄金与 P0-6 验收集是当前声明的范围。

## 3. 引擎行为差异（1.2.1 vs 1.1.0，沿用 1.2.0 的引擎差异）

- 默认 `dvt_create()` / `DVTrim()` 已切换到 cm_offline，输出可能与 1.1.0 DEE 不同。要复现 1.1.0 数学与元数据策略，请显式使用 `engine="dee"` / `DVT_ENGINE_DEE`。
- 1.1.0 的“重复 2081 报错”“整片无 2081 报错”“只认 2081、忽略 L8”在 cm_offline 引擎中按决策 C 取消/反转；DEE 引擎保留旧行为。
- **cm_offline 引擎不消费 RPU 的 `rgb_to_lms`**：输入 YUV→RGB 使用 RPU `ycc_to_rgb`，但 RGB→XYZ→Dolby LMS 使用 cm_offline 的固定 BT.2020/Dolby 矩阵。因此仅 `rgb_to_lms` 不同（例如 P3 primaries）而 L1/L2 相同的 RPU，在 cm_offline 下输出相同；DEE 下会不同。这是 cm_offline 的固定矩阵行为，不是缺陷，但选片/验收时需知悉。
- **参数预计算与报错时机**：非法 L1（非单调）、`source_min >= source_max`（如 0/0）、奇异 base-curve 系统、trim/ms 范围越界等在 **create** 时报 `DVT_E_RPU`（消息含 `frame N:`），因为 offline 在 create 时预计算参数；1.1.0 在 render 时才报错。这是设计取舍（clip 创建后只读、可并发渲染）。真实 RPU 若缺 source PQ 可能因此失败。
- `dvt_create()` 的旧 `dvt_warning` 回调只接收短 RPU warning（1.1.0 文案）；元数据 warning 只通过 `dvt_create_ex` 的 `dvt_warning_fn2` 发送。`dvt_create_ex(engine=DEE)` 只发 `SHORT_RPU`。
- 警告的 per-frame 事件上限（65536）是内部常量，未进入 C ABI；超出时以 `DVT_WARN_TRUNCATED`（code 16）汇总。

## 4. 构建、平台与运行时

- **无 CPUID 运行时回退**：整个库按 `-mavx2`/`-mfma` 构建（禁用 AVX-512），运行要求 AVX2+FMA。offline AVX2 TU 编译时带 `-mf16c`，但反汇编 **0 条 F16C 指令**；F16C 仅 DEE 的 AVX2 TU 使用。1.1.0 DEE 的 `color_row_avx2` 有 CPUID（AVX2+FMA+F16C）检查与标量回退，但 cm29 标量 TU 仍含 AVX2 指令，因此不构成非 AVX2 可移植路径。`DVT_KERNEL_SCALAR` 是标量参考内核选择，不是非 AVX2 CPU 的可移植回退；标量 offline 也要求 FMA。
- **MSVC/MinGW 配置已更新但未在本机实机验证**：本机只有 Linux/GCC 16.2.1 工具链。CMake 已为 `cm_offline_avx2.cpp` 配置 `/arch:AVX2;/fp:precise`，标量 TU 为 `/arch:AVX2`；Windows 构建脚本/CI 配置需在 Windows 环境复核。
- **L5 分段与 1.1.0 整数色度上/下采样保持标量**；AVX2 只覆盖行内核。LUT 随机访问受缓存层级限制，1080p 全流程约 2.9× 加速（相对同为硬件 FMA 的标量实现）。
- **LUT0 索引上界（防御性）**：`decode_pq_A` 的 LUT0 索引 clamp 为 `[0, 930]`（`kPqLut0` 共 932 项），标量与 AVX2 一致。可达域 `rgb16/65535 ≤ 1.0` 给出 `i ≤ 930`，输出不变；该上界只防御 `v > 1.0` 的不可达路径（原 1023 上界会读到表外）。
- `DVTRIM_KOBJ` 只影响 DEE 的四张固定表；offline 数据始终来自仓库 `cm29_data/`，从不取自 kernel-object dump。
- 运行要求：x86-64 AVX2/FMA、Python 3.10+、VapourSynth（R82 已验证）；NumPy 仅测试/参考脚本使用，运行时不需要。

## 5. 数据分发

- 65³ LUT（`cm29_data/offline_lut4.u16`）、PQ 表（`offline_pq.bin`）、矩阵（`offline_mats.bin`）与四张固定 CM 2.9 表采用同一分发口径（见 [NOTICE.md](../NOTICE.md)）：项目所有者已确认这些 offline 数据与四张固定表具有相同分发许可（与 1.0 两个 LUT 数据文件同口径），MIT License 不适用于这些数据。
- 再分发者仍需自行确认其使用、复制、转发或再分发权利；仓库、LICENSE、构建脚本和包均不额外授予任何数据权利。平台包仍要求 `--ack-data-rights` 与至少一个 `--third-party-license`；这些标志不构成授权。
- 源码包包含 offline 数据与 `tests/native/data/` 的小型 golden/RPU 文件；后者仅用于 CTest，不包含任何影片素材或 cm_offline 二进制。`experiments/v1_2/` 的历史实验材料不进入源码包（见 P1-B3d 报告）。

## 6. 测试与文档状态

- 1.1.0 的 `tests/native/test_api.py` 与 `tests/test_vs.py` 已更新为 1.2.1 用法：默认 cm_offline；DEE 官方 `colorpatches` MD5 通过 `engine="dee"` 保留；offline 路径使用确定性/结构检查并记录 DVTrim 自身的 offline MD5 回归值（`7b1d3e2b4b708c70c562c3716d582313`，**不是官方参考**）。
- `tests/native/test_fixed.py`、`tests/native/test_color.py` 与 `tests/reference/*` 仍是 DEE/1.1.0 参考脚本（legacy），保留不动；它们不随默认引擎切换而改变期望。`tests/reference/dee_renderer_cm29.py` 通过 `DVTRIM_KOBJ` 或同级 `dee_renderer_cm29/assets`（含 `DVTrim/dee_renderer_cm29/assets`）布局定位外部研究资产；没有资产时测试会明确跳过/失败，不报告通过。
- `tests/native/data/` 的 golden 与 4 个 RPU 由 P1-B3a 生成（`offline_frame_*` 由 P1-B3d 重新生成：`r07_10x6` 改为非中性 trim 以覆盖无 L5 的 R07），`SHA256SUMS` 由 CI 校验（CTest 直接读取这些文件）；这些文件不是影片级回归集。
- CTest：完整构建 12 项（`test_tables`、`test_cache`、`test_rpu`、`test_offline_params`、`test_offline_core`、`test_offline_meta`、`test_offline_rpu`、`test_offline_frame`、`test_offline_avx2`、`test_avx2`、`test_frame`、`test_offline_api`）；`DVTRIM_CORE_TESTS_ONLY=ON` 9 项（不含 `test_avx2`/`test_frame`/`test_offline_api`，不生成 DEE 四表、不构建生产库，但 offline 数据与离线测试仍构建）。
- Python 集成测试（`test_api.py`、`test_vs.py`）的内置冒烟用例只使用仓库 RPU 与合成素材，无需外部研究资产；依赖外部资产的完整验收用例在缺少目录时逐个 SKIP，并分别报告 passed/skipped/failed，只选中跳过用例时以 77 退出，不报告通过。CI 运行内置用例，外部资产用例跳过。
- **R04/R05 外部参考缺失**：本环境没有 R04/R05 参考目录，`test_rpu` 中相关用例 SKIP（124 checks，而 `V1_1_VALIDATION.md` 记录为 141）；这不是 1.2.1 回归，属 legacy 覆盖缺口。
- GitHub Actions 的 Windows 作业与 `DVTRIM_CORE_TESTS_ONLY` 步骤已写入工作流，但本机无法实际触发/验证 Windows 运行；本机已复现 Linux 完整 12/12、core-only 9/9、官方构建脚本与源码包校验。P1-B3d 修复后的复跑结果（12/12、9/9、43 case × 2 内核 0 LSB、Python/DEE 测试、源码包 `--inspect`）记录在 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`（不进入源码包）。

## 7. 未确认风险

- **[尚未确认] `tone_ipt` 的 `den = fma(x, c3, 1)` 零分母**：异常 L1 下 `c3 < -1` 常见，`1 + c3·x` 在 x ∈ (0, 1] 上会过零。精确 `den == 0` 需要 f32(c3) 为负的 2 的幂且 x 命中其倒数；30 万组随机 L1 未找到。若发生会得到 NaN/inf → 色度/坐标 NaN → LUT 索引转换（`static_cast<int>(NaN)` / `cvttps2dq`）为未定义行为，可能越界访问 LUT；标量与 AVX2 同形。JIT 参考同形，加保护会偏离参考；如需可后续决策。详见 [P1_b3_review.md](v1_2/P1_b3_review.md) §4.4/§8（U-1）。
