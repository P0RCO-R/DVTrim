> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_b3c/REPORT_p1_b3c.md`（子智能体在发出收尾消息前因配额失败，报告与材料已完整生成）。P1-B3c 文档/打包/CI/Python 集成测试与收尾验证；改动已合入 `DVTrim/`（本 commit）。材料：`experiments/v1_2/p1_b3c/`（报告、结果、脚本、日志）；构建目录与源码包 zip 留在工作目录（zip sha256 记录见报告）。
>
> **lead 复核（2026-12-23 22:40）**：全新构建 CTest **12/12**；`tests/native/test_api.py` **13 passed/0 failed**；`tests/test_vs.py` **12 passed/0 failed**；`test_fixed.py` 11 tests OK；源码包 `--inspect` OK（文件数/大小/哈希随文档编辑变化；最终 HEAD 的实测值记录在 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`，不进入源码包）；RGB16 验收（P1-B3c 构建）43 case × 2 内核 = 86 次/385,024 px **bad=0 maxdiff=0**；CI YAML 可解析（2 jobs）。
>
> 结论标签：`[实测]` / `[静态]` / `[未验证]`。

# DVTrim 1.2.0 P1-B3c：文档 / 打包 / CI / Python 集成测试与收尾验证

- 日期：2026-12-23
- 仓库：`/mnt/data/DV/DVTrim`，分支 `v1.2.0`，HEAD `81e5cb6`
- 范围：`DVTrim/` 的 docs、scripts、.github、tests、README/CHANGELOG/NOTICE；未 commit/push。
- 材料：`work/v1_2/p1_b3c/`（本报告、`results_p1_b3c.json`、`logs/`、`scripts/`、`pkg/`、`e2e/`、`probe_1_2.json`、`results_e2e_rgb16.json`）。
- 结论标签：`[实测]` = 本次实际运行；`[静态]` = 文件/链接/语法检查；`[未验证]` = 本机无法执行。

## 0. 结论速览

| 项目 | 结果 |
|---|---|
| 全新完整构建 + CTest | **12/12 通过**（3.74 s，`logs/ctest_full.log`） |
| `DVTRIM_CORE_TESTS_ONLY=ON` | **9/9 通过**（4.09 s，`logs/ctest_core.log`） |
| 官方 `scripts/build-linux.sh` | 成功；`out_script/libdvtrim.so` 4,398,000 B，`sha256 cb228ab4…8a5706`，导出 `dvt_version/dvt_create/dvt_create_ex/dvt_destroy/dvt_render`，版本 `1.2.0` |
| RGB16 验收（P0-6，最新构建） | **43 case × 2 内核，385,024 px，bad=0，maxdiff=0**；26 个 unknown-target 按决策 C 排除；YUV 结构检查 `ok=true` |
| 源码包 | `DVTrim-1.2.0-source.zip`：`--inspect` **OK**；29 个数据/二进制文件（4 固定表 + 3 offline + 22 golden/RPU）。P1-B3c 时点为 133 文件 / 1,677,514 B / `sha256 177fd989…e6891`；文件数/大小/哈希随文档编辑变化，最终 HEAD 的实测值记录在 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`（不进入源码包） |
| `test_api.py` | **13 passed / 0 failed** |
| `test_vs.py` | **12 passed / 0 failed** |
| `test_fixed.py` | 11 tests OK |
| `test_color.py` / `test_l5.py` | 11 cases 0 failures / 全 PASS |
| `test_offset.py` / `test_native12.py` / `test_reference_cm29.py` | 12 / 13 / 10 tests OK |
| 文档链接 | 64 条相对链接，0 缺失（另修复 `V1_2_PLAN.md` 9 条既有相对链接） |
| 未完成/风险 | Windows 构建与 GitHub Actions 未在本机实机运行；65³ LUT/PQ 分发需项目所有者确认；见 §7 |

## 1. 文档改动

- **`docs/ALGORITHM.md`**：重写为 1.2.0。包含：双引擎入口；时间线/短长 RPU/no-DM/压缩 DM/L1 错误；决策 C 选择规则（任何 L2 禁 L8、L2 白名单与 TID 优先级、非白名单 L2 warning、无 L2 时 L8 首块 TID 锁定、neutral）；warning ABI 与模式；CM29Params 构造；完整像素管线（1.1.0 整数上采样 → RGB16 约定 → kernel A LUT0/1/2 + fast_ln + frac 回退 → kernel B tone/chroma + fast_pow/cbrt + P/T scale → 65³ LUT → 10-bit YUV → 1.1.0 色度下采样 → `<<6`）；L5 几何/R07/neutral-trim bypass；AVX2 与标量 0 ULP/0 LSB 及保持标量的阶段；DEE legacy 摘要；已知限制/非声明（链接 `V1_2_ISSUES.md`）。
- **`docs/BUILD.md`**：更新为 1.2.0。依赖与 bundled 数据（四表 + offline LUT/PQ/mats；`DVTRIM_KOBJ` 只覆盖 DEE 四表）；CMake 模式与 `DVTRIM_CORE_TESTS_ONLY` 语义；CTest 12/9 完整列表；Linux/Windows 构建脚本；打包白名单与 `--inspect`；本地集成测试命令（`test_api.py`/`test_vs.py` 的 1.2.0 用法与外部 assets 路径）；CI 说明与不运行的范围。
- **`docs/V1_2_ISSUES.md`**（新增）：有意偏差（非标准 L2 target、未知 L8 TID）、YUV420 非声明、无 L5 YUV 参考、原始 XML 1–6 LSB 差异、非中性 L1 sourceMid 继承项、无 CPUID 回退、MSVC/MinGW 未实测、数据分发需确认、测试/文档状态；额外记录 **offline 不消费 RPU `rgb_to_lms`**（P3 primaries 同 L1/L2 时输出与 BT.2020 相同；DEE 会使用）。
- **`README.md` / `README.zh-CN.md`**：核对最终决策；新增“1.2.0 issues”链接与 `rgb_to_lms` 行为说明；明确 `test_api.py`/`test_vs.py` 已更新、`test_fixed.py`/`test_color.py`/`tests/reference/*` 仍为 DEE 参考测试；修正“无 L2”措辞（原“无可用 L2”易误解）。
- **`CHANGELOG.md`**：1.2.0 条目补充固定矩阵行为、完整 12 / core-only 9、Python 测试更新、打包/CI、文档；保留行为变化与 legacy 入口说明。
- **`docs/V1_2_PLAN.md`**：末尾新增 §19（状态：完成；验收见 §17–§19；已知限制见 `V1_2_ISSUES.md`）；修复 9 条指向 `docs/v1_2/*.md` 的既有相对链接（`P1_design.md` 等）。
- 未修改 `docs/V1_1_*` 与 `docs/v1_2/` 既有报告。

## 2. 打包 / CI / 构建脚本

### 2.1 `scripts/package.py`

- 版本/描述/帮助文本改为 1.2.0；`--version` 仍从 `CMakeLists.txt` 读取并校验。
- `SOURCE_FILES` 增加：`src/cm_offline_*.{hpp,cpp}`（19 个）、`scripts/gen_cm_offline_data.py`、`cm29_data/{lut_a.u16,pq_a.bin,mat_a.bin}`、`tests/native/test_offline_*.cpp`（7 个）、`render_rgb16_cli.cpp`、`offline_json_helpers.hpp`。
- 新增 `TEST_DATA_FILES`（`tests/native/data/` 28 个：golden 头/向量、4 个 RPU、README、SHA256SUMS）。
- `SOURCE_DOCS` 增加 `docs/V1_2_ISSUES.md`、`docs/V1_2_PLAN.md`；`_v12_docs()` 自动纳入 `docs/v1_2/*.md`（不含 `docs/v1_2/experiments`），因此 lead 新增本点报告到该目录时无需改白名单。
- 二进制校验：允许集合 = 4 张固定表 + 3 个 offline 数据 + `tests/native/data/` 的 golden/RPU；`.u16`/`.rpu` 加入禁用后缀并在白名单内放行；其它 `.bin/.u16/.rpu/.so/.dll/...` 一律拒绝。`--inspect` 使用同一白名单。
- 实际运行（P1-B3c 时点）：`python3 scripts/package.py --platform source --out work/v1_2/p1_b3c/pkg` → 133 文件；`--inspect` → `OK (source 1.2.0, 133 files)`；`--checksums` 写出 `SHA256SUMS`。P1-B3c 之后文档继续修改，最终 HEAD 的文件数/大小/哈希以 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md` 的实测为准。
- P1-B3c 时点最终包：`work/v1_2/p1_b3c/pkg/DVTrim-1.2.0-source.zip`，1,677,514 B，`sha256 177fd989c91ca6041def8205b3348242613c932fcd390476215a6027ac8e6891`（历史快照；当前 HEAD 见 P1-B3d 报告）。
- 归档内 29 个数据/二进制：`cm29_data/` 7 个 + `tests/native/data/` 22 个（18 个 `.bin` + 4 个 `.rpu`）；无 `.so/.dll/.o/.obj/.a/.lib`、无构建产物、无 `experiments`。

### 2.2 `.github/workflows/ci.yml`

- 名称/注释改为 v1.2.0；作业仍为 `native-tests`（Linux GCC / Windows MSVC）与 `source-package`。
- 生产 TU 校验：`cm29_*` 7 个 + `cm_offline_*` 8 个（`cm_offline_avx2/clip/frame/kernels/lut/meta/params/rpu`）。
- 生成数据校验：`cm29_fixed_data.cpp` 原摘要；新增 `cm_offline_data.cpp` 的 3 个 SHA-256（`c0ecf235…`、`a733db88…`、`3565ea6b…`）。
- 新增 `Verify bundled offline test data`：Python 逐项核对 `tests/native/data/SHA256SUMS`（跨平台）。
- CTest：完整 **12** 项（正则含 `test_offline_*`）；Linux 新增 `DVTRIM_CORE_TESTS_ONLY` 步骤：确认不生成 `cm29_fixed_data.cpp`、不生成 `libdvtrim.so`、生成 `cm_offline_data.cpp`，CTest **9** 项。
- 源码包校验：允许二进制扩展为 4 固定表 + 3 offline + 22 golden/RPU；必需文件增加 `src/cm_offline_*`、`gen_cm_offline_data.py`、`test_offline_*`、`docs/V1_2_ISSUES.md`、`docs/V1_2_PLAN.md`、`docs/v1_2/P1_design.md`、`tests/native/data/SHA256SUMS`、RPU 等。
- `py_compile` 增加 `scripts/gen_cm_offline_data.py`。
- 未触发 GitHub；本地 `yaml.safe_load` 通过（2 jobs，native 14 steps / package 6 steps）；Linux 的完整/核心/打包校验命令已本地复现。
- 未修改 `release.yml`（按 tag 取版本，不硬编码 1.2.0）。

### 2.3 构建脚本 / Makefile

- `scripts/build-linux.sh`、`build-msvc.bat`、`build-mingw.bat`、`Makefile` 仅版本注释改为 1.2.0，行为不变。
- 实际运行 `bash scripts/build-linux.sh --build-dir work/v1_2/p1_b3c/build_script --output-dir work/v1_2/p1_b3c/out_script`：成功；输出 `libdvtrim.so`（4,398,000 B）+ `DVTrim.py`；`nm -D` 导出 5 个符号；`dvt_version()=="1.2.0"`。
- 注意：`Makefile` 仍要求显式 `DVTRIM_KOBJ`（历史行为，未改）；官方构建脚本不需要它。

## 3. Python 集成测试

### 3.1 `tests/native/test_api.py`（ctypes C ABI）

更新内容：
- 版本/导出：`1.2.0`；要求 `dvt_create_ex`；`sizeof(dvt_warning_event)==72`、`sizeof(dvt_create_opts)==32`。
- `dvt_create` 默认 cm_offline：旧 `dvt_warning` 只收短 RPU（1.1.0 文案）；元数据 warning 不通过旧回调。
- `dvt_create_ex`：engine（offline/DEE）、warning 模式（aggregate/per-frame/verbose/none）、短 RPU 事件字段（`value0/1/2`、`count`、`frame_index/end`）、`opts` 校验（struct_size/engine/mode/reserved/PER_FRAME+NONE）。
- 引擎/策略：`dvt_create` 输出 == `dvt_create_ex(cm_offline)`、!= DEE；`rv_l2_t42_l8_t1`/`rv_l8_order_t49_t28_t1`/`rv_shot2_l8_t28` 在 DEE 下报 “no effective L2 block with target_max_pq 2081”，在 offline 下成功；`rv_l2_allfields` 两者均成功。
- 警告模式：`rv_l8_order_t49_t28_t1` → aggregate/per-frame/verbose `[6,8]`、none `[]`；`rv_shot2_l8_t28` → aggregate `[3,6]`（count 2）、per-frame 4 事件、none `[]`；`rv_l2_t42_l8_t1` → aggregate `[10]`、verbose `[10,12]`；短 RPU aggregate `[3,6,1]`（frame 2..4, count 3）；warning 模式不改变渲染输出；旧回调只收短 RPU。
- 官方 DEE `colorpatches` MD5 通过 `engine="dee"` 保留；offline 使用确定性 + 记录的 **DVTrim 回归值** `7b1d3e2b4b708c70c562c3716d582313`（明确不是官方参考），并检查 offline != DEE。
- 保留：错误映射、越界/长尾、CRC、destroy/lifecycle、padding/stride、低 6 位为 0、随机并发、2×2、DEE/offline 默认与标量一致。
- 新发现并写入测试：offline 下 `rpu_p3.bin` 与 `rpu_l2_neutral.bin` 输出相同（仅 `rgb_to_lms` 不同），DEE 下不同。

运行：

```sh
python3 -B tests/native/test_api.py \
  --lib work/v1_2/p1_b3c/build/runtime/libdvtrim.so \
  --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
```

结果：**13 passed / 0 failed**（`logs/test_api.log`）。官方构建脚本产物的 4 项子集：4 passed（`logs/test_api_scriptbuild.log`）。

### 3.2 `tests/test_vs.py`（真实 VapourSynth R82）

更新内容：
- 版本 1.2.0；`DVTrim(clip, rpu)` 默认 offline；`engine="dee"` legacy；非法 engine 报 `ValueError`。
- 官方 DEE MD5 用 `engine="dee"`；offline 用确定性 + 记录值 `7b1d3e2b…`（DVTrim 约定，非官方）。
- 元数据 warning：`rv_l2_t42_l8_t1`（1 条）、`rv_l8_order_t49_t28_t1`（2 条）、`rv_shot2_l8_t28`（2 条）通过 `warnings.warn` 发出，文本含 `unknown target_max_pq=2112` / `L8 TID1` / `L8 TID28`；warning-as-error 不破坏 ABI；DEE 对同 RPU 报 1.1.0 错误。
- `rpu_p3` 在 offline 下与 neutral 相同；并发/隔离测试相应更新。
- 保留：无 NumPy 子进程、输入校验、PathLike、属性、短 RPU、逐帧错误、尺寸/stride/低 6 位、并发、生命周期/版本。

运行：

```sh
python3 -B tests/test_vs.py \
  --lib work/v1_2/p1_b3c/build/runtime/libdvtrim.so \
  --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
```

结果：**12 passed / 0 failed**（`logs/test_vs.log`）。官方构建脚本产物的 4 项子集：4 passed（`logs/test_vs_scriptbuild.log`）。

### 3.3 其他测试

| 测试 | 命令（简） | 结果 | 备注 |
|---|---|---|---|
| `tests/native/test_fixed.py` | `python3 -B tests/native/test_fixed.py` | 11 tests OK | DEE 四表；加 legacy 说明 |
| `tests/native/test_color.py` | `python3 -B tests/native/test_color.py <fixed obj>` | 11 cases, 0 failures | DEE 颜色内核；加 legacy 说明 |
| `tests/reference/test_l5.py` | `python3 -B tests/reference/test_l5.py <fixed obj>` | 全 PASS | DEE L5 |
| `tests/reference/test_offset.py` | `python3 -B tests/reference/test_offset.py` | 12 tests OK | DEE |
| `tests/reference/test_native12.py` | `python3 -B tests/reference/test_native12.py` | 13 tests OK | DEE |
| `tests/reference/test_reference_cm29.py` | `python3 -B tests/reference/test_reference_cm29.py` | 10 tests OK（214.9 s） | 需要外部 assets |

- 上述 DEE/1.1.0 测试仅加 docstring 的 legacy 标注；不删除、不改变期望。
- `tests/reference/dee_renderer_cm29.py` 的 `_default_kobj_path` 增加 `DVTrim/dee_renderer_cm29/assets` 候选（与本工作区 `/mnt/data/DVTrim/...` 布局一致），使 `test_reference_cm29.py` 无需 `DVTRIM_KOBJ` 即可通过；数学未改。此前在该布局下会因 `DEFAULT_KOBJ` 指向不存在的 `/mnt/data/DV/DVTrim/dee_renderer_cm29/...` 而失败。
- 无 SKIP 的 Python 测试（所需 assets 均存在）。`test_rpu` 的 3 个可选外部 RPU fixture 因环境变量未设置而 SKIP（99 checks, 0 failures）；这是 CI 的预期行为，跳过不算精度通过。

## 4. 收尾验证

### 4.1 构建 / CTest

```sh
cmake -S . -B work/v1_2/p1_b3c/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build work/v1_2/p1_b3c/build --parallel
ctest --test-dir work/v1_2/p1_b3c/build --output-on-failure -j 4
```

- 完整：`100% tests passed, 0 tests failed out of 12`，3.74 s。测试名：`test_tables, test_cache, test_rpu, test_offline_params, test_offline_core, test_offline_meta, test_offline_rpu, test_offline_frame, test_offline_avx2, test_avx2, test_frame, test_offline_api`。
- 核心模式：`100% tests passed, 0 tests failed out of 9`，4.09 s；无 `test_avx2/test_frame/test_offline_api`。
- 构建日志：`logs/configure_full.log`、`logs/build_full.log`、`logs/configure_core.log`、`logs/build_core.log`。
- 完整构建与官方脚本构建的 `libdvtrim.so` sha256 相同（`cb228ab4…`），构建可复现。

### 4.2 符号

`nm -D --defined-only out_script/libdvtrim.so`：`T dvt_create`、`T dvt_create_ex`、`T dvt_destroy`、`T dvt_render`、`T dvt_version`。无 1.0 旧导出（`convert` 等）。

### 4.3 RGB16 验收

```sh
python3 -B work/v1_2/p1_b3c/scripts/e2e_rgb16.py
```

- 43 case × 2 内核（default AVX2 / scalar），**385,024 px，bad=0，maxdiff=0**；26 个 unknown-target 排除。
- 参考：P0-6 cm_offline（RPU 重建 XML）。
- C ABI YUV 结构检查：cm_offline 与 DEE 均 `create_rc=0`、default/scalar `render_rc=0`、低 6 位为 0、padding 未写、default==scalar、越界 `DVT_E_FRAME_INDEX`、`dvt_version()=="1.2.0"`。
- 结果：`results_e2e_rgb16.json`；日志：`logs/e2e_rgb16.log`。

### 4.4 打包

- 见 §2.1；`--inspect` OK；P1-B3c 时点归档 133 文件 / 1,677,514 B；`pkg/SHA256SUMS`。最终 HEAD 的实测值见 `experiments/v1_2/p1_b3d/REPORT_p1_b3d.md`。
- 关键文件均在：`src/cm_offline_*`、`scripts/gen_cm_offline_data.py`、`cm29_data/{lut_a.u16,pq_a.bin,mat_a.bin}`、`tests/native/test_offline_*`、`tests/native/data/**`、`docs/V1_2_ISSUES.md`、`docs/V1_2_PLAN.md`、`docs/v1_2/*.md`（P1-B3c 时点 9 个，无 experiments；P1-B3d 新增 `P1_b3d_audit_fixes.md`）、`NOTICE.md`、`LICENSE`、`CHANGELOG.md`、`README*`。
- 无禁用二进制：仅 4 固定表 + 3 offline + 22 golden/RPU。

### 4.5 文档链接

- 脚本检查 README×2、CHANGELOG、NOTICE、`docs/*.md`、`docs/v1_2/*.md`：**64 条相对链接，0 缺失**。
- 修复 `docs/V1_2_PLAN.md` 中 9 条 `P1_design.md` 等链接为 `v1_2/...`（均为既有问题）。

## 5. 改动文件

`git diff --stat`（已跟踪）：

```text
 .github/workflows/ci.yml               | 142 ++++++++--
 CHANGELOG.md                           |   7 +-
 Makefile                               |   2 +-
 README.md                              |   7 +-
 README.zh-CN.md                        |   7 +-
 docs/ALGORITHM.md                      | 218 ++++++++++++++-
 docs/BUILD.md                          | 175 +++++++++---
 docs/V1_2_PLAN.md                      |  27 +-
 scripts/build-linux.sh                 |   2 +-
 scripts/build-mingw.bat                |   2 +-
 scripts/build-msvc.bat                 |   2 +-
 scripts/package.py                     | 133 +++++++--
 tests/native/test_api.py               | 487 ++++++++++++++++++++++++++++++---
 tests/native/test_color.py             |   4 +
 tests/native/test_fixed.py             |   4 +
 tests/reference/dee_renderer_cm29.py   |   5 +
 tests/reference/test_l5.py             |   4 +
 tests/reference/test_native12.py       |   4 +
 tests/reference/test_offset.py         |   4 +
 tests/reference/test_reference_cm29.py |   4 +
 tests/test_vs.py                       | 160 +++++++++--
 21 files changed, 1216 insertions(+), 184 deletions(-)
```

未跟踪新增：`docs/V1_2_ISSUES.md`。未 commit/push。

## 6. 复现

```sh
# 1) 完整构建 + CTest
cmake -S /mnt/data/DV/DVTrim -B /mnt/data/DV/work/v1_2/p1_b3c/build -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build /mnt/data/DV/work/v1_2/p1_b3c/build --parallel
ctest --test-dir /mnt/data/DV/work/v1_2/p1_b3c/build --output-on-failure -j 4

# 2) 核心模式
cmake -S /mnt/data/DV/DVTrim -B /mnt/data/DV/work/v1_2/p1_b3c/build_core -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON
cmake --build /mnt/data/DV/work/v1_2/p1_b3c/build_core --parallel
ctest --test-dir /mnt/data/DV/work/v1_2/p1_b3c/build_core --output-on-failure

# 3) 官方脚本
bash /mnt/data/DV/DVTrim/scripts/build-linux.sh \
  --build-dir /mnt/data/DV/work/v1_2/p1_b3c/build_script \
  --output-dir /mnt/data/DV/work/v1_2/p1_b3c/out_script

# 4) RGB16 验收
python3 -B /mnt/data/DV/work/v1_2/p1_b3c/scripts/e2e_rgb16.py

# 5) Python 集成测试
python3 -B /mnt/data/DV/DVTrim/tests/native/test_api.py \
  --lib /mnt/data/DV/work/v1_2/p1_b3c/build/runtime/libdvtrim.so \
  --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
python3 -B /mnt/data/DV/DVTrim/tests/test_vs.py \
  --lib /mnt/data/DV/work/v1_2/p1_b3c/build/runtime/libdvtrim.so \
  --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
python3 -B /mnt/data/DV/DVTrim/tests/native/test_fixed.py

# 6) 打包
cd /mnt/data/DV/DVTrim
python3 scripts/package.py --platform source --out /mnt/data/DV/work/v1_2/p1_b3c/pkg
python3 scripts/package.py --inspect /mnt/data/DV/work/v1_2/p1_b3c/pkg/DVTrim-1.2.0-source.zip
```

## 7. 未完成 / 风险 / 说明

1. **Windows 未实机验证**：MSVC/MinGW 配置与 CI 步骤已更新，本机只有 Linux/GCC 16.2.1；Windows 作业未运行。
2. **GitHub Actions 未触发**：只做 YAML 语法解析与 Linux 命令本地复现；Windows runner 行为未验证。
3. **数据分发**：65³ LUT/PQ/matrix 已按四表口径写入 `NOTICE.md`（项目所有者已确认与四张固定表同口径；再分发者需自行确认权利）；`--ack-data-rights` 不构成授权。
4. **offline 忽略 `rgb_to_lms`**：`rpu_p3.bin`（仅 `rgb_to_lms` 不同）在 offline 下与 neutral 输出相同；这是 cm_offline 固定矩阵行为，已写入 README/ALGORITHM/ISSUES 与测试。若需按 RPU LMS 矩阵处理，用 `engine="dee"`。
5. **YUV 非声明**：YUV420 输出是 DVTrim 自身约定；未与 cm_offline YUV420 对比；RGB16 才是 0-LSB 验收基准。
6. **非标准 L2/未知 L8**：有意偏差，排除在 0-LSB 验收之外（P0-6 的 26 个 unknown-target）。
7. **旧 `dvt_create` 静默行为变化**：默认切 cm_offline；重复/无 2081 不再报错；旧回调只发短 RPU。已在 CHANGELOG/README/ISSUES 记录。
8. **`test_reference_cm29.py` 资产定位**：本工作区 assets 在 `/mnt/data/DVTrim/dee_renderer_cm29/assets`；已在 DEE 参考模块增加该布局候选，测试无需 `DVTRIM_KOBJ` 通过。此为测试基础设施改动，未改数学。
9. **`test_api.py`/`test_vs.py` 依赖外部研究资产**，CI 不运行；没有资产时测试以明确错误退出，不报告通过。
10. **测试时间**：`test_reference_cm29.py` 约 215 s；其余 Python 测试与 CTest 均在数秒到数十秒级。
11. **未 commit/push**：按要求保留工作区改动，待 lead 审查提交。若 lead 将本报告归档到 `docs/v1_2/`，`scripts/package.py` 会自动纳入（无需改白名单）。

## 8. 交付物

- 仓库改动（未 commit）：见 §5。
- 本报告：`work/v1_2/p1_b3c/REPORT_p1_b3c.md`。
- 机器可读结果：`work/v1_2/p1_b3c/results_p1_b3c.json`。
- 日志：`work/v1_2/p1_b3c/logs/`（构建、CTest、e2e、打包、Python 测试、probe）。
- 脚本：`work/v1_2/p1_b3c/scripts/e2e_rgb16.py`、`probe_1_2.py`。
- 打包产物：`work/v1_2/p1_b3c/pkg/DVTrim-1.2.0-source.zip` + `SHA256SUMS`。
- e2e 明细：`work/v1_2/p1_b3c/results_e2e_rgb16.json`。
- probe 明细：`work/v1_2/p1_b3c/probe_1_2.json`。
