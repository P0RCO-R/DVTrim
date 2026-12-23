> **仓库记录说明**：本报告来自独立审计子智能体 `p1-b3-review`（`work/v1_2/p1_b3_review/`），审计对象为 HEAD `a6a6d11`（P1-B3c 提交后）。只读审计，未改仓库。材料（脚本、结果、日志、SHA256SUMS）已提交在 `experiments/v1_2/p1_b3_review/`；构建目录/输出留在工作目录。
>
> 结论：Critical 0；Major 1（Windows CI `test_offline_api` 的 DLL 搜索路径，未本机复现）；Minor 8；Nit 2；未确认项若干（含 U-1 `den==0`）。审计后另发现一处 R07/`has_l5==false` 与 1.1.0 不一致（见 `docs/v1_2/P1_b3d_audit_fixes.md`），由 P1-B3d 修复。
>
> 结论标签：`[实测]` / `[源码]` / `[推导]` / `[未确认]`。

# DVTrim 1.2.0 P1-B3 独立审计报告

- 审计角色：独立审计子智能体 `p1-b3-review`（全新、只读审查；不实现功能、不改仓库、不 commit/push）
- 审计对象：`/mnt/data/DV/DVTrim` 分支 `v1.2.0`，HEAD `a6a6d11ed0ec0a4d1ac527fa9496c2ba94325525`（未 push）；1.1.0 = tag `v1.1.0`（`e8b12ec`）
- 审计日期：2026-12-23
- 写范围：仅 `/mnt/data/DV/work/v1_2/p1_b3_review/`（构建目录、脚本、日志、本报告、`results_p1_b3_review.json`）
- 结论标签：**[实测]** 本审计亲自运行；**[源码]** 代码/文档阅读；**[推导]** 基于规则推断（未本机复现）；**[未确认]** 证据不足

> 本报告不采信任何已有报告的数字；所有数字来自本审计的独立构建/脚本/复跑。已有报告仅用于定位与最后对照。

---

## 0. 结论速览

| 项目 | 结果 | 结论 |
|---|---|---|
| 全新完整构建 + CTest | **12/12**（4.01 s，0 编译告警） | 通过 |
| 全新 core-only 构建 + CTest | **9/9**（3.52 s）；无 `.so`、无 `cm29_fixed_data.cpp`、生成 `cm_offline_data.cpp` | 通过 |
| RGB16 验收（P0-6 参考，独立脚本） | **43 accept cases × 2 内核**，每内核 192,512 px，**bad=0 / maxdiff=0**；标量==AVX2 | 通过 |
| 26 个 unknown_target | 全部符合决策 C；**12 个与 cm_offline 不同**（有意偏差），14 个恰好相同；每内核 106,496 px，**bad=0** | 通过 |
| 元数据/时间线/warning（独立 C++ 单元探针） | **107/107** 断言 | 通过 |
| 元数据/时间线/warning（独立 C ABI 探针） | **340/340**；59 个 RPU × 4 种 warning 模式；10 类 crafted 时间线输入 | 通过 |
| YUV 路径（独立 oracle） | **42/42**；L5/R07、padding、low-6、AVX2==标量 全部逐位一致 | 通过 |
| legacy DEE 回归 | DEE 数学/颜色/帧/缓存/表/RPU 源文件未改；四张固定 LUT 哈希未变；官方 MD5 `17833e08…` 通过；旧测试全过 | 通过 |
| Python 集成 | `test_api.py` **13/0**；`test_vs.py` **12/0**；断言未削弱 | 通过 |
| 打包/CI | 源码包 HEAD 为 **134 文件 / 1,686,233 B / sha256 `5a7c1142…`**，`--inspect` OK；CI YAML 可解析；`SHA256SUMS` 26/26 | 通过（文档中的 133 文件数字过期，见 M-2） |
| 文档链接 | 62 条相对链接 0 失效 | 通过 |
| 仓库卫生 | 无二进制/构建产物/`work/` 路径/外部 assets；但 `experiments/v1_2` 有 22.5 MB 历史实验产物（含 126 个 TIFF、1.12 MB GDB 日志） | 见 m-6 |
| **Critical** | **0** | — |
| **Major** | **1**（Windows CI `test_offline_api` 缺 DLL 搜索路径；本机无法复现，高置信） | 见 M-1 |
| **Minor** | 8 项（文档/证据/许可措辞/卫生/覆盖） | 见 §11 |
| **Nit** | 2 项 | 见 §11 |

**总评**：1.2.0 的功能实现、数学、元数据选择、warning ABI、legacy 回归、Python 集成与打包在本次独立复核范围内**未发现 Critical 或影响 Linux 交付的 Major 功能缺陷**。主要问题集中在：(a) Windows CI 的 `test_offline_api` DLL 搜索路径（M-1，未本机复现）；(b) 几处文档/证据与实现或 HEAD 不一致（M-2…M-5）；(c) 一个已存在但未确认的极端 L1 分母为零风险（U-1）。

---

## 1. 构建与测试

### 1.1 完整构建（`-DDVTRIM_BUILD_TESTS=ON`）

```sh
cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3_review/build_full -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build work/v1_2/p1_b3_review/build_full -j 8
ctest --test-dir work/v1_2/p1_b3_review/build_full --output-on-failure
```

- 80 个构建目标，exit 0，**0 条编译器警告**（`logs/build_full.log`）。
- **CTest 12/12 通过**（`logs/ctest_full.log`）：`test_tables`、`test_cache`、`test_rpu`、`test_offline_params`、`test_offline_core`、`test_offline_meta`、`test_offline_rpu`、`test_offline_frame`、`test_offline_avx2`、`test_avx2`、`test_frame`、`test_offline_api`。
- 产物：`build_full/runtime/libdvtrim.so`（4,398,000 B，`dvt_version()` = `1.2.0`）、`generated/cm29_fixed_data.cpp`、`generated/cm_offline_data.cpp`。
- 导出符号仅 5 个：`dvt_version`、`dvt_create`、`dvt_create_ex`、`dvt_destroy`、`dvt_render`（`nm -D --defined-only`，无 C++/Rust mangled 泄漏）。
- 各原生测试自报检查数（`logs/test_counts.log`）：test_tables 254、test_cache 100、test_rpu 99（无 assets）/124（有 assets）、test_offline_avx2 16,099,583 样本/像素、test_avx2 2,546,920+2,544,940 像素、test_frame PASS、test_offline_meta 51 用例、test_offline_core/params/rpu/frame/api PASS。

### 1.2 core-only（`-DDVTRIM_CORE_TESTS_ONLY=ON`）

```sh
cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3_review/build_core -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON
cmake --build work/v1_2/p1_b3_review/build_core -j 8
ctest --test-dir work/v1_2/p1_b3_review/build_core --output-on-failure
```

- **CTest 9/9 通过**（3.52 s）：同上列表去掉 `test_avx2`、`test_frame`、`test_offline_api`。
- `build_core/generated/`：只有 `cm_offline_data.cpp`（4,980,708 B）；**无 `cm29_fixed_data.cpp`**。
- **无 `runtime/` 目录、无 `.so`/`.a` 生产库**；`ninja -t targets` 无 `dvtrim`/`dvtrim_fixed` 目标。
- 额外验证 `-DDVTRIM_BUILD_TESTS=ON -DDVTRIM_CORE_TESTS_ONLY=ON` 同时开启：core-only 优先（无 shared 目标、无 `dvtrim_fixed`），符合文档。

### 1.3 编译选项（`compile_commands.json` 与反汇编）

| TU | 实际选项 |
|---|---|
| offline 标量（`cm_offline_{frame,kernels,meta,rpu,params,lut,clip}.cpp`） | `-O3 -mavx2 -mfma -mno-avx512f -fno-fast-math -ffp-contract=off` |
| `cm_offline_avx2.cpp` | `-O3 -mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off` |
| `cm29_avx2.cpp` | `-mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off` |
| `cm29_*` 其余 | `-O3 -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off` |
| `cm_offline_data.cpp` | `-O2 -fno-fast-math -ffp-contract=off` |

- offline 标量 TU 反汇编：**45 条 `vfmadd*`，0 次 `fmaf` 调用**（单舍入硬件 FMA 成立）。
- offline AVX2 TU：**231 条 `vfmadd*`**；**0 条 F16C**（`vcvtps2ph/vcvtph2ps`）；**0 条近似指令**（`vrsqrtps/vrcpps`）。
- MSVC 分支配置 `/arch:AVX2;/fp:precise`，但本机无 MSVC，未实测。

---

## 2. RGB16 验收（独立复跑）

### 2.1 方法

自写脚本 `scripts/accept_rgb16.py`（不调用仓库/已有 e2e 脚本）：

- case 列表独立生成：`experiments/v1_2/p0_6/results/acceptance_matrix.tsv` 的 class + `cm_offline_recon_runs.json` 的 69 次运行 + `work/v1_2/p0_2_mapping/rpu/` 的 12 个 P0-2 case；**43 个 accept**（16 `id_accept` + 5 `flatten_accept` + 3 `rpu_order_accept` + 5 `extras` + 2 `dedup_note` + 12 `p02`）+ **26 个 `unknown_target`**。
- 先校验 P0-6 参考输出文件自身的 sha256 与 JSON 记录一致（73 个输出，全部一致）。
- 自写最小 TIFF 读取器（直接解析 IFD；PIL 会把 16-bit RGB 静默降为 8-bit，未使用）。
- 输入 TIFF 从每次 cm_offline 运行的 `cmd` 参数推导（`small.tif` 或 `seq/frame_###.tif`），不硬编码。
- 通过生产构建的 `dvtrim_render_rgb16`（链接 offline 生产对象库）渲染，`--kernel default`（AVX2）与 `--kernel scalar` 各一次。
- unknown 26 例：从 `dovi_tool` 导出的 RPU JSON 按决策 C 独立推导有效 trim（白名单、TID 优先级、同 TID 最后、任何 L2 禁 L8、未知 L2 忽略、L8 首 TID 任意、同 TID 最后），再在 43 个 accept case 中找**基础元数据（L1/L5/source）与有效 trim 完全相同**的参考输出作为期望；同时记录与 cm_offline 输出的差异。

### 2.2 结果

| 集合 | case | 内核 | 像素/内核 | bad | maxdiff |
|---|---|---|---|---|---|
| accept（P0-6 31 + P0-2 12） | 43 | default + scalar | 192,512 | **0** | **0** |
| unknown_target | 26 | default + scalar | 106,496 | **0**（对决策 C 期望） | **0** |

- **标量 vs AVX2：0 个不一致**（所有 43+26 case 逐字节）。
- unknown 26 例中 **12 例与 cm_offline 输出不同**（有意偏差，最大差 44270 LSB）：`rv_l2_t16_only`、`rv_l2_t16_t28`、`rv_l2_t16_t42`、`rv_l2_t28_t42`、`rv_l2_t37_only`、`rv_l2_t42_l8_t1`、`rv_l2_t42_l8_t1_swapped`、`rv_l2_t42_only`、`rv_l2_t42_t16`、`rv_l2_t42_t28`、`rv_l2_t42_t49`、`rv_l2_t49_t42`；其余 14 例（含全部 L8 未知 TID 例）与 cm_offline 恰好一致，但也符合决策 C。
- 逐例明细：`results_p1_b3_review_rgb16.json`；日志：`logs/accept_rgb16.log`。
- 结论：**P0-6 43 case × 2 内核 0 LSB 独立复现成功**；26 个 unknown_target 的行为**符合决策 C**，排除理由成立。

---

## 3. 元数据 / 时间线 / warning 规则

### 3.1 独立单元探针（`scripts/meta_probe.cpp`，直接构造 `OfflineRawFrame`）

**107/107 断言通过**（`logs/meta_probe.log`），覆盖：

- 任何 L2（含 neutral、含未知 target）禁用 L8；L2 白名单 `{2081,2851,3079}`、TID1>28>49、同 TID 最后；未知 target 警告在“已知 target 胜出”时仍发（`tid`=胜出 TID、`value0`=首个未知 target、`block_count`=未知块数）；仅未知 L2 → neutral；无 L2/L8 → neutral。
- 无 L2 时 L8 首块 TID 锁定（任意 TID）、同 TID 最后；L8_MULTIPLE / L8_FALLBACK / L8_TID_FALLBACK / L8_UNKNOWN_TID / L8_DUPLICATE / L8_EXTRAS_IGNORED 字段；非选中 TID 重复（verbose 14/15）；extras flags（mid/clip/satvec/huevec = 1/2/4/8）。
- 短 RPU：补齐帧复制完整元数据（含 L5、trim）、`warning_mask` 仅 bit0、SHORT_RPU 单事件 `frame_index=active, frame_end=video-1, count=padded, value0/1/2=video/rpu/padded`。
- 长 RPU：只处理 active 前缀，尾部 parse_error 忽略；active 内 parse_error/empty NAL 报 1.1.0 文本。
- no-DM：复制上一帧完整有效元数据（含 L5、trim、计数），`warning_mask` 仅 bit12，verbose 才发 code 13；不继承上一帧 mask（符合 P1_b2b §3.2 定义）。
- compressed DM：base（source/matrices）继承，L1/L2/L5/L8 本帧；缺 L1/首帧压缩/首帧 no-DM 报错文本与 1.1.0 一致。
- warning 模式：aggregate 分组 `(code,tid,flags,block_count,value0)`、count=帧数、首末帧范围；per-frame count=1；verbose 才含 9/12/13/14/15；none 全静默但 frames/mask 仍计算。
- per-frame cap：cap=2 时前 2 条 + TRUNCATED（`value0=cap, count=suppressed, frame_index/frame_end=被抑制事件范围`）；cap=0 不限。
- 消息模板（含 code 10 的 neutral/known 两变体、code 11 “using its L8 trim”、14/15/16、SHORT_RPU 1.1.0 文本）。

### 3.2 独立 C ABI 探针（`scripts/probe_meta_abi.py`）

**340/340 检查通过**（`logs/probe_meta_abi.log`）：

- **59 个 RPU**（`probe/rpu` 56 + `probe/crafted` 3）逐帧：从 `dovi_tool` JSON 独立推导期望，对 **per-frame+verbose、aggregate、verbose aggregate、none** 四种模式逐事件比较 `(code,tid,flags,block_count,value0,frame_index,frame_end,count)`，**0 差异**。
- 10 类 crafted 时间线输入：`no_dm_first`、`compressed_first`、`empty_nal_first`、`corrupt_tail`（active=2 报错 / active=1 忽略尾部）、`concat_l2_plus_no_dm`、`concat_l8_plus_no_dm`、`concat_l2_plus_compressed`、`concat_l8_plus_compressed`、`no_dm_tail`（2/3/4 帧）、`no_v40`；事件与错误文本全部符合预期。
- 短/长 RPU：短 RPU 在 aggregate 与 per-frame 下均为**一个 clip 级事件**（`count=padded`），none 抑制；长 RPU 无 short 警告。
- 旧 `dvt_create` 回调：只收到 SHORT_RPU（1.1.0 文案），无元数据 warning；`dvt_create` 接受非 2081 RPU（默认 cm_offline）。
- DEE 引擎：接受 T1+T28+T49；对无 2081（含 L8-only、T28-only、T42+L8）报 `RPU has no effective L2 block with target_max_pq 2081`；对重复 2081 报错；`dvt_create_ex(engine=DEE)` 只发 SHORT_RPU（per-frame 下仍是一个 clip 级事件），none 抑制。
- opts 校验：`struct_size` 过小、未知 engine、reserved 非零、未知 mode 位、PER_FRAME+NONE 互斥 → `DVT_E_ARG`；更大 `struct_size` 与 `NULL` 接受。
- 补充：`dvt_create` 与 `dvt_create_ex(offline)` YUV 输出逐字节相同；no-DM 帧继承 L5+trim（`full_tb + no_dm` 两帧输出相同，仅 code 13）；短 RPU 补齐帧复制 T28 trim。

### 3.3 与最终决策逐条对照

| 决策（V1_2_PLAN §10/§15、ALGORITHM） | 实现 | 结论 |
|---|---|---|
| 任何 L2 禁用该帧 L8（含未知 target） | `cm_offline_meta.cpp:155-231` | 符合 |
| L2 只认 2081/2851/3079；TID1>28>49；同 TID 最后 | 同上 | 符合 |
| 任何非白名单 L2 target 发 L2_UNKNOWN_TARGET（已知胜出也发）；tid=选中 TID 或 0；value0=首个未知；block_count=未知块数 | `cm_offline_meta.cpp:218-225` | 符合 |
| 无已知 L2 → neutral；L8 仍禁用 | 同上 | 符合 |
| 无 L2 → L8 首块 TID 锁定（任意 TID），同 TID 最后，6 trim 1:1 | `cm_offline_meta.cpp:232-283` | 符合 |
| L8 mid/clip/vectors 忽略；verbose code 9 | `l8_extras_flags` / `cm_offline_meta.cpp:277` | 符合 |
| 无 L2/L8 → neutral + code 7 | `cm_offline_meta.cpp:284-287` | 符合 |
| 短 RPU：复制最后有效帧完整元数据 + 一次 SHORT_RPU；补帧不重复 metadata warning；mask 仅 bit0 | `cm_offline_meta.cpp:560-587` | 符合 |
| 长 RPU 尾部忽略（含错误） | `cm_offline_rpu.cpp` active 前缀 | 符合 |
| no-DM 继承；首帧 no-DM 报错 | `cm_offline_meta.cpp:496-514` | 符合 |
| compressed DM：base 继承、扩展本帧；缺 L1/无前帧报错 | `cm_offline_meta.cpp:516-546` | 符合 |
| 缺 L1 报错文本与 1.1.0 一致 | 与 `cm29_rpu.cpp:155-187` 逐字对比 | 符合 |
| 1.1.0 重复 2081 / 无 2081 报错取消 | 无相关检查；crafted 重复 2081 → code 4；仅 T28 → code 2 | 符合 |
| warning 模式 aggregate/per-frame/verbose/none；SHORT_RPU per-frame 仍 clip 级；cap=65536 | `cm_offline_meta.cpp:589-660` | 符合 |
| warning_mask 含 verbose、与 mode 无关、不继承上一帧、no-DM 仅 bit12、补帧仅 bit0 | `cm_offline_meta.cpp:499,570` | 符合（与 P1_b2b §3.2 一致） |
| DEE engine 只发 SHORT_RPU | `cm29_api.cpp:154-176` | 符合 |

---

## 4. 代码审查

重点找 bug/不一致；以下按文件列出结论与观察。

### 4.1 `src/cm_offline_meta.cpp` / `.hpp`

- 选择/时间线/聚合/消息逻辑与 §3 的 107+340 项独立检查一致。
- `warning_mask` 对 no-DM/补帧“只置 bit12/bit0、不继承”与 P1_b2b 定义一致（不是 bug）。
- 边界：空 L2/L8、重复、未知、no-DM、压缩 DM、短/长、cap/TRUNCATED、mask 均已实测。
- 观察（非缺陷）：`L2_UNKNOWN_TARGET` 的 `tid` 语义在最终决策中已从设计表的“选中中性”改为“选中已知 TID 或 0”，实现与最终决策/ALGORITHM 一致；P1_design §2.7.2 旧表未回写（历史文档）。
- 观察：`aggregate` 的 `count` 是帧数，`frame_end` 是末帧；非连续帧会得到 count<范围长度（W9 已验证），与文档“count=聚合帧数、range=首末帧”一致。

### 4.2 `src/cm_offline_rpu.cpp` / `cm_offline_rpu.hpp`

- Annex B 切分与 1.1.0 `split_impl` 逐行一致（4 字节优先、空 NAL 保留、首 start code 前字节忽略）。
- bridge v2 映射：L2/L8 保持位流顺序、不排序；`l2_overflow/l8_overflow` 防御；`l2_count/l8_count` 越界拒绝；L1/L5 取第一个（libdovi validate 限制 ≤1）；L8 缺省字段为 2048/128（libdovi 默认）。
- 错误文本：`parse error: …`、`libdovi panic: …`、`empty NAL`、`no DM …`、`compressed DM …`、`independent DM …` 与 1.1.0 逐字一致（已用 crafted 输入实测）。
- 长 RPU：`parse_rpu_file_v2` 只把 active 前缀送入 bridge；`create_offline_clip` 把 `timeline.rpu_nals` 覆盖为总 NAL 数（与头文件“supplied may exceed rpu_frames”一致）。
- 观察：`raw.has_v29/has_v40/affected/current/scene_refresh` 仅记录未参与策略（与 1.1.0 一致；设计如此）。

### 4.3 `src/cm_offline_params.cpp`

- L1/source/trim 公式与 P0-2 文档一致：`raw_L1=f32(code/4095)`、sourceMid 夹取、`r/sor/delta`、target 三锚点、double 3×3 求解、f32 存储；`ms_weight` 范围 `[-4096,4095]`。
- 校验：L1 非递减、`0 ≤ source_min < source_max ≤ 4095`、trim 码 ≤4095、ms 范围；非法输入抛 `invalid_argument`（由 `create_offline_clip` 包装为 `frame N: …` → `DVT_E_RPU`）。
- 与 1.1.0 的 `compute_cm_params` 对比：同样的 source 校验、同样的奇异系统报错；offline 不采用 DEE 的“无 L5 时 trim_offset>2048 夹取”（正确，P0-5/决策）。
- 潜在风险见 §8 U-1（c3 分母）与 §8 U-2（source/L1 校验未列入已知限制）。

### 4.4 `src/cm_offline_kernels.cpp` / `cm_offline_lut.cpp` / `cm_offline_avx2.cpp`

- 标量/AVX2 逐操作镜像：`fast_ln_A`、`decode_pq_A`、`nonlinearity_A`（LUT2 三分支优先级、`frac(u)` 回退闭区间、`j0<1024` 的 `fr`、z clamp）、kernel B（`clamp(I_adj,0,1)` 与未 clamp 分开、`fast_pow` 不短路、`P/T` scale 用 `pt_max`、`Il` clamp）、LUT 三线性（T→P→I、R/G 与 B 不同 FMA 顺序、两步舍入）。
- 硬件 FMA：标量 45 条 `vfmadd`，无 `fmaf` 调用；AVX2 231 条；无近似指令。
- 标量/AVX2 一致性：43+26 case × 2 内核、26 个 unknown 决策 C 期望、YUV oracle、仓库 `test_offline_avx2`（16M 样本）全部 0 差异。
- **N-1（latent，不可达）**：`decode_pq_A`（`cm_offline_kernels.cpp:63-69`）与 AVX2 版（`cm_offline_avx2.cpp:172-182`）把 LUT0 索引 clamp 到 1023，但 `kPqLut0` 只有 932 项；若 `v>1.0` 会读 `lut0[932..1024]`。公共 API 下 `r=rgb16/65535 ≤ 1.0`，不可达；仅作防御性提示（P0-3a 参考同形）。
- **U-1（未确认风险）**：`tone_ipt` 的 `den = fma(x, c3, 1)`（`cm_offline_kernels.cpp:236-237`；AVX2 `cm_offline_avx2.cpp` 对应 `den` 为 `1 + c3*x`）无零分母保护。对不常见 L1，`c3 < -1` 很常见（151,992 组随机 L1 中约 33%；极端 L1 (0,3355,3355)+source(0,2082) 得 c3≈-2.19e16），`1+c3*x` 在 x∈(0,1] 会过零。若恰好 `den==0`：`rat=+inf`（或 0/0=NaN）→ `fast_cbrt(inf)=inf` → `If=inf` → 色度 `inf/inf=NaN` → `P/T=NaN` → LUT 采样 `static_cast<int>(NaN)` 为 UB，可能 OOB gather。精确 `den==0` 需要 f32(c3) 为负的 2 的幂且 x 命中其倒数；本审计在 30 万组随机 L1 与针对性网格中**未找到**（最接近 -1 的 c3 差 ~2e-5）。JIT 参考同形（P0-3b 也把 `den==0` 列为未确认），加保护会偏离参考；建议至少在文档/风险中记录，或确认 cm_offline 对这类 L1 的行为。

### 4.5 `src/cm_offline_frame.cpp` / `cm_offline_clip.cpp`

- YUV→RGB16 与 1.1.0 输入阶段逐操作一致（整数上采样、`ycc_to_rgb/8192`、`offset/4096`、`(R-0)*f32(1/65535)`、clamp[0,1.5]、`trunc(R*65535+0.5)`）；输出阶段矩阵/偏移/量化与 1.1.0 位模式一致（见 §5.2），`<<6`；下采样 9-tap/12-tap 与 1.1.0 相同，12 行环与 emit 条件正确。
- L5：几何/R07 与 1.1.0 相同（`right_eff=max(R,min(R+pad,8))`，`pad=(-W)%8`，width<8 用原始 R）；空有效区在写输出前报错；区外 neutral-trim 参数仍做 base curve+LUT；全帧色度下采样。
- 错误路径实测（`out/l5` 探针）：L5 空区（`full_tb` 64x16、`full_lr` 2x64）→ `DVT_E_RENDER` + `frame 0: offline_render_frame_12to16: L5 active area is empty…`；帧号越界 → `DVT_E_FRAME_INDEX`；输入 4096 → `sample exceeds 4095`；奇数宽 → 尺寸错误；短 stride/奇 stride → 对应错误。均在写输出前/无越界。
- 线程安全：`OfflineClip` 创建后只读；`OfflineLut::instance()` 函数局部静态线程安全；每次 render 局部缓冲；`ScopedFpEnv` 每线程；`dvt_render` 无共享可变状态。`test_api`/`test_vs` 并发测试通过。
- 观察：`compute_l5_geometry` 对 `g.left >= width - g.right` 的分支在几何校验后不可达（防御性），无影响。

### 4.6 `src/cm29_api.{h,cpp}` / `cm29_exports.map`

- ABI：`dvt_warning_event` 72 B（Python/测试均校验）、`dvt_create_opts` 32 B；`dvt_create_ex` 导出；版本 1.2.0。
- opts 校验、engine 分发、`dvt_render` 的 kernel 校验与 1.1.0 语义一致；DEE 分支与 1.1.0 `dvt_render` 逐段对应（cache、color_row、错误映射）。
- 回调异常：`dispatch_offline_warnings` 逐事件 try/catch；`dispatch_legacy_short_rpu`/`dispatch_dee_short_rpu` try/catch；无异常跨 ABI。
- 生命周期：`out_clip` 先置空；错误路径不泄漏；`dvt_destroy(NULL)` 安全；`dvt_create` 失败返回 E_ARG/E_RPU/E_INTERNAL。
- `dvt_render` opts 独立实测：`NULL`、`kernel=0`（scalar）均 OK；`kernel=1`、任一 `reserved!=0` → `DVT_E_ARG` + `frame 0: unsupported render options …`；与 1.1.0 语义一致。
- 观察：`dvt_create` 与 `dvt_create_ex` 在 `create_offline_clip` 的 `std::invalid_argument`（如 L1 非单调、source 0/0、奇异系统）经包装后为 `DVT_E_RPU`（1.1.0 在 render 期才报 `DVT_E_RENDER`）；这是“create 时预计算参数”的必然差异，建议在文档中说明（见 m-7）。
- 观察：offline render 错误前缀 `offline_render_frame_12to16:` 与 1.1.0 的 `render_frame_12to16:` 不同；无文档承诺，不影响 ABI。

### 4.7 `DVTrim.py`

- ctypes 结构/大小/字段与 `cm29_api.h` 一致（72/32 B）；`dvt_create_ex` 调用正确；版本检查 `EXPECTED_VERSION="1.2.0"`；无 NumPy 依赖。
- engine 校验、错误映射（E_ARG→ValueError、E_RPU→RuntimeError、E_FRAME_INDEX→IndexError、E_RENDER→RuntimeError、E_NOMEM→MemoryError）；线程安全（active 计数 + release 等待）；warning 在 create 返回后 `warnings.warn`，异常时 release。
- 短 RPU 文案保留 1.1.0 后缀；元数据 warning 逐条转 `warnings.warn`。
- 属性：清除 HDR/DV/HDR10+ 与 `_ColorRange` 等，设置 BT.709/limited/ChromaLeft，保留 timing/SAR；与 1.1.0 相同。
- 观察：`warnings.warn(..., stacklevel=3)` 与 1.1.0 相同；无问题。

### 4.8 `CMakeLists.txt`

- 两种模式、`DVTRIM_CORE_TESTS_ONLY` 优先、offline 数据始终生成、DEE 四表只在完整模式生成、测试注册、`-ffp-contract=off -fno-fast-math`、`-mavx2/-mfma/-mf16c/-mno-avx512f`、MSVC `/fp:precise`、生成数据哈希校验（CI）均与文档一致。
- **M-1**：`test_offline_api` 未设置 Windows 测试的 DLL 搜索路径（见 §11）。

---

## 5. legacy DEE 回归

### 5.1 源码与固定表

- `git diff v1.1.0..HEAD -- src cm29_data rpu_bridge`：DEE 数学/颜色/帧/缓存/表/RPU 源文件（`cm29_{avx2,cache,color,frame,rpu,tables}.cpp`、`cm29_fixed.hpp`、`cm29_types.hpp` 及对应头文件）**均未改动**；只改了 `cm29_api.{h,cpp}`、`cm29_exports.map`，并追加 `rpu_bridge/src/lib.rs`（+316 行，原 182 行未动）。
- 四张固定表 `t_pq_in/t_oetf/t_pq_out/t_bt1886` 与 v1.1.0 **逐字节相同**（sha256 前 16 位 `f22122d0a98bab55` / `ee56a2ef5382aa9f` / `8c5c8be6f175fcec` / `3aac1bc9f3f7ba95`）。
- offline 输出常量与 1.1.0 kobj 表对比：`rgb_to_yuv` 9 个 float32、`y_off_out=64`、`u/v_off_out=512`、`out_scale=1023`、`out_off=0`、`out_min/max=0/1023` **位模式全部一致**；`kRgbToYuvScale=f32(1023/65535)` 是新决策常量（不在 1.1.0 表中）。
- `cm29_exports.map` 只新增 `dvt_create_ex`；导出 5 个符号。

### 5.2 测试

| 测试 | 结果 |
|---|---|
| CTest `test_tables` / `test_cache` / `test_rpu` / `test_avx2` / `test_frame` | 通过（254/100/99/0 mismatches/PASS） |
| `test_rpu` + `DVTRIM_RPU_ASSETS_DIR` | 124 checks 0 failures；R04/R05 参考目录缺失 → SKIP（见 m-8） |
| `tests/native/test_fixed.py` | 11 tests OK |
| `tests/native/test_color.py <cm29_fixed_data.cpp.o> --kobj kobj_baseline.bin` | 11 cases，0 failures |
| `tests/reference/test_reference_cm29.py` | 10 tests OK（207 s） |
| `tests/reference/test_native12.py` | 13 tests OK |
| `tests/reference/test_l5.py`（`DVTRIM_FIXED_OBJ`） | 5 PASS |
| `tests/reference/test_offset.py` | 12 tests OK |

- DEE 官方 `colorpatches` MD5 `17833e085b47bfb2c5329f8ebd06c5a4`：在 `test_api.py` 与 `test_vs.py` 的 `engine="dee"` 路径均通过。
- DEE 元数据旧行为：只认 2081；无 2081 报错；重复 2081 报错；L8 忽略（`rv_l2_t28_l8_t1` 仍以 no-2081 报错，证明 L8/T28 未参与）。

---

## 6. Python 集成

- `tests/native/test_api.py --lib <fresh> --assets /mnt/data/DVTrim/dee_renderer_cm29/assets` → **13 passed, 0 failed**（`logs/test_api.log`）。
  - DEE MD5 = `17833e085b47bfb2c5329f8ebd06c5a4`（官方）；offline MD5 = `7b1d3e2b4b708c70c562c3716d582313`（**DVTrim 回归值，不是官方参考**，代码/注释/报告一致）。
- `tests/test_vs.py`（VapourSynth R82）→ **12 passed, 0 failed**（`logs/test_vs.log`）。
- 断言审查：1.1.0 的 10 个 test_api 用例全部保留/扩展为 13 个；MD5 用例同时断言 DEE 官方值与 offline 回归值，并断言两者不同、offline 确定性；无删除/放宽；唯一可选跳过是 `nm` 不存在时的导出表检查（本机有 `nm`，已执行）。`test_vs` 新增 engine/warning 用例，无跳过关键检查。
- 无 NumPy 运行时依赖（`DVTrim.py` 只 import ctypes/os/sys/threading/warnings/pathlib/vapoursynth）。

---

## 7. 打包 / CI / 文档 / 仓库卫生

### 7.1 打包（`scripts/package.py`）

- `--platform source --out work/v1_2/p1_b3_review/out/pkg` → **134 文件 / 1,686,233 B / sha256 `5a7c1142cfabaf25f55a60acb8b3550e7b19d141b74ffc8247e3f915230eabe4`**；`--inspect` → `OK (source 1.2.0, 134 files)`。
- 包内 29 个数据/二进制文件（4 固定表 + 3 offline + 22 golden/RPU）；无 `.github`、无 `experiments`、无 `work/`、无 `.so/.o`；`docs/v1_2/*.md` 全部纳入；`tests/native/data/SHA256SUMS` 26/26 校验通过。
- `--platform linux --lib <fresh> --third-party-license <dummy> --ack-data-rights` → 11 文件 / 1,891,718 B / `d356decd…`，`--inspect` OK。
- `--checksums` 写出 SHA256SUMS。
- **M-2**：HEAD 的源码包与文档记录的 133 文件 / 1,677,514 B / `177fd989…` 不一致；旧 zip 仍在 `work/v1_2/p1_b3c/pkg/`（sha256 正是 `177fd989…`）。原因是 `docs/v1_2/P1_b3c_finalize.md` 与 `docs/V1_2_PLAN.md` 在该次打包之后又有修改/加入。**不是打包器缺陷**，是证据过期。

### 7.2 CI（`.github/workflows/ci.yml`）

- YAML 可解析；2 个 job（`native-tests` 14 steps、`source-package` 6 steps）。
- 关键校验与本地构建一致：`-fno-fast-math/-ffp-contract=off/-mavx2/-mfma/-mf16c/-mno-avx512f` 在 `build.ninja` 中存在；`cm29_fixed_data.cpp` 的 `c0c8523…` 与 `cm_offline_data.cpp` 的 3 个 sha256 均在本地生成文件中出现；12/9 测试计数正则与 `tests/native/data` 22 个 golden 断言与本地一致；源码包 required 列表全部存在；`test_rpu` 外部资产在 CI 中被显式 unset。
- **M-1**：Windows job 的 `test_offline_api` 缺 DLL 搜索路径（见 §11）。
- CI 不运行 `test_api.py`/`test_vs.py`/DEE 参考测试（文档已声明）；本机已另行运行。

### 7.3 文档一致性

- 相对链接 62 条，0 失效。
- `docs/ALGORITHM.md`、`docs/BUILD.md`、`docs/V1_2_ISSUES.md`、README×2、CHANGELOG 与实现总体一致；不一致处见 §11（m-1…m-5）。
- 与已有报告不一致处见 §12。

### 7.4 仓库卫生

- `git ls-files`：无 `.so/.dll/.a/.o/.obj/.pyc/.exe`，无 `build/`、`dist/`、`__pycache__`、`rpu_bridge/target/`，无 `work/` 路径，无外部 assets（cm_offline 二进制未入库）。P1-B3a/b/c 提交中仅 `cm29_data/offline_lut4.u16`（1.65 MB，有意）超过 100 KB。
- **m-6**：`experiments/v1_2` 共 22.5 MB tracked，含 126 个 TIFF（3.1 MB）、1.12 MB 的 `p0_3c/logs/gdb_rampif4_all.log`、828 KB 的 `p1_core/data/params_expected.json` 等；这些来自 P0/P1 早期提交，不在 B3 提交中，且被源码包排除。按 V1_2_PLAN 的“大 TIFF、GDB dump 放 work/ 不提交”口径，属于历史卫生偏差，建议后续清理（不影响构建/打包）。

---

## 8. 风险与未确认项

| # | 项 | 状态 |
|---|---|---|
| U-1 | 极端 L1 下 `1+c3·x` 过零 / `den==0` 的 NaN→LUT 索引 UB 风险（见 §4.4） | **未确认**；未找到精确 0；JIT 参考同形 |
| U-2 | `source_min>=source_max`（如 0/0）与非单调 L1 在 create 报错（与 1.1.0 一致），未列入已知限制；真实 RPU 若缺 source PQ 可能失败 | 已确认行为；风险未在文档声明 |
| U-3 | 非中性 L1 的 sourceMid：P0-6 `p02_other` 与 P0-2 6 例已 0 LSB，但不构成任意 L1 组合的泛化证明 | 部分确认 |
| U-4 | YUV 路径没有外部 cm_offline YUV420 参考；本审计只验证了 DVTrim 自身约定（与文档一致） | 已确认非声明 |
| U-5 | 无 CPUID 回退；默认 offline 路径在非 AVX2/FMA CPU 上会 SIGILL（DEE 的 CPUID 回退不是完整非 AVX2 路径，因为 cm29 标量 TU 仍含 YMM 指令） | 已确认；文档已声明但“as in 1.1.0”措辞不准 |
| U-6 | MSVC/MinGW 构建与 Windows CI 未本机验证；M-1 为高置信推导 | 未确认 |
| U-7 | 性能 2.92×/2.96× 未由本审计复测（仅功能/一致性） | 未确认 |
| U-8 | 65³ LUT/PQ 数据分发授权：NOTICE 与 ISSUES 措辞不一致 | 待项目所有者确认 |
| U-9 | `rgb_to_lms` 不被 offline 消费（已文档化）；P3 RPU 在默认引擎下与 BT.2020 相同 | 已确认 |
| U-10 | `test_rpu` 的 R04/R05 参考目录在本环境缺失，相关用例 SKIP | 覆盖缺口 |

---

## 9. 已确认 / 已反驳 / 未确认

### 已确认（本审计实测）

- 全新构建 CTest **12/12**；core-only **9/9**；core-only 不生成 DEE 四表/不构建 `.so`、生成 `cm_offline_data.cpp`。
- RGB16：**43 accept × 2 内核 0 LSB**（192,512 px/内核）；标量==AVX2。
- 26 个 unknown_target **符合决策 C**；12 个与 cm_offline 有意不同；14 个恰好相同。
- 元数据/时间线/warning：107 项单元断言 + 340 项 C ABI 检查；59 RPU × 4 模式；10 类 crafted 时间线；DEE 旧策略；旧 `dvt_create` 回调。
- YUV：独立 oracle 42/42；L5/R07、padding、low-6、AVX2==标量。
- DEE 源文件/四张固定 LUT 未改；官方 MD5；旧测试全过；导出 5 符号。
- `test_api` 13/0；`test_vs` 12/0；offline MD5 是 DVTrim 回归值而非官方。
- 源码包 `--inspect` OK；`SHA256SUMS` 26/26；CI YAML 可解析且关键哈希/计数与本地一致。
- 62 条文档相对链接全部有效。

### 已反驳

- README 第 37 行“`dvt_create` / `DVTrim`（聚合）通过 Python `warnings.warn` 发出元数据 warning”：`dvt_create` 只通过旧 `dvt_warning` 回调发 SHORT_RPU，不发元数据 warning；只有 `DVTrim`（内部调用 `dvt_create_ex`）会 `warnings.warn`。与 ALGORITHM.md 和 ISSUES.md 的表述也矛盾。
- README/ALGORITHM 关于“显式零 L5 边距 vs 删除 L5 会改变正 Offset 行为”的说法：这是 DEE `select_trims` 的行为；cm_offline 没有 L5 相关 trim 夹取，`rv_l2_lift04_l5` 与 `rv_l2_lift04_nol5` 对同一参考输出 `80afc6eb988f` 均 0 LSB。
- “offline AVX2 TU 使用/需要 F16C”：反汇编 0 条 F16C；只是编译选项带 `-mf16c`。
- “无 CPUID 回退（与 1.1.0 一致）”：1.1.0 的 DEE 颜色行有 CPUID 检查/回退（`cm29_avx2.hpp:48`）；offline 没有。库整体仍要求 AVX2（cm29 标量 TU 含 YMM 指令）。
- 文档记录的 HEAD 源码包 133 文件 / 1,677,514 B / `177fd989…`：HEAD 实际为 134 / 1,686,233 / `5a7c1142…`。

### 未确认

- U-1（den==0）、U-6（Windows CI/构建）、U-7（性能）、U-8（数据授权）、U-9 的泛化范围、U-10（R04/R05 覆盖）。

---

## 10. 与已有报告不一致处

| 已有报告/文档 | 记录 | 本审计实际 | 说明 |
|---|---|---|---|
| `docs/V1_2_PLAN.md:402`、`docs/v1_2/P1_b3c_finalize.md:3,23,51,52,163`、`experiments/v1_2/p1_b3c/REPORT_p1_b3c.md` | 源码包 133 文件 / 1,677,514 B / sha256 `177fd989…` | HEAD 源码包 134 文件 / 1,686,233 B / sha256 `5a7c1142…` | 旧 zip 在 `work/v1_2/p1_b3c/pkg/` 仍存在，hash 匹配文档；HEAD 因后续文档修改而变 |
| `README.md:37`、`README.zh-CN.md:37` | `dvt_create` / `DVTrim` 都通过 Python warnings 发元数据 warning | 仅 `DVTrim`（经 `dvt_create_ex`）；`dvt_create` 只发 SHORT_RPU | 与 `docs/ALGORITHM.md:57-59`、`docs/V1_2_ISSUES.md:22` 也矛盾 |
| `README.md:29`、`README.zh-CN.md:29`、`docs/ALGORITHM.md:165-166` | 零 L5 边距与删除 L5 可能改变正 Offset 行为 | cm_offline 下无此差异（DEE-only） | `rv_l2_lift04_l5`/`nol5` 同参考 0 LSB |
| `docs/ALGORITHM.md:183-184`、`docs/BUILD.md:9-10`、`docs/V1_2_ISSUES.md:31,35` | AVX2 TU 使用/需要 F16C；无 CPUID 回退“与 1.1.0 一致” | offline AVX2 无 F16C 指令；1.1.0 DEE 有 CPUID 回退 | 措辞需精确化 |
| `docs/V1_2_PLAN.md:402` 的其它数字（CTest 12/12、core 9/9、test_api 13/0、test_vs 12/0、test_fixed 11 OK、43 case×2 内核 0 LSB） | — | 全部复现 | 一致 |
| `docs/V1_2_PLAN.md` §16 / P0-6：69/69 运行、73 输出、26 unknown、31 accept | — | 运行记录 69/69 rc=0、73 输出 sha256 全匹配；class 计数一致 | 一致 |
| `P1_b3b` / `P1_b3a` 的 43 case / 0 LSB、CTest 数字 | — | 一致 | 一致 |
| `V1_1_VALIDATION.md`：test_rpu 141 项（含 R04/R05） | — | 本环境 124 项（R04/R05 SKIP） | 环境缺 R04/R05 目录，非 1.2.0 回归 |

---

## 11. 问题清单

### Critical
无。

### Major

**M-1（Windows CI，未本机复现，高置信）`test_offline_api` 在 Windows 上找不到 `dvtrim.dll`**

- 位置：`CMakeLists.txt:335-337`（`dvtrim` 的 `RUNTIME_OUTPUT_DIRECTORY = ${DVTRIM_OUTPUT_DIR}`）、`CMakeLists.txt:500`（`add_test(NAME test_offline_api COMMAND test_offline_api)`，无 `ENVIRONMENT`/PATH 属性）、`.github/workflows/ci.yml:118-123`（Windows 配置 `-DDVTRIM_OUTPUT_DIR="$PWD/build/ci/out"`）。
- 机制：`test_offline_api.exe` 生成在 `build/ci/`，链接共享 `dvtrim`；`dvtrim.dll` 生成在 `build/ci/out/`。CTest 的工作目录是 `build/ci/`；Windows 无 RPATH，DLL 搜索顺序为 exe 目录、系统目录、当前目录、PATH，三者都不含 `build/ci/out`。因此该测试在 Windows 上会以 `0xc0000135`（DLL not found）启动失败；其余测试链接对象库/静态库，不受影响。
- 复现（Windows 上）：`ctest --test-dir build/ci -R test_offline_api -V`，预期 "test_offline_api.exe" 启动失败。
- 修复建议（任选其一）：
  - `if(WIN32) set_tests_properties(test_offline_api PROPERTIES ENVIRONMENT "PATH=$<TARGET_FILE_DIR:dvtrim>;$ENV{PATH}") endif()`；
  - 或 `set_tests_properties(test_offline_api PROPERTIES ENVIRONMENT_MODIFICATION "path_list_prepend:$<TARGET_FILE_DIR:dvtrim>")`；
  - 或把 `test_offline_api` 的 `RUNTIME_OUTPUT_DIRECTORY` 设为与 `dvtrim` 相同；
  - 或 `add_custom_command(TARGET test_offline_api POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different $<TARGET_FILE:dvtrim> $<TARGET_FILE_DIR:test_offline_api>)`。
- 影响：仅 Windows CI（不发布）；Linux 12/12 已通过（CMake 自动设置 build-tree RPATH）。本机无 MSVC，未能实机复现。

### Minor

**m-1 README 关于 `dvt_create` 发元数据 warning 的表述错误**（`README.md:37`、`README.zh-CN.md:37`）
- 实测：`dvt_create` 的旧回调只收到 SHORT_RPU；元数据 warning 只经 `dvt_create_ex`。`DVTrim.py` 用 `dvt_create_ex`，所以 Python 侧会 `warnings.warn`。建议改为“`DVTrim`（Python，经 `dvt_create_ex`）会 warnings.warn；C `dvt_create` 只发 SHORT_RPU”。

**m-2 源码包证据过期**（`docs/V1_2_PLAN.md:402`、`docs/v1_2/P1_b3c_finalize.md:3,23,51,52,163`、`experiments/v1_2/p1_b3c/REPORT_p1_b3c.md:17,45,46,157`）
- HEAD 实际 134 文件 / 1,686,233 B / `5a7c1142…`；文档为 133 / 1,677,514 / `177fd989…`。建议更新或注明“打包后文档有改动”。

**m-3 L5 零边距 caveat 未限定 DEE**（`README.md:29`、`README.zh-CN.md:29`、`docs/ALGORITHM.md:165-166`）
- cm_offline 不采用 DEE 的“无 L5 时 trim_offset>2048 夹取”，`rv_l2_lift04_l5`/`nol5` 同参考 0 LSB。建议加“（DEE legacy）”。

**m-4 F16C / CPUID 文档不精确**（`docs/ALGORITHM.md:183-184`、`docs/BUILD.md:9-10`、`docs/V1_2_ISSUES.md:31,35`）
- offline AVX2 TU 无 F16C 指令（仅编译 flag）；1.1.0 DEE 有 CPUID 回退。建议：offline 运行要求写 AVX2+FMA；F16C 仅 DEE AVX2 TU 使用；说明 DEE 的 CPUID 检查不等于非 AVX2 可移植路径。

**m-5 数据许可措辞不一致**（`NOTICE.md:28` vs `docs/V1_2_ISSUES.md:40`）
- NOTICE 称项目所有者已确认与四表相同分发许可；ISSUES 称最终分发授权仍需项目所有者确认。发布前应统一。

**m-6 仓库历史实验产物偏大**（`experiments/v1_2`，22.5 MB；126 个 TIFF、1.12 MB GDB 日志、828 KB JSON）
- 来自 P0/P1 早期提交，不在 B3 提交；源码包已排除。建议后续按 V1_2_PLAN 的“大 TIFF/GDB dump 放 work/”口径清理。

**m-7 source/L1 非法输入在 create 报错未列入已知限制**（`src/cm_offline_params.cpp:72-83`、`cm_offline_clip.cpp:37-42`）
- `source_min>=source_max`（如 0/0）、L1 非单调、奇异系统 → `DVT_E_RPU`（create 时），与 1.1.0 的 render 时报错不同（因预计算）。建议在 `V1_2_ISSUES.md` 声明。

**m-8 test_rpu 的 R04/R05 外部参考用例在本环境 SKIP**（`tests/native/test_rpu.cpp:902,949`）
- 124 checks（有 assets）vs 文档 141；非 1.2.0 回归，但属 legacy 覆盖缺口。

### Nit

**n-1 `decode_pq_A` 的 LUT0 索引上界与表长不匹配**（`cm_offline_kernels.cpp:63-69`、`cm_offline_avx2.cpp:172-182`）
- clamp 到 1023，但 LUT0 为 932 项；`v>1.0` 才可达。公共 API 下 `r=rgb16/65535≤1.0`，不可达；建议加注释或把上界改为 930（会偏离 JIT 参考，需谨慎）。

**n-2 `.gitignore:1` 仍写 “DVTrim 1.1.0”**（仅注释）。

---

## 12. 复现命令与交付物

### 12.1 交付物（均在 `work/v1_2/p1_b3_review/`）

| 文件 | 内容 |
|---|---|
| `REPORT_p1_b3_review.md` | 本报告 |
| `results_p1_b3_review.json` | 结构化结果 |
| `results_p1_b3_review_rgb16.json` | 43+26 case 逐例结果（含每个输出 sha256、期望参考、cm_offline 对比） |
| `scripts/accept_rgb16.py` | 独立 RGB16 验收 |
| `scripts/meta_probe.cpp` | 元数据/时间线单元探针（107 断言） |
| `scripts/probe_meta_abi.py` | C ABI 元数据/warning 探针（340 检查） |
| `scripts/yuv_oracle.py` | YUV 路径独立 oracle（42 检查） |
| `logs/` | `cmake_full.log`、`build_full.log`、`ctest_full.log`、`cmake_core.log`、`build_core.log`、`accept_rgb16.log`、`meta_probe.log`、`probe_meta_abi.log`、`yuv_oracle.log`、`test_api.log`、`test_vs.log`、`test_fixed.log`、`test_color.log`、`test_*.log`、`package_*.log`、`test_counts.log`、`cmake_both.log` |
| `out/` | 构建目录、L5 测试 RPU/JSON、探针二进制、打包产物、YUV oracle 输入输出 |
| `results_p1_b3_review_rgb16.json` 等 | 见上 |

### 12.2 关键命令

```sh
# 完整构建 + CTest
cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3_review/build_full -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_BUILD_TESTS=ON
cmake --build work/v1_2/p1_b3_review/build_full -j 8
ctest --test-dir work/v1_2/p1_b3_review/build_full --output-on-failure

# core-only
cmake -S /mnt/data/DV/DVTrim -B work/v1_2/p1_b3_review/build_core -G Ninja \
      -DCMAKE_BUILD_TYPE=Release -DDVTRIM_CORE_TESTS_ONLY=ON
cmake --build work/v1_2/p1_b3_review/build_core -j 8
ctest --test-dir work/v1_2/p1_b3_review/build_core --output-on-failure

# 独立 RGB16 验收（43 accept + 26 unknown，default+scalar）
cd work/v1_2/p1_b3_review && python3 scripts/accept_rgb16.py

# 元数据单元探针
g++ -std=c++20 -O2 -mavx2 -fno-fast-math -ffp-contract=off -I/mnt/data/DV/DVTrim/src \
    scripts/meta_probe.cpp /mnt/data/DV/DVTrim/src/cm_offline_meta.cpp -o out/meta_probe
./out/meta_probe

# C ABI 探针（59 RPU × 4 模式 + crafted 时间线 + DEE + opts）
cd work/v1_2/p1_b3_review && python3 scripts/probe_meta_abi.py

# YUV 路径 oracle（L5/R07、padding、low-6、AVX2==scalar）
cd work/v1_2/p1_b3_review && python3 scripts/yuv_oracle.py

# Python 集成
cd /mnt/data/DV/DVTrim
python3 -B tests/native/test_api.py --lib /mnt/data/DV/work/v1_2/p1_b3_review/build_full/runtime/libdvtrim.so \
    --assets /mnt/data/DVTrim/dee_renderer_cm29/assets
python3 -B tests/test_vs.py --lib /mnt/data/DV/work/v1_2/p1_b3_review/build_full/runtime/libdvtrim.so \
    --assets /mnt/data/DVTrim/dee_renderer_cm29/assets

# legacy DEE
python3 -B tests/native/test_fixed.py
python3 -B tests/native/test_color.py \
    /mnt/data/DV/work/v1_2/p1_b3_review/build_full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o \
    --kobj /mnt/data/DVTrim/dee_renderer_cm29/assets/kobj_baseline.bin
DVTRIM_FIXED_OBJ=/mnt/data/DV/work/v1_2/p1_b3_review/build_full/CMakeFiles/dvtrim_fixed.dir/generated/cm29_fixed_data.cpp.o \
    python3 -B tests/reference/test_l5.py
python3 -B tests/reference/test_reference_cm29.py
python3 -B tests/reference/test_native12.py
python3 -B tests/reference/test_offset.py

# 打包
python3 scripts/package.py --platform source --out work/v1_2/p1_b3_review/out/pkg
python3 scripts/package.py --inspect work/v1_2/p1_b3_review/out/pkg/DVTrim-1.2.0-source.zip
```

### 12.3 审计边界

- 未修改 `DVTrim` 源码/文档/构建/测试；未 commit/push；仓库 `git status` 在审计结束时干净。
- 未重跑 cm_offline 69 次（使用 P0-6 已生成的参考输出并校验其 sha256；P0-6 运行记录 69/69 rc=0）。
- 未在 Windows 上构建/运行；M-1 为高置信推导，其余 Windows 结论均标注未实测。
- 未独立复测性能数字。
