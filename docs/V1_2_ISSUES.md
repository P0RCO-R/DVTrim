# DVTrim 1.2.0 已知限制、非声明与未确认项

本文列出 1.2.0（默认 cm_offline 引擎 + DEE legacy）在交付时仍未覆盖或明确不作声明的范围。1.1.0 DEE 的历史限制见 [V1_1_ISSUES.md](V1_1_ISSUES.md)；验收口径与证据见 [V1_2_PLAN.md](V1_2_PLAN.md) §16–§19 和 [docs/v1_2/](v1_2/)。

## 1. 有意偏差（不在 0-LSB 验收内）

- **非标准 L2 target**（T16/T42/T37/38 等，target_max_pq 1787/2112/3388 等）：cm_offline 官方可能使用或插值这些 L2；DVTrim 1.2.0 按决策 C 只认 `{2081, 2851, 3079}`，其它 target 不用于 trim，并在**任何**非白名单 L2 出现时发 `DVT_WARN_L2_UNKNOWN_TARGET`（即使同帧有已知 target 胜出）。若该帧没有已知 L2，则使用中性 trim，且任何 L2 仍禁用该帧 L8。P0-6 的 26 个 `unknown_target` 用例按此排除，不参与 0-LSB 验收。
- **未知 L8 TID**（TID 16/27/37/42/48 等）：按最终决策 A，**L8 首块 TID 一律使用**（任意 TID 的 6 个 trim 均 1:1 生效），并额外发信息性 `DVT_WARN_L8_UNKNOWN_TID`；这与“未知即不可用”不同，是有意选择。TID 27/48 本身是标准 600/1000-nit 目标，仅告警措辞。
- **L8 多块顺序**：以 RPU 位流顺序（bridge v2 保持，不排序）为准；参考 XML 重建也必须保留该顺序。原始 XML 的 shot/frame 文档顺序不能用于判定。
- 上述差异只影响元数据选择与 warning，不影响解析/CRC/输入格式等关键错误的报错行为。

## 2. 输出与验收范围

- **RGB16 是 0-LSB 验收基准**：对 cm_offline 从 **RPU 重建参考 XML**（P0-6）得到的 RGB16 输出比较。P0-6 的 43 个可接受 case（P0-2 12 个 + P0-6 已知 TID/接受类 31 个）在 AVX2 与标量内核上均为 0 LSB。
- **YUV420 输出是 DVTrim 自身约定**：`RGB16 → 10-bit YUV 4:4:4 → 1.1.0 色度下采样 → <<6`。不声称与 cm_offline 的 YUV420 输出逐位一致；P0-5 已指出 cm_offline 的 YUV420 参考存在半幅/采样不明确问题。YUV 路径只做结构/一致性验证（低 6 位为 0、padding 不写、越界报错、AVX2 与标量逐样本一致、L5/R07 分段）。
- **没有 L5 夹具的 YUV 参考**：L5 只做结构、oracle（独立 Python 实现）与逐像素 full/bypass 对照；没有与外部 cm_offline 的 L5 YUV 参考对比。L5 几何、空有效区报错与 R07 右缘沿用 1.1.0；区外使用 neutral trim 但保留 base curve + 65³ LUT，这一点与 DEE 不同。
- **原始 XML 参考（P1-B1 / P0-3c）与 RPU 路径存在 1–6 LSB 差异**（neutral ramp 1、patcolors 6、satcolors 1、newcases 5、review 5；P0-2 规则 7 指出可达 107 LSB）。原因是原始 XML 的十进制元数据经 12-bit RPU 量化后不可精确恢复；这些文件不作为 0-LSB 验收。同样的输入已由 `test_offline_core` 的 code-derived metadata 覆盖。
- 非中性 L1 的 `sourceMid` 缺口是 **P0-2 继承项**（`sourceMid` 夹取公式已由 P0-2 review 闭合）；P0-6 的 `p02_other_*` 等非中性 L1 case 已 0 LSB 覆盖，但不构成对任意 L1/source 组合的泛化证明。
- 不声称与外部 cm_offline 二进制在任何输入上普遍逐位一致；`test_offline_*` 的黄金与 P0-6 验收集是当前声明的范围。

## 3. 引擎行为差异（1.2.0 vs 1.1.0）

- 默认 `dvt_create()` / `DVTrim()` 已切换到 cm_offline，输出可能与 1.1.0 DEE 不同。要复现 1.1.0 数学与元数据策略，请显式使用 `engine="dee"` / `DVT_ENGINE_DEE`。
- 1.1.0 的“重复 2081 报错”“整片无 2081 报错”“只认 2081、忽略 L8”在 cm_offline 引擎中按决策 C 取消/反转；DEE 引擎保留旧行为。
- **cm_offline 引擎不消费 RPU 的 `rgb_to_lms`**：输入 YUV→RGB 使用 RPU `ycc_to_rgb`，但 RGB→XYZ→Dolby LMS 使用 cm_offline 的固定 BT.2020/Dolby 矩阵。因此仅 `rgb_to_lms` 不同（例如 P3 primaries）而 L1/L2 相同的 RPU，在 cm_offline 下输出相同；DEE 下会不同。这是 cm_offline 的固定矩阵行为，不是缺陷，但选片/验收时需知悉。
- `dvt_create()` 的旧 `dvt_warning` 回调只接收短 RPU warning（1.1.0 文案）；元数据 warning 只通过 `dvt_create_ex` 的 `dvt_warning_fn2` 发送。`dvt_create_ex(engine=DEE)` 只发 `SHORT_RPU`。
- 警告的 per-frame 事件上限（65536）是内部常量，未进入 C ABI；超出时以 `DVT_WARN_TRUNCATED`（code 16）汇总。

## 4. 构建、平台与运行时

- **无 CPUID 运行时回退**：整个库按 `-mavx2`/`-mfma` 构建（与 1.1.0 一致；AVX2 offline TU 另用 `-mf16c` 并禁用 AVX-512）。`DVT_KERNEL_SCALAR` 是标量参考内核选择，不是非 AVX2 CPU 的可移植回退；标量 offline 也要求 FMA。
- **MSVC/MinGW 配置已更新但未在本机实机验证**：本机只有 Linux/GCC 16.2.1 工具链。CMake 已为 `cm_offline_avx2.cpp` 配置 `/arch:AVX2;/fp:precise`，标量 TU 为 `/arch:AVX2`；Windows 构建脚本/CI 配置需在 Windows 环境复核。
- **L5 分段与 1.1.0 整数色度上/下采样保持标量**；AVX2 只覆盖行内核。LUT 随机访问受缓存层级限制，1080p 全流程约 2.9× 加速（相对同为硬件 FMA 的标量实现）。
- `DVTRIM_KOBJ` 只影响 DEE 的四张固定表；offline 数据始终来自仓库 `cm29_data/`，从不取自 kernel-object dump。
- 运行要求：x86-64 AVX2/FMA（AVX2 TU 还需 F16C）、Python 3.10+、VapourSynth（R82 已验证）；NumPy 仅测试/参考脚本使用，运行时不需要。

## 5. 数据分发

- 65³ LUT（`cm29_data/offline_lut4.u16`）、PQ 表（`offline_pq.bin`）与矩阵（`offline_mats.bin`）已按四张固定 CM 2.9 表的同样口径写入 [NOTICE.md](../NOTICE.md)：项目所有者确认其具有与 1.0 两个 LUT 数据文件相同的分发许可，MIT License 不适用于这些数据。
- **最终分发授权仍需项目所有者确认**；仓库、LICENSE、构建脚本和包均不额外授予任何数据权利。平台包仍要求 `--ack-data-rights` 与至少一个 `--third-party-license`；这些标志不构成授权。
- 源码包包含 offline 数据与 `tests/native/data/` 的小型 golden/RPU 文件；后者仅用于 CTest，不包含任何影片素材或 cm_offline 二进制。

## 6. 测试与文档状态

- 1.1.0 的 `tests/native/test_api.py` 与 `tests/test_vs.py` 已更新为 1.2.0 用法：默认 cm_offline；DEE 官方 `colorpatches` MD5 通过 `engine="dee"` 保留；offline 路径使用确定性/结构检查并记录 DVTrim 自身的 offline MD5 回归值（`7b1d3e2b4b708c70c562c3716d582313`，**不是官方参考**）。
- `tests/native/test_fixed.py`、`tests/native/test_color.py` 与 `tests/reference/*` 仍是 DEE/1.1.0 参考脚本（legacy），保留不动；它们不随默认引擎切换而改变期望。`tests/reference/dee_renderer_cm29.py` 通过 `DVTRIM_KOBJ` 或同级 `dee_renderer_cm29/assets`（含 `DVTrim/dee_renderer_cm29/assets`）布局定位外部研究资产；没有资产时测试会明确跳过/失败，不报告通过。
- `tests/native/data/` 的 golden 与 4 个 RPU 由 P1-B3a 生成，`SHA256SUMS` 由 CI 校验（CTest 直接读取这些文件）；这些文件不是影片级回归集。
- CTest：完整构建 12 项（`test_tables`、`test_cache`、`test_rpu`、`test_offline_params`、`test_offline_core`、`test_offline_meta`、`test_offline_rpu`、`test_offline_frame`、`test_offline_avx2`、`test_avx2`、`test_frame`、`test_offline_api`）；`DVTRIM_CORE_TESTS_ONLY=ON` 9 项（不含 `test_avx2`/`test_frame`/`test_offline_api`，不生成 DEE 四表、不构建生产库，但 offline 数据与离线测试仍构建）。
- Python 集成测试（`test_api.py`、`test_vs.py`）依赖外部研究资产目录（`/mnt/data/DVTrim/dee_renderer_cm29/assets`，不随仓库分发）；没有该目录时测试以明确错误退出，不报告通过。CI 不运行这些外部资产测试。
- GitHub Actions 的 Windows 作业与 `DVTRIM_CORE_TESTS_ONLY` 步骤已写入工作流，但本机无法实际触发/验证 Windows 运行；本机已复现 Linux 完整 12/12、core-only 9/9、官方构建脚本与源码包校验。
