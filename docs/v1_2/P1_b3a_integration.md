> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_b3a/REPORT_p1_b3a.md`。P1-B3a 生产集成（Bridge v2 + cm_offline 模块 + C ABI + YUV 输入/输出 + L5 + 构建/测试）；改动已合入 `DVTrim/`（本 commit）。材料：`experiments/v1_2/p1_b3a/`；构建目录/大文件留在工作目录。
>
> **lead 复核（2026-12-23 21:45）**：全新构建 `-DDVTRIM_BUILD_TESTS=ON` → CTest **11/11**；`DVTRIM_CORE_TESTS_ONLY=ON` → **8/8**；用全新构建重跑 RGB16 验收 → **43 case / 192,512 像素 / bad=0 / maxdiff=0**；YUV 结构检查（`<<6`、padding、越界错误、DEE 引擎）通过；`tests/native/data` 的 `sha256sum -c` 通过。
>
> 结论标签：`[官方实测]` / `[源码推导]` / `[实验假设]` / `[尚未确认]`。

# DVTrim 1.2.0 P1-B3a：离线核心/元数据/Bridge v2 集成进生产代码

**任务**：把已验证的离线 CM 2.9 核心（P1-B1）、Bridge v2（P1-B2a）、元数据选择/时间线/warning（P1-B2b）集成进 `DVTrim/` 生产代码；标量完整引擎，含 YUV 输入/输出与 L5。
**日期**：2026-12-23
**仓库**：`/mnt/data/DV/DVTrim`，分支 `v1.2.0`。开始时 HEAD `63c9285`；任务期间 P0-6 提交 `718fa81` 落地（`experiments(p0-6)`）。**本任务的改动全部未提交**（未 commit/push）。
**写入范围**：仅 `DVTrim/`。未改 `docs/` 与 `experiments/`（P0-6 的 docs/experiments 由另一会话提交）。
**构建/验收材料**：`work/v1_2/p1_b3a/`。

## 0. 结论速览

| 项目 | 结果 |
|---|---|
| 完整构建（`-DDVTRIM_BUILD_TESTS=ON`） | 成功；CTest **11/11 通过** |
| `DVTRIM_CORE_TESTS_ONLY=ON` | 成功；CTest **8/8 通过**（DEE 核心 + 离线 5 项；不含 `test_avx2`/`test_frame`/`test_offline_api`） |
| 默认生产构建（无测试） | 成功；`libdvtrim.so` 导出 `dvt_version/dvt_create/dvt_create_ex/dvt_destroy/dvt_render` |
| RGB16 端到端验收（cm_offline RPU 重建参考） | **43 case / 192,512 像素 / bad=0 / maxdiff=0**；26 个 unknown-target 用例按决策 C 排除 |
| 1.1.0 DEE 回归 | `test_tables/test_cache/test_rpu/test_avx2/test_frame` 全通过 |
| 1.1.0 `dvt_create` 行为 | 默认切到 cm_offline（决策要求）；旧 `dvt_warning` 仅短 RPU，文案不变；DEE 经 `dvt_create_ex(engine=DEE)` / `engine="dee"` 保留 |
| Python 封装 | VapourSynth R82 实测：`engine="cm_offline"/"dee"` 均可渲染；L8 聚合 warning 通过 `warnings.warn` 发出；短 RPU 文案保留 |
| YUV/L5 | YUV oracle 4 case 0 差；`<<6` 低 6 位为 0；padding 不写；L5/R07 分段、空有效区报错、bypass=中性 trim 保持 base curve 均通过 |

**一句话**：标量离线引擎已完整接入生产 ABI/Python/构建；RGB16 与 cm_offline(RPU 重建参考 XML) 0 LSB；YUV 路径按 DVTrim 自身约定实现并通过独立 oracle；L5 与 warning 行为按用户决策落地。未完成项是 offline AVX2（B3b）和 1.1.0 遗留的 `tests/native/test_api.py` 更新。

## 1. 改动清单

### 1.1 新增生产文件（`DVTrim/src/`）

| 文件 | 内容 |
|---|---|
| `cm_offline_constants.hpp` | kernel A/B、LUT 采样、输入归一化的十六进制浮点常量；`fma_hw = std::fma` |
| `cm_offline_data.hpp` | 生成数据的声明：`kLut4`（uint16）、`kPqLut0/1/2`、`kRgb2Xyz/kXyz2Lms/kIptScaled`、`kRgbToYuv`、输出标量、LUT tone 域常量 |
| `cm_offline_params.{hpp,cpp}` | `Cm29Params`（128 B）+ `ParamsInput`（L1/source/trim 12-bit 码）+ builder；L1 非降、source 范围、trim 范围校验；`build_bypass_params` |
| `cm_offline_lut.{hpp,cpp}` | 65³ LUT 单例：uint16→float32 一次转换；T→P→I 三线性、R/G 与 B 的 FMA 顺序、`trunc(max(0,v)*65535+0.5)` |
| `cm_offline_kernels.{hpp,cpp}` | kernel A（RGB16→pre-tone IPT）与 kernel B（tone/chroma→LUT 坐标）；硬件 FMA；M 非融合；`clamp(I_adj,0,1)` 与未 clamp `I_adj` 分开；`fast_pow(y,1)` 不短路；LUT2 反演与 I 域 clamp |
| `cm_offline_meta.{hpp,cpp}` | P1-B2b 选择层/时间线/warning 消息/聚合的移植（51 单测） |
| `cm_offline_rpu.{hpp,cpp}` | Bridge v2 C++ 镜像（static_assert，444 B）+ Annex B 切分 + 文件解析；**只解析 active 前缀 `min(nals, video_frames)`**，尾部错误忽略；错误文本沿用 1.1.0 |
| `cm_offline_frame.{hpp,cpp}` | YUV420P12→4:4:4（1.1.0 整数上采样）→RGB16→kernel A/B/LUT→10-bit YUV 4:4:4→1.1.0 色度下采样→`<<6`；L5 几何/R07/分段；test-only RGB16→RGB16；`KernelMode` |
| `cm_offline_clip.{hpp,cpp}` | `OfflineClip`：RPU→时间线→每帧 meta + 预计算 full/bypass `Cm29Params`；`render_rgb16_frame`/`render_frame_12to16` 的 clip 入口；创建后只读、可并发 |
| `cm_offline_warning.hpp` | `validate_create_opts`、`timeline_options_from_opts`、`WarningCollector` |

### 1.2 修改的生产文件

| 文件 | 改动 |
|---|---|
| `rpu_bridge/src/lib.rs` | 追加 v2 部分（`DvtRpuInfoV2` 444 B、L2=8/L8=5、`dvt_rpu_parse_nal_v2`）；旧 184 行逐字节不变；`Cargo.toml`/`Cargo.lock` 不变 |
| `src/cm29_api.h` | 新增 `dvt_engine`、`dvt_warning_code`（1–16）、`dvt_warning_event`（72 B）、`dvt_warning_fn2`、`DVT_WARN_MODE_*`、`dvt_create_opts`（32 B）、`dvt_create_ex`；`dvt_version` 注释改 1.2.0；顶层生命周期/引擎/kernel 注释更新 |
| `src/cm29_api.cpp` | `dvt_clip` 增加 engine/offline 状态；`dvt_create` 默认 offline + 旧 `dvt_warning`（仅短 RPU）；`dvt_create_ex`（offline/DEE、warning 模式、opts 校验、回调异常吞掉）；`dvt_render` 按 engine 分发；DEE 路径保持 1.1.0 代码不变 |
| `src/cm29_exports.map` | 增加 `dvt_create_ex` |
| `DVTrim.py` | 1.2.0；`_DvtWarningEvent`/`_DvtCreateOpts`/`_WARN2_FN`；`_NativeClip` 用 `dvt_create_ex`（aggregate，收集后 `warnings.warn`）；`DVTrim(..., engine="cm_offline")`，`"dee"` legacy；保留 VS 封装/线程/生命周期/错误映射；缺 `dvt_create_ex` 明确报错 |
| `CMakeLists.txt` | `project VERSION 1.2.0`；offline 数据生成（所有模式）；`dvtrim_offline_objects`/`dvtrim_offline_data` 对象库；加入 `dvtrim`；新增离线测试；`DVTRIM_CORE_TESTS_ONLY` 也构建 offline 对象库与离线测试；`DVTRIM_KOBJ` 语义不变 |
| `NOTICE.md` | 新增 offline LUT/PQ/matrices 的来源、长度、sha256 与分发说明 |
| `CHANGELOG.md` | 1.2.0 条目（默认引擎、元数据选择、ABI、L5、YUV、AVX2 状态、数据、测试、行为变化） |
| `README.md` / `README.zh-CN.md` | 更新为 1.2.0 使用方式/选择规则/输出/构建说明 |
| `.gitignore` | 允许 `cm29_data/offline_pq.bin`、`offline_mats.bin` 与 `tests/native/data/*.bin` |

### 1.3 新增数据与脚本

| 文件 | 内容 |
|---|---|
| `cm29_data/offline_lut4.u16` | 1,647,750 B；cm_offline block 4 payload；sha256 `c0ecf235...76bdb3` |
| `cm29_data/offline_pq.bin` | 11,604 B；LUT0(932)+LUT1(944)+LUT2(1025) float32 LE；sha256 `a733db88...e08e1` |
| `cm29_data/offline_mats.bin` | 108 B；rgb2xyz[9]+xyz2lms[9]+ipt[9] float32 LE；sha256 `3565ea6b...9dc56` |
| `scripts/gen_cm_offline_data.py` | 校验长度/SHA-256，生成 `cm_offline_data.cpp`；同时嵌入与 1.1.0 fixed tables 位模式相同的 `rgb_to_yuv`/输出标量；`1023/65535` 与 S_IPT 预乘在生成时完成 |

### 1.4 新增测试（`tests/native/`）

- `test_offline_params.cpp`：17 个 P1-B1 XML 元数据（编码为 12-bit RPU 码）→ 26 字段逐位 golden；8 个非法输入负例。
- `test_offline_core.cpp`：5 个 RGB16→RGB16 golden（ramp、patches、saturated patches、newcases、review）共 10,432 像素，0 LSB。
- `test_offline_meta.cpp`：P1-B2b 51 单测（M1–M24/W1–W11/T1–T16）移植；仅移除原型 `prototype_create_ex` 段（ABI 创建流程改由 `test_offline_api` 覆盖）。
- `test_offline_rpu.cpp`：4 个小 RPU 的 bridge v2/时间线 golden；长 RPU 尾部忽略；Annex B 切分；缺失文件文本。
- `test_offline_frame.cpp`：YUV oracle 4 case；`<<6`；padding 不写；L5/R07；空有效区；bypass 参数；输出常量位模式。
- `test_offline_api.cpp`（仅完整构建）：C ABI 引擎/警告模式/短 RPU/错误映射/并发/DEE 仅 SHORT_RPU。
- `render_rgb16_cli.cpp`：e2e 工具（非 CTest）。
- `offline_json_helpers.hpp`：测试 JSON 输出辅助。
- `tests/native/data/`：golden 头文件、二进制向量、4 个 RPU、`SHA256SUMS`、`README.md`。
- `tests/native/data/rpu/*.rpu` sha256 见 `SHA256SUMS`（rv_l2_allfields `9e393d95...`、rv_l8_order_t49_t28_t1 `5a97f7a6...`、rv_l2_t42_l8_t1 `20dbb8c2...`、rv_shot2_l8_t28 `e0f5656d...`）。

### 1.5 验收脚本（`work/v1_2/p1_b3a/scripts/`）

- `gen_offline_golden.py`：params/core golden。
- `gen_offline_frame_golden.py`：YUV oracle golden。
- `gen_offline_rpu_golden.py`：RPU golden（实际由内联脚本生成，逻辑与说明见 data/README）。
- `e2e_rgb16.py`：P0-6 参考的 RGB16 验收 + C ABI YUV 结构检查。
- `check_p1b1_xml_direct.py`：记录 P1-B1 原始 XML 参考与 RPU 路径的差异（不作为验收）。

## 2. ABI 与行为

### 2.1 引擎

- `dvt_create`：固定 cm_offline（1.2.0 默认），旧 `dvt_warning` 仅短 RPU（文案 `RPU shorter than video: video frames=..., RPU frames=..., padded frames=...`）。
- `dvt_create_ex`：`opts==NULL` → cm_offline + aggregate；`engine` 0=offline、1=DEE；`warning_mode` aggregate(0)/per-frame(1)/verbose(2)/none(4)，PER_FRAME 与 NONE 互斥；`struct_size`、`reserved`、未知 engine/mode 位 → `DVT_E_ARG`。
- DEE 引擎只发 `DVT_WARN_SHORT_RPU`（新事件），不发元数据 warning；`warning_mode NONE` 时也不发。
- offline 元数据 warning 只在 create 内同步发出；`dvt_render` 不产生/不读取 warning。回调抛 C++ 异常被吞掉；`message` 仅在回调期间有效。
- `dvt_render`：`opts==NULL` 选默认（未来 AVX2），`opts->kernel==0` 选标量；**B3a 两者都走标量 offline 内核**（文档化）。DEE 路径完全保留 1.1.0 实现。
- 错误映射保持 1.1.0：`DVT_E_ARG`、`DVT_E_RPU`、`DVT_E_FRAME_INDEX`、`DVT_E_RENDER`、`DVT_E_NOMEM`、`DVT_E_INTERNAL`；render 错误带 `frame N: `；create 错误带 `dvt_create: ` / `dvt_create_ex: `。offline 参数构建失败在 create 时报告为 `dvt_create_ex: frame N: ...`（`DVT_E_RPU`）。

### 2.2 元数据选择（决策 C）

- 任何 L2 禁用该帧 L8；L2 只认 `{2081,2851,3079}`，TID1>TID28>TID49，同 TID 取最后；任何非白名单 L2 target → `L2_UNKNOWN_TARGET`（`tid`=选中已知 TID 或 0，`value0`=首个未知，`block_count`=未知总数）。
- 无可用 L2：首个 L8 块 TID 锁定（任意 TID 均使用其 6 个 trim；同 TID 取最后）；`L8_TID_FALLBACK` 对任意 TID≠1；`L8_UNKNOWN_TID` 仅信息性。
- 无 L2/L8 → neutral + `NEUTRAL_NO_TRIM`。缺失/重复/回退/未知 target 均为 warning，不报错。
- 短 RPU：尾部复制最后有效帧完整元数据 + 一次 `SHORT_RPU`；长 RPU：只解析 active 前缀，尾部错误忽略。
- no-DM 继承完整有效元数据；compressed DM base 继承、扩展本帧；缺 L1/首帧无 DM/压缩 DM 无上一帧为错误（1.1.0 文本）。

### 2.3 数学

- 参数：L1 `float32(code/4095)`、source `float32(code/4095)`、target 0.005/100 nits、sourceMid clamp、double 3×3 求解、trim 12-bit 码→slope/offset/power/chroma/edge（double→float32）。不套用 DEE 的“无 L5 夹 offset”。
- kernel A/B：硬件 FMA；M 非融合；`clamp(I_adj,0,1)` 与未 clamp `I_adj` 分开；`fast_pow(y,1)` 不短路；LUT2 反演；`frac(u)` 回退；`pt_max` 用 LUT tone 域 `0x3f021104`，不是 `params.target_max`。
- LUT：`[channel][T][P][I]`；T→P→I；R/G 与 B 的 FMA 顺序；`trunc(max(0,v)*65535+0.5)`（两步舍入，与 P1-B1/cm29_lut.py 一致；P1-B1 扫描与单舍入 FMA 0 差）。
- YUV 输入：1.1.0 整数上采样 + RPU `ycc_to_rgb`/偏置 → `(R-0)*f32(1/65535)` → clamp [0,1.5] → RGB16 `trunc(R*65535+0.5)`（DVTrim 约定）。
- YUV 输出：`f32(rgb16)*f32(1023/65535)` → 1.1.0 RGB→YUV 矩阵/偏置（位模式相同，独立嵌入）→ clamp [0,1023] → `+0.5/trunc` → 1.1.0 4:2:0 下采样 → `<<6`。
- L5：区外使用 neutral trim（slope=1/offset=0/power=1/chroma=0/edge=1）但保留 base curve + LUT；几何/R07 沿用 1.1.0；空有效区在写任何输出前报错；`has_l5==false` 忽略 L5 字段。

## 3. 构建与 CTest

命令与完整日志见 `work/v1_2/p1_b3a/logs/`。

### 3.1 完整构建

```sh
cd /mnt/data/DV/DVTrim
cmake -S . -B /mnt/data/DV/work/v1_2/p1_b3a/build -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build /mnt/data/DV/work/v1_2/p1_b3a/build -j 8
cd /mnt/data/DV/work/v1_2/p1_b3a/build && ctest --output-on-failure
```

结果：**11/11 通过**：`test_tables`、`test_cache`、`test_rpu`、`test_offline_params`、`test_offline_core`、`test_offline_meta`、`test_offline_rpu`、`test_offline_frame`、`test_avx2`、`test_frame`、`test_offline_api`。日志：`logs/build_full.log`。

### 3.2 Core-only

```sh
cmake -S . -B /mnt/data/DV/work/v1_2/p1_b3a/build_core -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON
cmake --build /mnt/data/DV/work/v1_2/p1_b3a/build_core -j 8
cd /mnt/data/DV/work/v1_2/p1_b3a/build_core && ctest --output-on-failure
```

结果：**8/8 通过**（`test_tables`、`test_cache`、`test_rpu` + 5 个离线测试）；不生成 DEE 四表、不需要 `DVTRIM_KOBJ`。日志：`logs/build_core.log`。

### 3.3 默认生产构建

`cmake -S . -B work/v1_2/p1_b3a/build_default -G Ninja -DCMAKE_BUILD_TYPE=Release` → 成功；`runtime/libdvtrim.so`（4,380,904 B）与 `DVTrim.py`；`nm -D` 显示 5 个导出符号（含 `dvt_create_ex`）。

### 3.4 测试摘要

- `test_offline_meta`：suite `p1_b2b_meta_unit`，**51/51** 用例，0 失败。
- `test_offline_core`：5 case / 10,432 像素，`bad=0 maxdiff=0`。
- `test_offline_frame`：4 oracle case × 2 kernel mode，全部 0 差；`<<6` 低 6 位为 0；padding 未写；L5/R07/空区/bypass 断言通过。
- `test_offline_rpu`：4 个 RPU golden + 长尾/切分/缺失文件；通过。
- `test_offline_api`：通过。

## 4. RGB16 端到端验收

**参考**：`work/v1_2/p0_6_refxml` 的 cm_offline 输出（P0-6：RPU → 重建参考 XML → cm_offline RGB16）。这是用户决策 #1 指定的验收基准（“cm_offline(RPU 重建参考 XML) 0 LSB”）。

**方法**：`work/v1_2/p1_b3a/scripts/e2e_rgb16.py` 通过 `dvtrim_render_rgb16` 调用生产 `render_rgb16_frame`；输入为 64x64 RGB16（`p0_1b_review/input/small.tif`，多帧用例的 sequence 帧相同）。

**结果**：

- **43 个 case（12 个 P0-2 + 31 个 P0-6 已知 TID/接受类）、192,512 像素：bad=0，maxdiff=0**。
- 排除 26 个 unknown-target 用例（决策 C 的有意偏差，P0-6 标为 EXCLUDE）。
- 多帧用例（`rv_shot2_*`，4 个）逐帧 0 差。
- 明细：`work/v1_2/p1_b3a/results_e2e_rgb16.json`；日志：`logs/e2e_rgb16.log`。

**关于 P1-B1/P0-3c 原始 XML 参考集**：这些参考是 cm_offline 从**手写 XML**直接生成的（lift/gain/nits），而生产路径消费的是 RPU 的 12-bit 码。P0-2 规则 7 已明确：原始 XML vs RPU 重建 XML 输出可差至 107 LSB，0-LSB 验收应比较 RPU 重建参考。实测（`logs/p1b1_xml_direct.log`，neutral RPU 对 5 个 P1-B1 neutral 参考）：vramp maxdiff=1、patcolors maxdiff=6、satcolors maxdiff=1、newcases maxdiff=5、review maxdiff=5。因此这些文件不作为 0-LSB 验收；同样的大图/边界输入已由 `test_offline_core`（code-derived metadata，5 case 0 差）覆盖。**如果 lead 仍要求 P1-B1 原始 XML 参考 0 LSB，则需要给生产路径一个 test-only 的直接 trim 入口或改用 XML 直接参数；这与“生产只消费 RPU 12-bit 码”的设计冲突，本报告未擅自改变。**

**YUV 结构检查**（e2e 脚本内 ctypes）：cm_offline 与 DEE 两引擎在 16x8 带 padding 帧上 `render_rc=0`、低 6 位全 0、padding 未写、越界帧返回 3 且错误为 `frame 7: index out of range (video_frames=1)`；`dvt_version()=="1.2.0"`。

## 5. YUV / L5 测试

- YUV oracle（`gen_offline_frame_golden.py`）：独立 Python 实现 1.1.0 整数上采样/下采样、YUV→RGB16、输出阶段，并调用已验证的 P1-B1 Python 核心；4 case：16x8 neutral、16x8 L5(1,1,2,3)+lift/gamma、10x6 R07、12x8 L5(0,0,0,1)+lift/gamma。C++ 标量与默认模式均 0 差。
- L5（RGB16 路径，逐像素对照 full/neutral 渲染）：16x8 L5(1,1,2,3) 的 active 区域=full、边距=neutral；12x8 L5(0,0,0,1) 的 R07 `right_eff=5`；`has_l5==false` 时忽略 L5 字段；空有效区（top+bottom>=height）在写输出前抛错且输出保持 sentinel。
- YUV 路径：空有效区报错且不写输出；输入样本 >4095 报错；padding 不写；`<<6` 低 6 位 0。
- bypass 参数：slope=1/offset=0/power=1/chroma=0/edge=1，c1/c2/c3/sor/target 与 full 相同。
- 输出常量位模式与 1.1.0 fixed tables 逐位一致（`kRgbToYuv` 9 个、`kOutScale/Off/Y/U/V/Min/Max`、`kRgbToYuvScale=0x3c7fc100`）。

## 6. 与 1.1.0 的回归

- `test_tables`、`test_cache`、`test_rpu`、`test_avx2`、`test_frame`：全通过（DEE 代码未改；`cm29_*` 文件均未修改）。
- `dvt_create` 行为按决策改变（默认 cm_offline）；1.1.0 的 DEE 数学/元数据策略通过 `dvt_create_ex(engine=DEE)` 与 `DVTrim(..., engine="dee")` 保留。
- `DVTrim.py` 的 VS 封装、线程/生命周期、属性处理、错误映射未变；仅创建路径改用 `dvt_create_ex`，并新增 `engine` 参数。
- 既有 `tests/native/test_api.py` 是 1.1.0 DEE ctypes 验收脚本（依赖外部 `dee_renderer_cm29/assets`，当前工作区不存在），**未更新、未运行**；它不在 CTest 中。`test_color.py`/`test_fixed.py` 同为 1.1.0 DEE 参考脚本，未运行。建议后续单独更新或归档为 legacy。

## 7. 未完成 / 风险

1. **offline AVX2 未实现**（B3b）：`opts==NULL` 与 `kernel==0` 均走标量；语义/校验保持。性能不是本点目标。
2. **非中性 L1**：生产 builder 与 P1-B1/Python 参考一致；P0-6 的 `p02_other_*` 在 RPU 重建参考上 0 LSB，说明该路径已被覆盖；但原始 XML 的 `sourceMid` 缺口仍是继承项（P0-2）。
3. **P1-B1 原始 XML 参考**：如上，0-LSB 验收使用 P0-6；如果 lead 要求原始 XML 0 LSB，需要额外 test-only 入口（与设计冲突）。
4. **`tests/native/test_api.py`**：1.1.0 遗留，未更新。
5. **警告 per-frame cap 65536** 是内部常量，未进 ABI（按 P1-B2b lead 决策）。
6. **`dvt_create` 的元数据 warning**：按设计旧回调只发短 RPU；需要元数据 warning 的调用方必须用 `dvt_create_ex`（Python 已用）。
7. **离线参数预计算**：create 时预计算每帧 full/bypass 参数；非法 L1/source 在 create 报 `DVT_E_RPU`（`frame N:` 前缀），而非 render 时报 `DVT_E_RENDER`。这是为“创建后只读/可并发”和“预计算 bypass 参数”做的取舍；正常 RPU 不会触发。
8. **数据分发**：65³ LUT/PQ/matrices 已按现有四表方式加入 `NOTICE.md`；仍需项目所有者确认授权（与四表相同口径）。

## 8. 复现

```sh
# 1) 生成测试 golden（仅开发时需要；CTest 不依赖 work）
python3 work/v1_2/p1_b3a/scripts/gen_offline_golden.py
python3 work/v1_2/p1_b3a/scripts/gen_offline_frame_golden.py
# 2) 构建/测试（见 §3）
# 3) RGB16 验收
python3 work/v1_2/p1_b3a/scripts/e2e_rgb16.py
# 4) 记录 P1-B1 原始 XML 差异
python3 work/v1_2/p1_b3a/scripts/check_p1b1_xml_direct.py
```

## 9. `git diff --stat`（已跟踪文件）

```text
 .gitignore            |   9 +-
 CHANGELOG.md          |  12 ++
 CMakeLists.txt        | 198 ++++++++++++++++++++++++++++++++++---
 DVTrim.py             | 131 ++++++++++++++++-----
 NOTICE.md             |  12 +-
 README.md             |  25 ++--
 README.zh-CN.md       |  27 +++--
 rpu_bridge/src/lib.rs | 316 ++++++++++++++++++++++++++++++++++++++++++
 src/cm29_api.cpp      | 291 +++++++++++++++++++++++++++++++++++++++--------
 src/cm29_api.h        | 131 +++++++++++++++++++--
 src/cm29_exports.map  |   1 +
 11 files changed, 1032 insertions(+), 121 deletions(-)
```

未跟踪新增：`cm29_data/offline_*`、`scripts/gen_cm_offline_data.py`、`src/cm_offline_*`、`tests/native/test_offline_*`、`tests/native/render_rgb16_cli.cpp`、`tests/native/offline_json_helpers.hpp`、`tests/native/data/`。完整列表见 `git status --short`；`results_p1_b3a.json` 中记录了数量。

## 10. 交付物路径

- 生产代码：`DVTrim/src/cm_offline_*`、`DVTrim/src/cm29_api.{h,cpp}`、`DVTrim/rpu_bridge/src/lib.rs`、`DVTrim/DVTrim.py`、`DVTrim/CMakeLists.txt`、`DVTrim/NOTICE.md`、`DVTrim/CHANGELOG.md`、`DVTrim/README*.md`、`DVTrim/cm29_data/offline_*`、`DVTrim/scripts/gen_cm_offline_data.py`。
- 测试：`DVTrim/tests/native/test_offline_*`、`render_rgb16_cli.cpp`、`offline_json_helpers.hpp`、`tests/native/data/`。
- 验收材料：`work/v1_2/p1_b3a/REPORT_p1_b3a.md`（本文件）、`results_p1_b3a.json`、`results_e2e_rgb16.json`、`results_p1b1_xml_direct.json`、`scripts/`、`logs/`、`build*/`。
