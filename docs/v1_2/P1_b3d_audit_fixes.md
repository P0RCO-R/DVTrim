> **仓库记录说明**：本文件是 P1-B3d 的仓库内记录。完整报告、结果、脚本与 `SHA256SUMS` 在 `experiments/v1_2/p1_b3d/`（`REPORT_p1_b3d.md`、`results_p1_b3d.json`、`results_e2e_rgb16.json`、`scripts/`）；日志、构建目录与源码包 zip 留在 `work/v1_2/p1_b3d/`（与 P1-B3a/b/c 相同，`*.log` 不随提交）。P1-B3d 由子智能体 `p1-b3d-fixes` 实施，lead 审查后提交。
>
> 结论：P1-B3 审计的 M-1、m-1…m-8、n-1、n-2，lead 新发现的 R07/`has_l5 == false` 不一致，U-1 风险记录与文档收尾均已处理。Windows 修复未实机验证（按机制修复）；U-1 仍为 `[尚未确认]`。最终验收数字记录在 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`（不进入源码包，避免归档哈希自引用）。

# DVTrim 1.2.0 P1-B3d：审计修复与收尾

- 日期：2026-12-23
- 基线：HEAD `5f66de3`（`docs(1.2.0): independent audit...`），分支 `v1.2.0`（未 push）；1.1.0 = tag `v1.1.0`
- 范围：`src/`、`tests/`、`CMakeLists.txt`、`docs/`、`README*`、`CHANGELOG.md`、`.gitignore`；未 commit/push
- 材料：`experiments/v1_2/p1_b3d/`（报告、结果、脚本、日志、SHA256SUMS）；`work/v1_2/p1_b3d/`（构建、e2e、源码包）

## 1. 修复清单

| 项 | 状态 | 摘要 |
|---|---|---|
| A R07/无 L5（正确性） | 已修复 | `compute_l5_geometry` 对 `has_l5 == false` 也应用 R07（R=0）；golden 重新生成；新增 RGB16/YUV 断言 |
| B M-1 Windows `test_offline_api` DLL | 已修复（未实机） | `if(WIN32)` POST_BUILD 拷贝 `dvtrim.dll` 到测试可执行文件目录 |
| C n-1 `decode_pq_A` LUT0 上界 | 已修复 | 标量与 AVX2 的 clamp 由 1023 改为 930（可达域不变） |
| D m-1…m-8、n-2、U-1、时间戳、计划头 | 已修复 | README/ALGORITHM/BUILD/ISSUES/PLAN/finalize/CHANGELOG 等 |
| m-6 历史实验材料 | 记录，不删除 | 源码包已排除；后续可清理 |
| U-1 `den == 0` | `[尚未确认]` | 写入 `docs/V1_2_ISSUES.md` §7；未加保护（JIT 参考同形） |

## 2. A：R07 与 `has_l5 == false`

- **问题**：1.1.0 `cm29_frame.cpp` 的 R07 右缘规则无条件应用（无 L5 时 `R = 0`），`tests/reference/test_l5.py` 也断言无 L5 在宽度 130/132/134/136 上 bypass 尾部；offline 的 `compute_l5_geometry` 原先在 `!frame.has_l5` 时直接返回，跳过了 R07。
- **修复**：`src/cm_offline_frame.cpp` 只在 `frame.has_l5` 时读取并校验 L5 偏移；R07 对 `width >= 8` 始终应用（无 L5 时 `R = 0`），与 1.1.0 逐条一致。`src/cm_offline_frame.hpp` 注释同步（无 L5 时忽略偏移但仍应用 R07；全零 L5 与无 L5 在 cm_offline 下等价；RGB16 验收集 64×64，`pad = 0`，R07 不影响）。
- **Golden**：`tests/native/data/offline_frame_r07_10x6_out.bin` 重新生成。P1-B3a 的 `r07_10x6` 使用中性 trim，full 与 bypass 参数相同，旧 golden 对 R07 不敏感；P1-B3d 将该 case 改为 `LIFT_GAMMA_TRIM`（`offline_frame_golden.h` 的 trim 字段更新），现在最后 6 列（`pad = 6`）确实 bypass。新生成器：`work/v1_2/p1_b3d/scripts/gen_offline_frame_golden.py`（取代 B3a 生成器的 R07/no-L5 逻辑），并提交到 `experiments/v1_2/p1_b3d/scripts/`。`tests/native/data/SHA256SUMS` 已更新（`offline_frame_golden.h`、`offline_frame_r07_10x6_out.bin` 两项）。
- **测试**：`tests/native/test_offline_frame.cpp` 新增：
  1. `has_l5 == false`、width 12 → 最后 4 列 bypass（`pad = 4`）；
  2. `has_l5 == false`、width 10 → 最后 6 列 bypass（`pad = 6`）；
  3. 全零 L5 与无 L5 在 width 12 上输出相同（RGB16 与 YUV、default 与 scalar）；
  4. `has_l5 == false` 忽略非零 L5 字段但仍应用 R07（与非零字段的 `has_l5 == true` 不同，与 plain 相同）。
- **影响**：RGB16 验收（P0-6，64×64，`pad = 0`）不变：43 accept × 2 内核仍 0 LSB（`experiments/v1_2/p1_b3d/results_e2e_rgb16.json`）。YUV 路径的 `r07_10x6` golden 与 `test_offline_avx2` 随机 L5 帧通过。

## 3. B：M-1 Windows `test_offline_api` 找不到 DLL

- **方案**：`CMakeLists.txt` 在 `if(WIN32)` 下为 `test_offline_api` 增加 `POST_BUILD` 自定义命令，用 `$<TARGET_FILE:dvtrim>` 与 `$<TARGET_FILE_DIR:test_offline_api>` 把 `dvtrim.dll` 复制到测试可执行文件目录（支持多配置生成器）。`dvtrim_render_rgb16` 链接离线对象库、其它原生测试不依赖共享库；`test_api.py`/`test_vs.py` 手工传 `--lib`，不受影响。
- **验证**：Linux 完整构建/CTest 12/12 不变；`if(WIN32)` 分支在 Linux 不执行。未在 Windows/MSVC 实机验证（本机无 Windows 工具链），属按 CMake 机制修复。`docs/V1_2_ISSUES.md` §4 已注明 Windows 未实机验证。

## 4. C：n-1 `decode_pq_A` 的 LUT0 索引上界

- `kPqLut0` 有 932 项；可达域 `rgb16/65535 <= 1.0` 给出 `idx <= 930.909`、`i <= 930`、`i + 1 <= 931`。原 clamp 1023 在 `v > 1.0`（公共 API 不可达）时会读 `lut0[932..1024]`。
- 修复：标量（`src/cm_offline_kernels.cpp`）与 AVX2（`src/cm_offline_avx2.cpp`）均把上界改为 930，并加注释说明可达域不变、仅防御 `v > 1.0`（含 `v > 1.1 → idx = 1024`）路径。
- 验证：`test_offline_core`、`test_offline_avx2`（16,099,583 samples/pixels）、RGB16 验收与 YUV golden 全部 0 ULP/0 LSB；反汇编仍为标量 45 条 / AVX2 231 条 `vfmadd*`，AVX2 0 条 F16C。文档 `docs/ALGORITHM.md` 已说明 `[0, 930]` 上界。

## 5. D：文档一致性

- **m-1**：`README.md`/`README.zh-CN.md` 改为：`DVTrim`（Python，内部 `dvt_create_ex`，aggregate）经 `warnings.warn` 发元数据 warning；C `dvt_create()` 旧回调只发 SHORT_RPU。
- **m-2**：`docs/V1_2_PLAN.md` §19 与 `docs/v1_2/P1_b3c_finalize.md` 不再写会随编辑变化的归档数字；改为“`--inspect` 通过；最终 HEAD 实测值见 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`（不进入源码包）”。`experiments/v1_2/p1_b3c/REPORT_p1_b3c.md` 作为历史快照未改。
- **m-3**：README×2 与 `docs/ALGORITHM.md` 把“零边距 ≠ 删除 L5 / 正 Offset 行为”限定为 DEE legacy，并说明 cm_offline 无 L5 相关 trim 夹取、全零 L5 与无 L5 等价（仅 R07 一致地应用）。
- **m-4**：`docs/ALGORITHM.md`、`docs/BUILD.md`、`docs/V1_2_ISSUES.md` 明确：offline AVX2 TU 编译带 `-mf16c` 但反汇编 0 条 F16C；运行要求 AVX2+FMA；1.1.0 DEE `color_row_avx2` 有 CPUID（AVX2+FMA+F16C）/标量回退，但 cm29 标量 TU 仍含 AVX2 指令，不构成非 AVX2 路径。本次复测：offline AVX2 0 F16C / 231 `vfmadd*` / 0 近似指令；DEE AVX2 6 条 F16C。
- **m-5**：`NOTICE.md` 与 `docs/V1_2_ISSUES.md` 统一为：项目所有者已确认 offline 数据与四张固定表采用相同分发口径；MIT 不适用；再分发者仍需自行确认权利；`--ack-data-rights`/`--third-party-license` 不构成授权。删除 ISSUES 中“最终分发授权仍需项目所有者确认”的矛盾表述；`docs/ALGORITHM.md` 与 `P1_b3c_finalize.md` 的同类措辞同步。
- **m-6**：不删除 `experiments/v1_2` 的历史证据；在 `docs/V1_2_ISSUES.md` 与报告中记录“实验材料不进入源码包，后续可清理”。
- **m-7**：`docs/V1_2_ISSUES.md` §3 记录：非法 L1、`source_min >= source_max`、奇异 base-curve、trim/ms 范围等在 create 时报 `DVT_E_RPU`（消息含 `frame N:`），与 1.1.0 在 render 时报错不同；这是 clip 创建后只读/可并发的设计取舍。
- **m-8**：`docs/V1_2_ISSUES.md` §6 记录本环境缺 R04/R05 外部参考目录，`test_rpu` 相关用例 SKIP（124 checks vs 文档 141），非 1.2.0 回归。
- **U-1**：`docs/V1_2_ISSUES.md` §7 新增 `[尚未确认]` 风险（`tone_ipt` 的 `den = fma(x, c3, 1)` 零分母；30 万随机 L1 未找到；JIT 参考同形；加保护会偏离参考）。
- **n-2**：`.gitignore` 首行注释改为 1.2.0，并补充 offline 数据说明。
- **时间戳/计划头**：`P1_b3c_finalize.md` 与 `docs/V1_2_PLAN.md` §19 的 lead 复核时间由 22:50 改为 22:40；`docs/V1_2_PLAN.md` 顶部状态更新为 1.2.0 已实现/测试/文档/本地提交（未 push），并指向 §20。
- **§20**：`docs/V1_2_PLAN.md` 新增 P1-B3 独立审计与 P1-B3d 修复摘要。
- **实验索引**：`docs/v1_2/experiments/README.md` 增加 P1-B3d 行，并把 P1-B3-review 行链接到本文件。
- **CHANGELOG**：1.2.0 增加 R07/无 L5 与 P1-B3d 审计跟进条目。

## 6. 验证摘要

| 项目 | 结果 |
|---|---|
| 全新完整构建 + CTest | **12/12**，0 编译告警（`logs/ctest_full.log`） |
| 全新 core-only 构建 + CTest | **9/9**，0 编译告警（`logs/ctest_core.log`） |
| RGB16 验收（P0-6，最新构建） | **43 accept × 2 内核 = 86 次 / 385,024 px，bad=0 maxdiff=0**；26 unknown_target 按决策 C 排除；YUV 结构检查 ok |
| `test_offline_frame` | 通过；新增 no-L5 R07、全零 L5 等价、忽略非零字段断言 |
| `test_offline_avx2` | 通过（16,099,583 samples/pixels，0 LSB） |
| `test_rpu`（有 assets） | 124 checks，0 failures；R04/R05 SKIP |
| `test_api.py` / `test_vs.py` | **13/0** / **12/0** |
| `test_fixed.py` / `test_l5.py`（DEE legacy） | 11 tests OK / 全 PASS（DEE 侧无改动） |
| 源码包 | `--inspect` OK；`SHA256SUMS` 26/26；最终文件数/大小/sha256 见 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md` |
| 文档链接 / CI YAML | 0 失效 / 可解析 |

## 7. 未完成 / 风险

- Windows CI 与 MSVC/MinGW 构建仍未实机验证（M-1 按机制修复）。
- U-1 `den == 0` 仍未确认，未加保护。
- 本环境缺 R04/R05 参考目录，`test_rpu` 为 124 checks（legacy 覆盖缺口）。
- `experiments/v1_2` 历史实验材料约 22.5 MB 未清理（源码包已排除）。
- 性能数字未由 P1-B3d 复测。
- 源码包哈希不写入本文件/归档文档（会因编辑变化）；以 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md` 的实测为准。
