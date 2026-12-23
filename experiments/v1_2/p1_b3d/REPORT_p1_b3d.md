# DVTrim 1.2.0 P1-B3d：审计修复与收尾验证报告

- 角色：修复实现子智能体 `p1-b3d-fixes`（lead 审查后提交；本点未 commit/push）
- 日期：2026-12-23
- 仓库：`/mnt/data/DV/DVTrim`，分支 `v1.2.0`，基线 HEAD `5f66de3`（`docs(1.2.0): independent audit...`）；1.1.0 = tag `v1.1.0`；未 push
- 范围：`src/`、`tests/`、`CMakeLists.txt`、`docs/`、`README*`、`CHANGELOG.md`、`.gitignore`、`.github/workflows/ci.yml`（仅注释）；未改 `experiments/` 既有材料；未复制外部 assets
- 材料：`work/v1_2/p1_b3d/`（本报告、`results_p1_b3d.json`、`scripts/`、`logs/`、`build_full/`、`build_core/`、`e2e/`、`pkg/`）；仓库内记录 `docs/v1_2/P1_b3d_audit_fixes.md`；提交快照 `experiments/v1_2/p1_b3d/`
- 结论标签：`[实测]` = 本次实际运行；`[静态]` = 文件/链接/语法/反汇编检查；`[未验证]` = 本机无法执行

## 0. 结论速览

| 项目 | 结果 |
|---|---|
| A R07/`has_l5 == false`（正确性） | 已修复；golden 重新生成（`r07_10x6` 改非中性 trim）；新增 RGB16/YUV 断言；RGB16 验收不受影响 |
| B M-1 Windows `test_offline_api` DLL | 已按机制修复（`if(WIN32)` POST_BUILD 拷贝）；Linux 构建/测试不变；**未在 Windows 实机验证** |
| C n-1 `decode_pq_A` LUT0 上界 | 已修复：标量/AVX2 由 1023 改为 930；可达域不变；0 ULP/0 LSB 不变 |
| D 文档一致性（m-1…m-8、n-2、U-1、时间戳、计划头、§20、实验索引） | 已修复/记录；新增 `docs/v1_2/P1_b3d_audit_fixes.md` |
| 全新完整构建 + CTest | **12/12**（4.25 s，0 编译告警）`[实测]` |
| 全新 core-only 构建 + CTest | **9/9**（3.70 s，0 编译告警）`[实测]` |
| RGB16 验收（P0-6，最新构建） | **43 accept × 2 内核 = 86 次 / 385,024 px，bad=0 maxdiff=0**；26 unknown_target 按决策 C 排除；YUV 结构检查 ok `[实测]` |
| `test_offline_frame` / `test_offline_avx2` / `test_offline_core` | PASS / PASS（16,099,583 samples/pixels）/ PASS `[实测]` |
| `test_api.py` / `test_vs.py` / `test_fixed.py` / `test_l5.py` | **13/0** / **12/0** / 11 OK / 全 PASS（DEE legacy）`[实测]` |
| `test_rpu`（有 assets） | 124 checks，0 failures；R04/R05 SKIP `[实测]` |
| 源码包 | **136 文件 / 1,715,872 B / sha256 `c446ff42…6b84`**；`--inspect` OK；包内 `SHA256SUMS` 26/26 `[实测]` |
| 文档链接 / CI YAML | 101 条相对链接 0 失效 / 2 jobs 可解析 `[静态]` |
| 未完成/风险 | Windows 未实机；U-1 `den == 0` 未确认；R04/R05 缺失；m-6 历史材料未清理；性能未复测 |

## 1. A：R07 与 `has_l5 == false`（正确性问题）

### 1.1 问题

1.1.0 `src/cm29_frame.cpp:184-196` 的 R07 右缘规则**无条件**应用：`R = 0` 当无 L5，`right_eff = max(R, min(R + pad, 8))`（width ≥ 8，`pad = (-W) % 8`），`tests/reference/test_l5.py` 明确断言 no-L5（`l5=None`）在宽度 130/132/134/136 上也 bypass 尾部。offline 的 `compute_l5_geometry` 原在 `!frame.has_l5` 时直接返回，跳过 R07；因此无 L5 且宽度非 8 倍数时，1.2.0 的 YUV/RGB16 输出与“L5 几何/R07 沿用 1.1.0”的决策不一致。

### 1.2 修复

- `src/cm_offline_frame.cpp`：`compute_l5_geometry` 只在 `has_l5` 时读取/校验 L5 偏移；R07 对 `width >= 8` 始终应用（无 L5 时 `R = 0`），与 1.1.0 逐条一致。宽度的 `< 8` 保持原始 right offset。
- `src/cm_offline_frame.hpp`：注释说明 R07 无条件应用、无 L5 时忽略偏移但仍 bypass 尾部、全零 L5 与无 L5 在 cm_offline 下等价（DEE 的“无 L5 时正 Offset 夹取”不适用）、RGB16 验收集 64×64（`pad = 0`）不受影响。

### 1.3 Golden 重新生成（含一处必要的 case 元数据调整）

- 生成器：`work/v1_2/p1_b3d/scripts/gen_offline_frame_golden.py`（由 B3a 生成器复制并修改；**取代 B3a 生成器的 R07/no-L5 逻辑**）。`right_eff()` 始终应用 R07、无 L5 时 R=0；`render_oracle()` 不再在 `!has_l5` 时强制 full，而是统一按 top/bottom/left/right_eff 分段。
- **重要发现**：P1-B3a 的 `r07_10x6` 使用 `NEUTRAL_TRIM`，此时 full 与 bypass 的 CM29Params 完全相同（slope=1, offset=0, power=1, chroma=0, edge=1），旧 golden 对 R07 完全不敏感。若只按原元数据重新生成，`offline_frame_r07_10x6_out.bin` 不会变化，仍无法检测本 bug。
- 因此把 `r07_10x6` 的 trim 改为 `LIFT_GAMMA_TRIM`（`offline_frame_golden.h` 的 trim 字段由 2048×6 改为 `1229,2048,1365,2048,2048,2048`），使最后 6 列 bypass 在 golden 中可观测。其余 3 个 case 元数据不变；输入文件不变。
- 更新文件：
  - `tests/native/data/offline_frame_golden.h`：`c714953a…` → `9f81bfcb1bb7094c79098d14c7abd92089da438b60ea8060cfdc0b1d1dc00f74`
  - `tests/native/data/offline_frame_r07_10x6_out.bin`：`e25bad29…` → `8b0e9d186c7e422143216953a03d7b5b3396975ff3ce06fb0602a596319ce29c`
  - `tests/native/data/SHA256SUMS`：以上两项；`sha256sum -c` 26/26 通过
  - `tests/native/data/README.md`：注明 P1-B3d 重新生成与 `r07_10x6` 的非中性 trim
- 验证（`scripts/verify_r07_golden.py`，`logs/verify_r07_golden.log`）`[实测]`：
  - 新 golden == R07 oracle（Y 列 0..3 full、4..9 bypass）：PASS
  - 新 golden != no-R07 oracle；Y 差异列恰为 `[4,5,6,7,8,9]`；Y/U/V 差异样本 `[36,13,10]`
  - 旧 golden == neutral oracle（full == bypass）：PASS（证明旧 golden 对 R07 不敏感）
  - 旧 vs 新 golden 差异 46 个样本

### 1.4 新增测试（`tests/native/test_offline_frame.cpp`）

1. `has_l5 == false`、width 12 → 最后 4 列 bypass（`pad = 4`）；期望由 `rgb16_core_row` 的 full/bypass 行独立构造。
2. `has_l5 == false`、width 10 → 最后 6 列 bypass（`pad = 6`）。
3. `has_l5 == true` 全零 L5 与 `has_l5 == false` 在 width 12 输出相同（RGB16 与 YUV，default 与 scalar）。
4. `has_l5 == false` 忽略非零 L5 字段但仍应用 R07（width 12；与 plain 相同、与非零字段的 `has_l5 == true` 不同）。
5. 额外：YUV 路径 width 12 的“全零 L5 == 无 L5”“无 L5 忽略字段”“非零 L5 不同”在 default/scalar 两种内核下均断言。

### 1.5 影响与验证

- RGB16 验收（P0-6，64×64，`pad = 0`）**不变**：43 accept × 2 内核，86 次 / 385,024 px，bad=0 maxdiff=0（`results_e2e_rgb16.json`）。
- YUV：`r07_10x6` golden 在 default/scalar 两种内核下 0 LSB；`test_offline_avx2` 的 160 随机 YUV 帧 / 216 随机 RGB16 帧（含随机 L5 与宽度）标量==AVX2，0 LSB。
- 1.1.0 DEE legacy 的 `tests/reference/test_l5.py` 仍全 PASS（含 “R07 tail widths 130/132/134/136, R=0/1/3/7/8/12, narrow and no-L5 neutral”）；DEE 侧无改动（见 §5.3）。

## 2. B：M-1 Windows `test_offline_api` 找不到 `dvtrim.dll`

- **位置/机制**：`CMakeLists.txt` 中 `dvtrim` 的 `RUNTIME_OUTPUT_DIRECTORY = ${DVTRIM_OUTPUT_DIR}`，而 `test_offline_api.exe` 在构建树；Windows 无 build-tree RPATH，DLL 搜索路径不含 `DVTRIM_OUTPUT_DIR`，CTest 会以 `0xc0000135` 启动失败。`dvtrim_render_rgb16` 链接离线对象库；其余原生测试不依赖共享库；`test_api.py`/`test_vs.py` 手工传 `--lib`。
- **修复**：`CMakeLists.txt` 在 `if(WIN32)` 下为 `test_offline_api` 增加：
  ```cmake
  add_custom_command(TARGET test_offline_api POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different
            "$<TARGET_FILE:dvtrim>"
            "$<TARGET_FILE_DIR:test_offline_api>"
    COMMENT "Copying dvtrim DLL next to test_offline_api"
    VERBATIM)
  ```
  生成器表达式兼容单/多配置生成器；Linux/macOS 分支不注册该命令，构建树 RPATH 行为不变。
- **验证**：
  - Linux 完整构建 CTest 12/12、core-only 9/9 不变；`test_offline_api` 在 Linux 通过。
  - 用最小 CMake 工程在 Linux 上执行同一条 POST_BUILD 命令（无条件，仅验证生成器表达式/拷贝命令）：构建成功，`$<TARGET_FILE:dvtrim>` 被复制到 `$<TARGET_FILE_DIR:test_offline_api>`（`logs/cmake_postbuild_check.log`）。
  - **未在 Windows/MSVC 实机验证**（本机无 Windows 工具链）；属按 CMake 机制修复。`docs/V1_2_ISSUES.md` §4 保留“Windows 未实机验证”声明。

## 3. C：n-1 `decode_pq_A` 的 LUT0 索引上界（防御性）

- `kPqLut0` 有 932 项；公共 API 下 `rgb16/65535 ≤ 1.0`，`idx = v·930.909`，`i = trunc(idx) ≤ 930`，`i+1 ≤ 931`，可达域不变。原 clamp 1023 在 `v > 1.0`（公共 API 不可达）时读 `lut0[932..1024]`。
- 修复：`src/cm_offline_kernels.cpp` 与 `src/cm_offline_avx2.cpp` 均改为 `[0, 930]`，并加注释说明可达域不变、仅防御 `v > 1.0`（含 `v > 1.1 → idx = 1024`）路径。
- 验证 `[实测]`：`test_offline_core` PASS、`test_offline_avx2` PASS（16,099,583 samples/pixels）、RGB16 验收与 YUV golden 0 ULP/0 LSB；反汇编仍为标量 45 条 / AVX2 231 条 `vfmadd*`，AVX2 0 条 F16C。
- 文档：`docs/ALGORITHM.md` 写入 `[0, 930]` 上界与可达域；`docs/V1_2_ISSUES.md` §4 记录“防御性上界，可达域无变化”。

## 4. D：文档一致性

| 项 | 处理 |
|---|---|
| m-1 | `README.md` / `README.zh-CN.md`：`DVTrim`（Python，内部 `dvt_create_ex`，aggregate）经 `warnings.warn` 发元数据 warning；C `dvt_create()` 旧回调只发 SHORT_RPU。 |
| m-2 | `docs/V1_2_PLAN.md` §19 与 `docs/v1_2/P1_b3c_finalize.md` 改为不随文档编辑变化的描述（`--inspect` OK；最终 HEAD 实测值见 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`，不进入源码包）；`experiments/v1_2/p1_b3c/REPORT_p1_b3c.md` 作为历史快照未改。 |
| m-3 | README×2 / `docs/ALGORITHM.md`：零边距 caveat 限定 DEE legacy；cm_offline 无 L5 相关 trim 夹取、全零 L5 与无 L5 等价；ALGORITHM 补 P0-6 `rv_l2_lift04_l5` 与 `nol5` 同参考 0 LSB 的证据。 |
| m-4 | `docs/ALGORITHM.md`、`docs/BUILD.md`、`docs/V1_2_ISSUES.md`：offline AVX2 TU 编译带 `-mf16c` 但反汇编 0 条 F16C；运行要求 AVX2+FMA；1.1.0 DEE `color_row_avx2` 有 CPUID（AVX2+FMA+F16C）/标量回退，但 cm29 标量 TU 仍含 AVX2 指令，不构成非 AVX2 路径。`.github/workflows/ci.yml` 顶部注释同步（不进入源码包）。 |
| m-5 | `NOTICE.md` 与 `docs/V1_2_ISSUES.md` 统一：项目所有者已确认 offline 数据与四张固定表采用相同分发口径；MIT 不适用；再分发者仍需自行确认权利；`--ack-data-rights`/`--third-party-license` 不构成授权。删除 ISSUES 的“最终分发授权仍需项目所有者确认”矛盾表述；`docs/ALGORITHM.md`、`P1_b3c_finalize.md` 的同类措辞同步。 |
| m-6 | 不删除 `experiments/v1_2` 历史证据（22.5 MB）；ISSUES 与报告注明其不进入源码包、后续可清理。 |
| m-7 | `docs/V1_2_ISSUES.md` §3：非法 L1、`source_min >= source_max`、奇异 base-curve、trim/ms 范围等在 create 时报 `DVT_E_RPU`（消息含 `frame N:`），与 1.1.0 在 render 时报错不同；clip 创建后只读/可并发的设计取舍。 |
| m-8 | `docs/V1_2_ISSUES.md` §6：本环境缺 R04/R05 参考目录，`test_rpu` 相关用例 SKIP（124 checks vs 文档 141），非 1.2.0 回归。 |
| U-1 | `docs/V1_2_ISSUES.md` §7 新增 `[尚未确认]` 风险：`tone_ipt` 的 `den = fma(x, c3, 1)` 无零分母保护；30 万随机 L1 未找到精确 0；JIT 参考同形；加保护会偏离参考。 |
| n-2 | `.gitignore` 首行注释改为 1.2.0，并补充 offline 数据说明。 |
| 时间戳/计划头 | `P1_b3c_finalize.md` 与 `V1_2_PLAN.md` §19 的 lead 复核 22:50 → 22:40；`V1_2_PLAN.md` 顶部状态更新为 1.2.0 已实现/测试/文档/本地提交（未 push），指向 §20。 |
| §20 | `docs/V1_2_PLAN.md` 新增“P1-B3 独立审计与 P1-B3d 修复”。 |
| 实验索引 | `docs/v1_2/experiments/README.md` 增加 P1-B3d 行；P1-B3-review 行链接到修复记录；P1-B3c 行注明“P1-B3c 时点 133 文件”。 |
| 仓库记录 | 新增 `docs/v1_2/P1_b3d_audit_fixes.md`（审计报告顶部引用的文件，避免悬空引用；含逐项状态与验证摘要）。 |
| CHANGELOG | 1.2.0 增加 R07/无 L5 与 P1-B3d 审计跟进条目。 |

## 5. 验证记录

### 5.1 构建与 CTest `[实测]`

```sh
cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3d/build_full -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON \
      -DDVTRIM_DATA_DIR=/mnt/data/DV/DVTrim/cm29_data
cmake --build work/v1_2/p1_b3d/build_full -j 8
ctest --test-dir work/v1_2/p1_b3d/build_full --output-on-failure
# -> 12/12, 4.25 s, 0 compiler warnings

cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3d/build_core -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON \
      -DDVTRIM_DATA_DIR=/mnt/data/DV/DVTrim/cm29_data
cmake --build work/v1_2/p1_b3d/build_core -j 8
ctest --test-dir work/v1_2/p1_b3d/build_core --output-on-failure
# -> 9/9, 3.70 s, 0 compiler warnings
```

日志：`logs/configure_full.log`、`build_full.log`、`ctest_full.log`、`configure_core.log`、`build_core.log`、`ctest_core.log`。

最终复跑（文档/打包完成后，构建未变）：完整 **12/12**（4.57 s）、core-only **9/9**（3.30 s），见 `logs/ctest_full_final.log`、`logs/ctest_core_final.log`。

### 5.2 RGB16 验收 `[实测]`

```sh
cd /mnt/data/DV && python3 -B work/v1_2/p1_b3d/scripts/e2e_rgb16.py
```

- 结果：`results_e2e_rgb16.json`；日志 `logs/e2e_rgb16.log`。
- 43 accept case（P0-6 31 + P0-2 12）× 2 内核（default AVX2 / scalar）= 86 次；每内核 192,512 px；总 385,024 px；**bad=0、maxdiff=0**；26 个 unknown_target 按决策 C 排除（`skipped=26`）；YUV 结构检查 `ok=true`（版本 1.2.0、low-6=0、padding 不写、default==scalar、越界返回 3）。
- 脚本为 P1-B3c 版复制到 `work/v1_2/p1_b3d/scripts/e2e_rgb16.py`，仅改构建/工作/输出路径。

### 5.3 YUV / L5 / DEE legacy `[实测]`

- `build_full/test_offline_frame`：4 个 golden case × 2 内核，0 LSB；新增 no-L5 R07/全零 L5 断言通过（`logs/test_offline_frame.log`）。
- `build_full/test_offline_avx2`：PASS（16,099,583 compared samples/pixels；含随机 L5 与宽度；`logs/test_offline_avx2.log`）。
- `build_full/test_offline_core`：PASS。
- `DVTRIM_FIXED_OBJ=build_full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o python3 -B tests/reference/test_l5.py`：全 PASS（`logs/test_l5.log`），包含 no-L5 neutral 的 R07 宽度 130/132/134/136 断言。
- DEE 源文件未改：`git diff v1.1.0 -- src/cm29_{frame,color,cache,avx2,tables,rpu}.* src/cm29_types.hpp src/cm29_fixed.hpp` 为空（`logs/dee_unchanged.log`）；四张固定表 sha256 与审计记录一致（`f22122d0…` / `ee56a2ef…` / `8c5c8be6…` / `3aac1bc9…`）。
- `DVTRIM_RPU_ASSETS_DIR=… build_full/test_rpu`：124 checks、0 failures；R04/R05 SKIP（`logs/test_rpu_assets.log`）。
- `tests/native/test_color.py <fixed_obj> --kobj …`：11 cases、0 failures（`logs/test_color.log`）。

### 5.4 Python 集成 `[实测]`

```sh
python3 -B tests/native/test_api.py --lib work/v1_2/p1_b3d/build_full/runtime/libdvtrim.so \
    --assets /mnt/data/DVTrim/dee_renderer_cm29/assets   # 13 passed, 0 failed
python3 -B tests/test_vs.py --lib work/v1_2/p1_b3d/build_full/runtime/libdvtrim.so \
    --assets /mnt/data/DVTrim/dee_renderer_cm29/assets   # 12 passed, 0 failed
python3 -B tests/native/test_fixed.py                    # Ran 11 tests, OK
```

日志：`logs/test_api.log`、`test_vs.log`、`test_fixed.log`。

### 5.5 反汇编 / 静态检查 `[实测]`

- offline AVX2 TU：F16C 0 条、`vfmadd*` 231 条、近似指令 0 条；offline 标量 TU：`vfmadd*` 45 条、`fmaf` 调用 0 条；DEE AVX2 TU：F16C 6 条（`logs/disasm.log`）。与审计记录一致。
- 文档链接：39 个 Markdown 文件、101 条相对链接、0 失效（`logs/check_links.log`）。
- CI YAML：2 jobs（native-tests 14 steps、source-package 6 steps），`yaml.safe_load` 通过（`logs/ci_yaml.log`）。

### 5.6 打包 `[实测]`

```sh
python3 -B scripts/package.py --platform source --out work/v1_2/p1_b3d/pkg
python3 -B scripts/package.py --inspect work/v1_2/p1_b3d/pkg/DVTrim-1.2.0-source.zip
python3 -B scripts/package.py --out work/v1_2/p1_b3d/pkg --checksums
```

- 最终工作区：**136 文件 / 1,715,872 B / sha256 `c446ff4251a1205908a1d9b531f48ad7bff141952654a08655d65fa24d5e6b84`**；`--inspect` → `OK (source 1.2.0, 136 files)`。
- 包内 29 个数据/二进制（4 固定表 + 3 offline + 22 golden/RPU）；无 `.github`、无 `experiments`、无 `work/`、无 `.so/.o`。
- 解包后 `tests/native/data/SHA256SUMS`：26/26 通过（`logs/package_sha256sums_check.log`）。
- 新增 `docs/v1_2/P1_b3d_audit_fixes.md` 已自动纳入（`_v12_docs()`）；`--inspect` 通过。

### 5.7 `git diff --stat` `[静态]`

```
.github/workflows/ci.yml                         |  13 +--
 .gitignore                                       |   5 +-
 CHANGELOG.md                                     |   2 +
 CMakeLists.txt                                   |  13 +++
 README.md                                        |   4 +-
 README.zh-CN.md                                  |   4 +-
 docs/ALGORITHM.md                                |  35 ++++++--
 docs/BUILD.md                                    |  12 ++-
 docs/V1_2_ISSUES.md                              |  25 ++++--
 docs/V1_2_PLAN.md                                |  18 +++-
 docs/v1_2/P1_b3c_finalize.md                     |  14 +--
 docs/v1_2/experiments/README.md                  |   5 +-
 src/cm_offline_avx2.cpp                          |   8 +-
 src/cm_offline_frame.cpp                         |  30 ++++---
 src/cm_offline_frame.hpp                         |   9 +-
 src/cm_offline_kernels.cpp                       |   8 +-
 tests/native/data/README.md                      |  10 ++-
 tests/native/data/SHA256SUMS                     |   4 +-
 tests/native/data/offline_frame_golden.h         |   4 +-
 tests/native/data/offline_frame_r07_10x6_out.bin | Bin 180 -> 180 bytes
 tests/native/test_offline_frame.cpp              | 110 +++++++++++++++++++++--
 21 files changed, 252 insertions(+), 81 deletions(-)
```

未跟踪（lead 提交时加入）：`docs/v1_2/P1_b3d_audit_fixes.md`、`experiments/v1_2/p1_b3d/`。`git status` 见 `results_p1_b3d.json` / `logs/git_diff_stat.log`。

## 6. 最终包数字与历史链

| 树 | 文件数 | 大小 (B) | sha256 |
|---|---|---|---|
| `a6a6d11`（审计对象；P1-B3c 提交） | 134 | 1,686,233 | `5a7c1142cfabaf25f55a60acb8b3550e7b19d141b74ffc8247e3f915230eabe4` |
| `5f66de3`（审计报告提交，P1-B3d 基线） | 135 | 1,704,595 | `5e87e1ec2fd35ba91a15a65b1b658b0db4bf5a566411e2984661fac2c8721e71` |
| P1-B3d 工作区（本报告；lead 修正 §20 措辞后重打包） | **136** | **1,715,872** | **`c446ff4251a1205908a1d9b531f48ad7bff141952654a08655d65fa24d5e6b84`** |

说明：审计报告记录的“HEAD 134 文件 / 1,686,233 B / `5a7c1142…`”实际对应审计目标 `a6a6d11`；审计报告自身在 `5f66de3` 提交后，`docs/v1_2/P1_b3_review.md` 进入源码包（+1 → 135）；P1-B3d 新增 `docs/v1_2/P1_b3d_audit_fixes.md`（+1 → 136）。三棵树均已用 `git archive` 导出后运行 `scripts/package.py` 复测（`logs/package_a6a6d11.log`、`package_5f66de3.log`、`package_hashes.log`）。

**归档文档（`docs/`、`README*`）不写入最终包哈希**，以免文档编辑改变包内容形成自引用；最终值只记录在本报告与 `results_p1_b3d.json`（均在 `experiments/`，不进入源码包）。

注意：若 lead 在提交前再编辑会进入源码包的文档（`docs/`、`README*`、`CHANGELOG.md` 等），需重新运行 `scripts/package.py` 并更新本报告与 `results_p1_b3d.json` 的最终数字；本报告与结果在 `experiments/`，不进入源码包。

## 7. 未完成 / 风险

1. **Windows 未实机验证**：M-1 按 CMake 机制修复；本机无 MSVC/MinGW/Windows runner。Linux 侧构建与测试不变。
2. **U-1 `den == 0`**：仍为 `[尚未确认]`；未加保护（JIT 参考同形，加保护会偏离参考）；已写入 ISSUES §7。
3. **R04/R05 外部参考缺失**：`test_rpu` 124 checks（文档 141），legacy 覆盖缺口，非 1.2.0 回归。
4. **m-6**：`experiments/v1_2` 历史实验材料约 22.5 MB 未清理；源码包已排除。
5. **性能**：P1-B3d 未复测 2.92×/2.96× 数字。
6. **Windows CI 的 `-mf16c` grep**：CI 仍检查 build.ninja 中存在 `-mf16c`（编译选项，不是指令）；offline AVX2 反汇编 0 条 F16C 的结论由本次 `logs/disasm.log` 支持。
7. **`test_offline_frame` 的 RGB16 新断言**用 `rgb16_core_row` 构造 full/bypass 期望；其正确性依赖标量/AVX2 逐位一致（由 `test_offline_avx2` 与 e2e 独立覆盖）。

## 8. 交付物

- 仓库改动（未 commit）：见 §5.7；另有未跟踪的 `docs/v1_2/P1_b3d_audit_fixes.md`。
- `work/v1_2/p1_b3d/`：
  - `REPORT_p1_b3d.md`（本文件）、`results_p1_b3d.json`、`results_e2e_rgb16.json`
  - `scripts/`：`gen_offline_frame_golden.py`（更新后的 golden 生成器）、`verify_r07_golden.py`、`e2e_rgb16.py`、`check_links.py`
  - `logs/`：构建/CTest/e2e/Python/DEE/反汇编/打包/链接/CI 日志
  - `build_full/`、`build_core/`、`e2e/`、`pkg/`、`out/`
- `experiments/v1_2/p1_b3d/`（提交快照）：`REPORT_p1_b3d.md`、`results_p1_b3d.json`、`results_e2e_rgb16.json`、`scripts/`、`SHA256SUMS`。日志只保留在 `work/v1_2/p1_b3d/logs/`（与 P1-B3a/b/c 相同：`*.log` 被 `.gitignore` 忽略，不随提交；本报告中的 `logs/...` 路径均指工作目录）。
- 仓库内记录：`docs/v1_2/P1_b3d_audit_fixes.md`。

## 附录：关键复现命令

```sh
# A golden
cd /mnt/data/DV/work/v1_2/p1_b3d && python3 -B scripts/gen_offline_frame_golden.py
python3 -B scripts/verify_r07_golden.py

# 构建 / 测试
cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3d/build_full -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON \
      -DDVTRIM_DATA_DIR=/mnt/data/DV/DVTrim/cm29_data
cmake --build work/v1_2/p1_b3d/build_full -j 8
ctest --test-dir work/v1_2/p1_b3d/build_full --output-on-failure

cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3d/build_core -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON \
      -DDVTRIM_DATA_DIR=/mnt/data/DV/DVTrim/cm29_data
cmake --build work/v1_2/p1_b3d/build_core -j 8
ctest --test-dir work/v1_2/p1_b3d/build_core --output-on-failure

# RGB16 验收
cd /mnt/data/DV && python3 -B work/v1_2/p1_b3d/scripts/e2e_rgb16.py

# Python / DEE
cd /mnt/data/DV/DVTrim
python3 -B tests/native/test_api.py --lib /mnt/data/DV/work/v1_2/p1_b3d/build_full/runtime/libdvtrim.so \
    --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
python3 -B tests/test_vs.py --lib /mnt/data/DV/work/v1_2/p1_b3d/build_full/runtime/libdvtrim.so \
    --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
python3 -B tests/native/test_fixed.py
DVTRIM_FIXED_OBJ=/mnt/data/DV/work/v1_2/p1_b3d/build_full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o \
    python3 -B tests/reference/test_l5.py

# 打包
python3 -B scripts/package.py --platform source --out /mnt/data/DV/work/v1_2/p1_b3d/pkg
python3 -B scripts/package.py --inspect /mnt/data/DV/work/v1_2/p1_b3d/pkg/DVTrim-1.2.0-source.zip
```


> **lead 复核注（2026-12-23 23:25）**：提交前 lead 把 `docs/V1_2_PLAN.md` §20 标题的“待 lead 提交”改为“完成并提交”，并重新运行 `scripts/package.py`：仍为 136 文件 / 1,715,872 B，sha256 由 `0a7fc3c6…f067` 变为 `c446ff42…6b84`（仅该措辞变化）。`experiments/` 不进入源码包，因此本报告的更新不改变归档哈希。lead 复核：全新构建 CTest 12/12、core-only 9/9、RGB16 43×2 0 LSB、`test_api` 13/0、`test_vs` 12/0、`test_fixed` 11 OK、`--inspect` OK、golden `SHA256SUMS` 通过、文档链接 101 条 0 失效。
