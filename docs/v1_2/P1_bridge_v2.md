> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_bridge_v2/REPORT_p1_bridge_v2.md`。P1-B2a Bridge v2 原型（libdovi 3.3.2 读 v29+v40 全量 L2/L8，旧 ABI 保留）；未改 `DVTrim/rpu_bridge`、`DVTrim/src`、`DVTrim.py`、构建文件或 git。源码副本/头文件/测试/结果已提交在 `experiments/v1_2/p1_bridge_v2/`；`build/`、`target/` 构建产物留在工作目录。
>
> 结论标签：`[官方实测]` / `[源码推导]` / `[实验假设]` / `[尚未确认]`。

# P1-B2a：RPU Bridge v2 原型（libdovi 3.3.2 读 v29+v40 全量 L2/L8）

- 日期：2026-12-23
- 角色：实现子智能体 `p1-bridge-v2`（仅实现/验证/报告；不改正式源码、不 commit/push）
- 工作目录：`/mnt/data/DV/work/v1_2/p1_bridge_v2/`（全部写入均在此目录下）
- 依据：`DVTrim/docs/v1_2/P1_design.md` §2.2/§2.3/§2.7/§3.4；`P1_design_review.md`（L2≤8、L8≤5、位流顺序、L8 缺省 2048/128、L2 ms 13-bit signed、L8 ms 12-bit unsigned 等修正）；libdovi 3.3.2 源码。
- 标签：`[官方实测]` = 对照 dovi_tool 2.3.4 / libdovi 3.3.2 产物或本次实际运行；`[源码推导]` = 读 libdovi 3.3.2 源码；`[实验假设]` = 机制推断；`[尚未确认]` = 证据不足。

---

## 0. 结论速览

1. **Bridge v2 已实现**：在 `rpu_bridge/src/lib.rs` 追加 `DvtL2BlockV2`、`DvtL8BlockV2`、`DvtRpuInfoV2`（**444 B**）与 `dvt_rpu_parse_nal_v2`；旧 `DvtRpuInfo`（96 B）/`dvt_rpu_parse_nal` **未改动**（源文件前 184 行与仓库版本逐字节一致，`[官方实测]` 见 §1.5）。
2. **上限按复核意见改为 8/5**：`DVT_RPU_MAX_L2 = 8`、`DVT_RPU_MAX_L8 = 5`，与 libdovi `CmV29DmData::validate`（`level2_count <= 8`）/`CmV40DmData::validate`（`level8_count <= 5`）一致。`l2_overflow`/`l8_overflow` 在 `parse_unspec62_nalu` 路径下**不可达**（`[源码推导]`，§2.9）；保留为防御性标志。**未发现需要 >8/5 上限的理由**。
3. **对照验证全部 0 差异**：
   - 138 个 RPU / 142 帧语料 + 4 个自造 RPU / 6 帧；
   - 与 dovi_tool export JSON 对比：**88 RPU / 92 帧，字段差异 0**；
   - 与 `block_order_summary.json` 对比：**59 RPU / 63 帧，差异 0**；
   - 旧函数 vs v2 派生字段：**142 + 6 帧，差异 0**；
   - L8 字段存在性（length 10/12/13/19/25）：**0 违例**；
   - 错误/参数用例：**rc 与错误文本 0 差异**（仅 `_v2` 函数名前缀不同，见 §2.6）；
   - crafted 期望（no-DM / no-v40 / compressed / no-DM 尾帧）：**0 差异**。
4. **专项全部确认**（`[官方实测]`，§2.5）：未排序 L8 保持位流序 `T28→T1`；重复 L2/L8 保留不折叠（`[2081,2851,3079,2081]`、`[1,28,1]`）；L8 length=10 缺省 2048/128；L2 ms 13-bit signed（`-1` 往返）、L8 ms 12-bit unsigned（`1.0→4095`、`-0.5→1024`）；v29-only（24 帧）/ mixed（122 帧）/ no-DM（2 帧）；T16/T42/T37/T27/T48 等 target/TID 原样透传；shot/frame 多帧逐帧正确。
5. **设计字段足够**，未发现缺失。需在文档中明确 3 个语义细节：`l2_count`/`l8_count` = **已存条目数**（≤上限，overflow 时丢弃多余块）；DM id / scene_refresh 为 `u32`（超界钳到 `u32::MAX`）；L8 `length` 为 `u8`（>255 钳到 255，实际仅 10/12/13/19/25）。另：`_v2` 的参数/空 NAL/panic 错误文本带 `_v2` 前缀，**libdovi 解析错误文本与旧函数逐字一致**。
6. 交付物：本报告、`results_p1_bridge_v2.json`、`rpu_bridge/` 副本、`cm_offline_rpu.hpp`、`harness/`、`scripts/`、`tools/rpu_craft/`、`out/`（逐文件 dump、对比明细、证据表、crafted/error 输入）、`SHA256SUMS`。**未修改 `DVTrim/rpu_bridge`、`DVTrim/src`、`DVTrim.py`、构建文件或 git。**

---

## 1. 实现

### 1.1 文件与构建

| 路径 | 内容 |
|---|---|
| `rpu_bridge/src/lib.rs` | 旧 bridge（前 184 行，未改）+ v2 结构/`describe_v2`/`dvt_rpu_parse_nal_v2` + `const _: ()` 大小/偏移断言 |
| `rpu_bridge/Cargo.toml`、`Cargo.lock` | 与 `DVTrim/rpu_bridge/` **逐字节相同**（`[官方实测]`，`diff` 无输出）；`dolby_vision = "=3.3.2"` |
| `cm_offline_rpu.hpp` | C++ 镜像 `BridgeL2BlockV2`/`BridgeL8BlockV2`/`BridgeRpuInfoV2`（别名 `Dvt*BlockV2`/`DvtRpuInfoV2`）+ 全字段 `static_assert` + `dvt_rpu_parse_nal_v2` 声明 + 集成说明 |
| `harness/bridge_v2_dump.cpp` | C ABI 调用程序（`dump`/`meta`/`args`/`bench`）；同时调用旧/新函数，输出 JSON；对输出结构填哨兵以验证“失败时不写 out” |
| `scripts/build.sh` | 一键：cargo（离线）→ g++ → 造 crafted RPU → compare/evidence |
| `scripts/compare.py` | 语料对比（JSON / block_order_summary / 旧新 / crafted / 错误）；写 `results_p1_bridge_v2.json`、`out/compare_detail.json` |
| `scripts/evidence.py` | 从 dump 提取报告证据表 → `out/evidence_tables.json` |
| `tools/rpu_craft/` | libdovi 3.3.2 小工具：`no-dm` / `no-v40` / `compressed`（dovi_tool 无法从 XML 生成这些帧） |
| `out/` | `dump/<corpus>/<rpu>.json`（每文件逐帧旧/新完整输出）、`crafted/`、`errors/`、`compare_detail.json`、`evidence_tables.json`、`evidence_print.txt` |
| `build/` | `bridge_v2_dump`（~2.0 MB）、`libdvt_rpu_bridge.a`（~8.0 MB，静态库副本） |

构建：`bash scripts/build.sh`（约 10 s；`target/` 为构建产物，不列入 SHA256SUMS）。cargo 全程 `--offline`，libdovi 3.3.2 使用本机 cargo 缓存。环境：rustc/cargo 1.99.0、g++ 16.2.1、Python 3.14.10、dovi_tool 2.3.4、i7-1165G7。

### 1.2 ABI（`repr(C)`，与 C++ 镜像一致）

**`DvtRpuInfoV2`：size 444，align 4**（Rust `const` 断言 + C++ `static_assert` + 运行时 `meta` 三方一致，`[官方实测]`）

| 偏移 | 字段 | 类型 | 来源 / 语义 |
|---:|---|---|---|
| 0 | `has_dm` | u8 | `header.vdr_dm_metadata_present_flag`；0 → 其余全 0 |
| 1 | `dm_compressed` | u8 | `dm.compressed` |
| 2 | `has_v29` | u8 | `cmv29_metadata.is_some()`（容器存在） |
| 3 | `has_v40` | u8 | `cmv40_metadata.is_some()`（容器存在） |
| 4 | `has_l1` | u8 | v29 中 L1 存在（第一块） |
| 5 | `l1_count` | u8 | v29 中 L1 块数（validate 限 1） |
| 6 | `has_l5` | u8 | v29 中 L5 存在（第一块） |
| 7 | `l5_count` | u8 | v29 中 L5 块数（validate 限 1） |
| 8/10/12 | `source_min_pq` / `source_max_pq` / `source_diagonal` | u16 ×3 | base DM |
| 14/16/18 | `l1_min_pq` / `l1_max_pq` / `l1_avg_pq` | u16 ×3 | 第一块 L1 |
| 20 | `ycc_to_rgb_coef` | i16[9] | base DM |
| 40 | `ycc_to_rgb_offset` | u32[3] | base DM |
| 52 | `rgb_to_lms_coef` | i16[9] | base DM |
| 70/72/74/76 | `l5_top` / `l5_bottom` / `l5_left` / `l5_right` | u16 ×4 | 第一块 L5（`active_area_*_offset`） |
| 80 | `l2_count` | u32 | `l2[]` 中有效条目数（≤8）；非总块数，见 §1.4 |
| 84 | `l8_count` | u32 | `l8[]` 中有效条目数（≤5） |
| 88 | `l2_overflow` | u8 | 有 L2 被丢弃时置 1（当前不可达） |
| 89 | `l8_overflow` | u8 | 有 L8 被丢弃时置 1（当前不可达） |
| 92 | `affected_dm_metadata_id` | u32 | base DM（u64 来源，>u32::MAX 钳到 MAX） |
| 96 | `current_dm_metadata_id` | u32 | 同上 |
| 100 | `scene_refresh_flag` | u32 | 同上 |
| 104 | `l2` | `DvtL2BlockV2[8]` | v29 Level2，**位流顺序**（不排序） |
| 264 | `l8` | `DvtL8BlockV2[5]` | v40 Level8，**位流顺序**（不排序） |

隐式填充：`78–79`（`l5_right` 后对齐 `l2_count`）、`90–91`（`l8_overflow` 后对齐 DM id），共 4 B；C++ 侧不读填充字节。填充字节不保证被 Rust 初始化（与旧 96 B 结构相同），**不要对结构做 `memcmp`/哈希**，按字段比较。

**`DvtL2BlockV2`：size 20，align 4**

| 偏移 | 字段 | 类型 | 说明 |
|---:|---|---|---|
| 0 | `target_max_pq` | u16 | 12-bit；无 TID |
| 2/4/6/8/10 | `trim_slope` / `trim_offset` / `trim_power` / `trim_chroma_weight` / `trim_saturation_gain` | u16 ×5 | 12-bit 编码值 |
| 12 | `ms_weight` | i32 | 线上 13-bit signed（libdovi `i16`），validate `[-1,4095]` |
| 16 | `reserved` | u32 | 恒 0 |

**`DvtL8BlockV2`：size 36，align 2**

| 偏移 | 字段 | 类型 | 说明 |
|---:|---|---|---|
| 0 | `target_display_index` | u8 | 显式 TID |
| 1 | `length` | u8 | 10/12/13/19/25（>255 钳到 255） |
| 2 | `reserved0` | u16 | 恒 0 |
| 4/6/8/10/12 | `trim_slope` / `trim_offset` / `trim_power` / `trim_chroma_weight` / `trim_saturation_gain` | u16 ×5 | 与 L2 同一 12-bit 编码 |
| 14 | `ms_weight` | u16 | 12-bit unsigned `[0,4095]` |
| 16 | `target_mid_contrast` | u16 | length≤10 时为缺省 2048 |
| 18 | `clip_trim` | u16 | length≤12 时为缺省 2048 |
| 20 | `saturation_vector_field` | u8[6] | length≤13 时为缺省 128×6 |
| 26 | `hue_vector_field` | u8[6] | length≤19 时为缺省 128×6 |
| 32 | `reserved1` | u8[4] | 恒 0 |

### 1.3 语义（与设计 §3.4 对齐）

- **`has_dm == 0`**：返回全零 `DvtRpuInfoV2::default()`（与 1.1.0 `DvtRpuInfo::default()` 一致）。`has_dm == 1` 但 `vdr_dm_data` 为 `None`（实际不会发生）：`has_dm=1`、其余全零，与旧函数一致。
- **`l2`/`l8`**：分别遍历 `cmv29_metadata` 的 `blocks_ref()`、`cmv40_metadata` 的 `blocks_ref()`，只取 `Level2`/`Level8`，**保持位流顺序，不调用 `sort_blocks()`**。
- **L1/L5**：取第一块值，`l1_count`/`l5_count` 计数；`has_l1 = l1_count>0`、`has_l5 = l5_count>0`。
- **`has_v29`/`has_v40`**：容器存在标志；解析器固定把 V29 放进 `cmv29_metadata`、V40 放进 `cmv40_metadata`（`[源码推导]`，`vdr_dm_data.rs:99-107`），不存在交叉 variant。
- **DM ids / scene_refresh**：直接透传（`u64 → u32` 钳制）。
- **CRC/validate**：使用 `DoviRpu::parse_unspec62_nalu`（已做 start-code 裁剪、EPB 清除、CRC32、`validate()`）；不绕过。
- **错误**：解析错误 `{e:#}` 与旧函数一致；panic 用 `catch_unwind` 捕获；`out` **仅在成功时写入**（哨兵测试验证，`[官方实测]`）。
- **策略**：bridge 只给数据，不选 L2/L8、不发 warning（设计 §2.7）。

### 1.4 与设计草案的差异 / 澄清（需 lead 确认）

| 项 | 设计草案 | 实现 | 说明 |
|---|---|---|---|
| 上限 | 16/16 | **8/5** | 按复核意见与 validate 一致；`[源码推导]` overflow 不可达 |
| `l2_count`/`l8_count` | “全部块” | **已存条目数**（≤上限） | overflow=1 时多余块被丢弃；当前不可达，二者等价。这样 C++ `for i<count` 永不越界；C++ 应先检查 overflow |
| DM ids / scene | u32 | u32（钳制） | libdovi 为 u64；`affected` validate ≤15；`current`/`scene` 未约束，>u32::MAX 钳到 MAX（实测值仅 0/1） |
| L8 `length` | u8 | u8（>255 钳到 255） | 实际 10/12/13/19/25；钳制保持 `>10/>12/>13/>19` 的 extras 判定 |
| 错误前缀 | 与旧一致 | 解析错误一致；参数/空 NAL/panic 含 `_v2` | 空 NAL：C++ `vector.data()` 为 `nullptr` 时新旧都返回 `E_ARG`“null argument”；非空指针 + len=0 时都返回 `E_PARSE`“empty NAL” |
| 保留字段 | `reserved` 等 | 保留并恒 0 | 无顶层 `struct_size`/版本字段（见 §4） |

**未发现字段不足**：L2 全部 7 字段、L8 全部 15 字段 + length、L1/L5 首块 + 计数、容器/ID/场景、counts/overflow 均覆盖。`l2_2081_count` 可由 `raw.l2` 扫描得到（旧回归已验证一致）。

### 1.5 旧函数不变（`[官方实测]`）

- `rpu_bridge/src/lib.rs` 原文件 184 行；副本前 184 行 `diff` **无差异**。
- 旧 `DvtRpuInfo` 仍为 96 B（Rust 断言 + C++ `static_assert` + `meta` 输出）。
- 旧 `dvt_rpu_parse_nal` 与新函数同链接进 `libdvt_rpu_bridge.a`，均被 C++ harness 调用成功。
- 旧函数输出与 v2 派生字段逐帧比较：**142 帧语料 + 6 帧 crafted 全部一致**（`old_new_diffs = 0`）；包括 `l2_2081_count == v2 中 target==2081 的块数`、首个 2081 的 6 trim/ms、L1/L5/source/ycc/rgb。

---

## 2. 验证

### 2.1 语料

| 语料 | RPU | 帧 | 有 dovi_tool JSON | 有 block_order_summary | 说明 |
|---|---:|---:|---:|---:|---|
| `p1_design_review/probe/rpu` | 56 | 60 | 56 | 56 | 复核阶段 58 XML 中 `rv_l8_six`（6 L8）与 `rv_l2_ms_neg1p5` 被 dovi_tool 拒绝，无 RPU（`[官方实测]`，`logs/*` 为 exit=1） |
| `p1_design_review/probe/crafted` | 3 | 3 | 3 | 3 | 未排序 L8、重复 L2、重复 L8 |
| `p0_2`（experiments） | 12 | 12 | 12 | – | P0-2 RPU/JSON |
| `p0_2_review/rpu` | 10 | 10 | 10 | – | P0-2 复核 RPU/JSON |
| `p1_design/probe` | 7 | 7 | 7 | – | P1 设计阶段 RPU/JSON |
| `p0_2_review/probe` | 50 | 50 | – | – | 无 JSON；旧/新回归 |
| **语料合计** | **138** | **142** | **88 / 92 帧** | **59 / 63 帧** | 全部 rc=0 |
| crafted（`out/crafted`） | 4 | 6 | – | – | no-DM、no-v40、compressed、no-DM 尾帧 |

- P0-1b / `p0_1b_review` 目录下**没有 `.rpu`**（只有 XML/JSON 与 TIFF 等），故旧/新回归使用 P0-2 系列（`p0_2` 12 + `p0_2_review/rpu` 10 + `p0_2_review/probe` 50 = 72 个 RPU）加 P1 语料；`work/v1_2/p0_2_mapping` 与 `experiments/v1_2/p0_2` 的 RPU/JSON sha256 完全相同，只计一次（`[官方实测]`）。
- 对照 JSON 为复核阶段 dovi_tool 2.3.4 `export -d all=json` 产物（本点未重跑 dovi_tool；每个 JSON 的 sha256 记录在 `out/compare_detail.json` 的 `json_sha256`）。`block_order_summary.json` 为复核脚本从 libdovi 解析结果汇总的独立顺序产物。

### 2.2 与 dovi_tool JSON 对比（`[官方实测]`）

逐帧比较：`has_dm`、`dm_compressed`、`has_v29`/`has_v40`、`has_l1/l1_count/has_l5/l5_count`、source、L1 三值、ycc/rgb、L5 四值、DM ids/scene、`l2_count/l8_count/overflow`、L2 序列（target+6 trim+ms）、L8 序列（TID+length+6 trim+ms+mid+clip+satvec+huevec）。L8 JSON 按 length 省略的字段按 libdovi 缺省（2048/128）比对。

- **88 RPU / 92 帧，差异 0**（`json_field_diffs = 0`）。
- **L8 字段存在性 0 违例**：mid 仅 length>10、clip 仅 >12、satvec 仅 >13、huevec 仅 >19（JSON 键存在性与源码一致）。
- 帧数一致（`frame_count_diffs = 0`）：RPU 的 NAL 数与 JSON 帧数相同（含 4 个 shot2 两帧 RPU）。

### 2.3 与 `block_order_summary.json` 对比（`[官方实测]`）

- **59 RPU / 63 帧，差异 0**：`has_v29/has_v40/scene_refresh_flag`、L1/L5/L2/L8 计数、L2/L8 的**顺序与值**（summary 提供的字段）全部一致。
- 结论：v2 的 `l2[]`/`l8[]` 与独立汇总的位流顺序一致。

### 2.4 旧函数回归（`[官方实测]`）

- 142 语料帧 + 6 crafted 帧，旧 `DvtRpuInfo` 与 v2 派生字段 **0 差异**（`old_new_diffs = 0`）。
- 特别：`rv_dup_l2_2081`（重复 2081）旧 `l2_2081_count=2` == v2 中 target=2081 块数 2；旧 trim 取第一个 2081（slope 819）== v2 首个 2081；`rv_l2_t28_l8_t1` 等 L2 非 2081 用例旧计数 0 == v2 计数 0。
- 错误用例的 rc/错误文本见 §2.6。

### 2.5 专项验证

**L8 多块顺序（位流序）**（`[官方实测]`）

| 用例 | RPU 位流中 L8 TID 顺序 | trim_slope |
|---|---|---|
| `rv_l8_order_t49_t28_t1`（XML T49→T28→T1） | `1, 28, 49` | 819, 1638, 1229 |
| `rv_l8_order_t42_t28_t1` | `1, 28, 42` | 819, 1638, 1229 |
| `rv_l8_order_t28_t1` / `t1_t28` / `shot_t28_frame_t1` | `1, 28` | 1638, 1229 |
| `rv_l8_t16_t1` | `1, 16` | 1638, 1229 |
| `rv_l8_t1_then_t42` / `rv_l8_t42_then_t1` | `1, 42` | 1638, 1229 |
| **`rv_unsorted_l8_t28_then_t1`（crafted）** | **`28, 1`** | **1229, 1638** |
| `rv_dup_l8_t1`（crafted） | `1, 28, 1` | 1638, 1229, 1639 |

→ dovi_tool 写出时排序（TID 升序），但 **bridge 按 RPU 位流原序**输出；未排序 crafted 的 `T28→T1` 与重复 `T1` 均保留，未被重排/折叠。`[官方实测]`

**L2 顺序**（`[官方实测]`）

| 用例 | target 顺序 |
|---|---|
| `rv_l2_order_t49_t28_t1` | `2081, 2851, 3079` |
| `rv_l2_nine` | `1787, 2081, 2112, 2851, 3079` |
| `rv_l2_t16_t1` | `1787, 2081` |
| `rv_l2_t42_t1` | `2081, 2112` |
| `rv_l2_t42_t28` | `2112, 2851` |
| `rv_l2_t37_t28` | `2851, 3388` |
| **`rv_dup_l2_2081`（crafted）** | **`2081, 2851, 3079, 2081`**（slope 819,1638,1229,820） |

**L8 length 与缺省值**（`[官方实测]` + `[源码推导]`）

| 用例 | length | mid | clip | satvec | huevec | JSON 额外键 |
|---|---:|---:|---:|---|---|---|
| `rv_l8_allfields` | 10 | 2048 | 2048 | 128×6 | 128×6 | （无） |
| `rv_l8_len12` | 12 | 2253 | 2048 | 128×6 | 128×6 | mid |
| `rv_l8_len13` | 13 | 2048 | 2253 | 128×6 | 128×6 | mid, clip |
| `rv_l8_len19` | 19 | 2048 | 2048 | 141×6 | 128×6 | +satvec |
| `rv_l8_len25` | 25 | 2458 | 2253 | 141×6 | 154×6 | +huevec |
| `rv_l8_extras` | 25 | 2458 | 2253 | 141×6 | 154×6 | +huevec |

→ 缺省为 **2048/128**（非 0），v2 与 JSON 缺省一致；`l8_count` 覆盖全部 length。`[官方实测]`

**ms_weight 符号/位宽**（`[官方实测]`）

| 用例 | L2 ms（i32） | L8 ms（u16） |
|---|---:|---:|
| `rv_l2_ms_minus1` | **-1** | – |
| `rv_l2_ms_neg0p5` | 1024 | – |
| `rv_l8_ms1p0` | – | **4095** |
| `rv_l8_ms_neg0p5` | – | **1024** |
| `rv_l2_allfields` / `rv_l8_allfields` | 3072 | 3072 |

→ L2 可表达 `-1`（13-bit signed）；L8 为 12-bit unsigned（`1.0→4095`、`-0.5→1024`）。`[官方实测]`

**L8 与 L2 六字段同编码**：`rv_l2_allfields` 与 `rv_l8_allfields` 的 6 个 trim 完全相同（`1393, 2908, 1676, 2662, 2867, 3072`）。`[官方实测]`

**容器组合**（`[官方实测]`，148 帧）

| 组合 | 帧数 | 例子 |
|---|---:|---|
| `v29=1, v40=1` | 122 | 绝大多数 dovi_tool 生成用例 |
| `v29=1, v40=0` | 24 | `p0_2_review_probe` 23 帧（CM2.9-only）+ crafted `no_v40` |
| `v29=0, v40=0` | 2 | crafted `no_dm`、`no_dm_tail` 第 3 帧 |
| `v29=0, v40=1` | **0** | 不可产生：解析器总是先解析 v29（`[源码推导]`） |

- `has_v29` 在所有 `has_dm=1` 帧均为 1（146/146），信息量有限但按设计保留。`[源码推导]` + `[官方实测]`
- v40 仅在剩余 ≥56 bit 时解析（`[源码推导]`，`vdr_dm_data.rs:103`）；`p0_2_review_probe` 的 23 个 CM2.9-only RPU 正确给出 `has_v40=0`、`l8_count=0`。`[官方实测]`
- L1/L5 计数分布：`{0: 2, 1: 146}`；libdovi validate 限制 L1/L5 各 ≤1，**有效 RPU 中不存在重复 L1/L5**；`l1_count`/`l5_count` 为未来/异常预留。`[源码推导]` + `[官方实测]`

**shot/frame 多帧**（`[官方实测]`）

| 用例 | frame 0 | frame 1 |
|---|---|---|
| `rv_shot2_l8_t28` | L8 T28(1229) | L8 T28(1229) |
| `rv_shot2_l8_t28_frame1_t28` | L8 T28(1229) | L8 T28(1638) |
| `rv_shot2_l8_t28_frame1_t1` | L8 T28(1229) | L8 **T1(1638), T28(1229)**（位流序） |
| `rv_shot2_l2_t28_frame1_t1` | L2 2851(1229) | L2 **2081(1638), 2851(1229)** |

→ 每帧独立、位流序；shot 块铺到每帧、frame 覆盖同 target/TID 的行为在 RPU 层可见。

**target/TID 透传**（`[官方实测]`）：L2 target `1787/2112/3388`（T16/T42/T37）与 L8 TID `16/42/37/27/48` 全部原样进入 v2（如 `rv_l8_t48_only`→TID 48、`rv_l2_t37_only`→target 3388）；L2+L8 混合（`rv_l2_t42_l8_t1`、`..._swapped`）两者均保留。bridge 不做白名单/选择。

**crafted（`[官方实测]`）**

| 文件 | 构造 | v2 结果 |
|---|---|---|
| `no_dm.rpu` | 清 `vdr_dm_metadata_present_flag`、丢 DM | 全零（`has_dm=0`、`has_v29=0`、`has_v40=0`、counts 0） |
| `no_v40.rpu` | 丢 `cmv40_metadata` | `has_dm=1, has_v29=1, has_v40=0, l2_count=1, l8_count=0`，base/L2 保持 |
| `compressed.rpu` | `reserved_zero_3bits=1`、`compressed=true` | `dm_compressed=1`，base/source=0（线上无 base），L1/L2/L8 保持 |
| `no_dm_tail.rpu` | `rv_shot2_l8_t28` 2 帧 + no-DM 帧 | 帧 0/1 正常，帧 2 全零 |

→ `has_dm==0` 的 default 路径、`has_v40==0`、`dm_compressed==1` 均按预期；旧函数与 v2 在这些用例上也一致。

### 2.6 错误与参数（`[官方实测]`）

| 输入 | 旧 rc / 文本 | v2 rc / 文本 | 结论 |
|---|---|---|---|
| 空 NAL（C++ 空 vector → `data()==nullptr`） | -1 `dvt_rpu_parse_nal: null argument` | -1 `dvt_rpu_parse_nal_v2: null argument` | 语义一致（仅函数名） |
| 非空指针 + len=0（`args` 模式） | -2 `dvt_rpu_parse_nal: empty NAL` | -2 `dvt_rpu_parse_nal_v2: empty NAL` | 语义一致 |
| null nal / null out | -1 | -1 | 一致；out 未被写 |
| 截断 40 B | -2 `Invalid RPU last byte: 2` | 同左 | 逐字一致 |
| CRC 损坏 | -2 `RPU CRC32 does not match the data. Received: 2521155210, expected 1051073186` | 同左 | 逐字一致 |
| 错误起始字节 | -2 `Invalid RPU data start bytes\n[0, 1, 2, 3, 4]` | 同左 | 逐字一致 |
| 过短（5 B） | -2 `Invalid RPU length: 5` | 同左 | 逐字一致 |
| 垃圾 43 B | -2 `Invalid RPU last byte: 39` | 同左 | 逐字一致 |

- 有效 RPU 后跟空 NAL：帧 0 成功，帧 1 返回上述空 NAL 错误（逐帧独立，索引不偏移）。
- 错误时 `out` 保持哨兵值（未写）；成功时完整写入。
- 未测试：`_E_PANIC`（无法在正常输入上触发）；`nal` 指针无效/越界属 UB，不在测试范围。

### 2.7 未覆盖的拒绝用例（`[官方实测]` 引用复核）

- 6 个 L8 / 9 个 L2：dovi_tool 2.3.4 拒绝（复核报告 §2.3：`There must be at most 5 L8 metadata blocks`）；`rv_l8_six`、`rv_l2_ms_neg1p5` 在 `probe/logs/` 中 `generate_exit=1`，无 RPU。libdovi 3.3.2 的 writer 也调用 `validate()`（`[源码推导]`，`dovi_rpu.rs:251`），因此无法用 libdovi 造出 >8 L2 / >5 L8 的 CRC 有效 RPU。
- L2 `ms_weight=-1.5`（编码值 -1024）：dovi_tool 拒绝（复核报告 §2.3，`ms_weight >= -1`）。
- 结论：本 bridge 的 `l2_overflow`/`l8_overflow` 与越界 ms **在 `parse_unspec62_nalu` 路径下不可达**；当前实现按“防未来 libdovi 放宽”保留。`[源码推导]`

### 2.8 性能与大小（`[官方实测]`，release，3 次取最小，2000 iters）

| 用例 | NAL 数 | v2 ns/NAL | 旧 ns/NAL | v2/旧 |
|---|---:|---:|---:|---:|
| `rv_l8_allfields` | 1 | 1354 | 1318 | +2.7% |
| `rv_l2_allfields` | 1 | 1328 | 1298 | +2.3% |
| `rv_l2_order_t49_t28_t1` | 1 | 1602 | 1543 | +3.8% |
| `rv_l8_len25` | 1 | 1504 | 1426 | +5.5% |
| `rv_l2_nine` | 1 | 1614 | 1554 | +3.8% |
| `rv_shot2_l8_t28_frame1_t1` | 2 | 1395 | 1359 | +2.7% |

- v2 每 NAL 约 **1.3–1.6 µs**（含 libdovi 解析/CRC/validate；L8 多/长时略高）；相对旧函数开销约 **+2.3%～+5.5%**（额外 L8/计数提取 + 机器波动；同一文件跨次运行波动可达 ~±10%）。解析本身占绝对主导。`[官方实测]`
- 结构大小：`DvtRpuInfoV2` 444 B（旧 96 B）；`DvtL2BlockV2` 20 B；`DvtL8BlockV2` 36 B。静态库 ~8.0 MB、harness ~2.0 MB（未 strip）。`[官方实测]`

---

## 3. 与 1.1.0 C++ 的衔接（本点不实现 C++ 侧）

### 3.1 `cm_offline_rpu.hpp`

- 独立头（只含 `<cstddef>`/`<cstdint>`），**不依赖** `cm29_types.hpp`/`cm29_rpu.hpp`；可直接放入 `DVTrim/src/`。
- 命名空间 `dvtrim::offline`：`BridgeL2BlockV2`/`BridgeL8BlockV2`/`BridgeRpuInfoV2`，并给出别名 `DvtL2BlockV2`/`DvtL8BlockV2`/`DvtRpuInfoV2`；`kBridgeMaxL2=8`、`kBridgeMaxL8=5`；状态码 `kBridgeOk/EArg/EParse/EPanic`。
- 全部字段 `static_assert(sizeof/offsetof)`；与 Rust `const` 断言同一组字面量，**编译通过即证明布局一致**（本次 g++ 16.2.1 `-Wall -Wextra` 无告警）。运行时 `bridge_v2_dump meta` 再次输出相同 size/offset（`results_p1_bridge_v2.json.abi`）。
- 文件末尾声明 `extern "C" int dvt_rpu_parse_nal_v2(const uint8_t*, size_t, dvtrim::offline::BridgeRpuInfoV2*, char*, size_t);`（与旧 `cm29_rpu.cpp` 中 `dvt_rpu_parse_nal` 的声明方式一致）。

### 3.2 `cm_offline_rpu.cpp` 未来切换步骤（建议）

1. `#include "cm_offline_rpu.hpp"`；删除/不引入旧 `BridgeRpuInfo` 依赖（DEE 的 `cm29_rpu.cpp` 保持原样，继续用旧符号）。
2. 逐 NAL（复用 `split_annexb_nals`，空 NAL 不跳过）：
   ```cpp
   dvtrim::offline::BridgeRpuInfoV2 raw{};
   char err[1024] = {0};
   const int rc = dvt_rpu_parse_nal_v2(nal.data(), nal.size(), &raw, err, sizeof err);
   if (rc != 0) throw std::runtime_error("RPU frame " + std::to_string(k) + ": " + err);
   if (raw.l2_overflow || raw.l8_overflow)  // 当前不可达；防御
       throw std::runtime_error("RPU frame " + std::to_string(k) + ": too many L2/L8 blocks");
   ```
   与 1.1.0 `parse_one_nal` 的错误风格一致（`RPU frame <k>: <bridge message>`）。
3. `raw.has_dm == 0` → 走 1.1.0 的 no-DM 继承规则（继承上一帧完整有效元数据；首帧无 DM 报错）；`raw.has_dm == 1` 时直接映射：
   - base：`source_*`、`ycc_*`、`rgb_*`、`dm_compressed`、`affected/current_dm_metadata_id`、`scene_refresh_flag`；
   - `has_l1`/`l1_*`/`l1_count`、`has_l5`/`l5_*`/`l5_count`（首块语义与 1.1.0 相同）；
   - `l2[0..l2_count]` → `OfflineL2Block{target_max_pq, 6 trims}`（**保持顺序，不排序**）；
   - `l8[0..l8_count]` → `OfflineL8Block{target_display_index, length, 6 trims, target_mid_contrast, clip_trim, saturation_vector_field[6], hue_vector_field[6]}`（**保持顺序，不排序**）。
4. 选择算法（§2.2）在 `cm_offline_select` 做：L2 扫描 target `2081/2851/3079`（旧 `l2_2081_count` 由 `std::count_if(raw.l2, target==2081)` 替代）；L8 用 `l8[0].target_display_index` 锁定；extras 判定用 `length > 10/12/13/19` + 与 2048/128 比较；warning 由上层按 §2.7 发出。
5. `has_v29 == 0` 时视为无 L1/L2/L5；`has_v40 == 0` 时无 L8（`l8_count==0` 已足够，二者冗余但可用于诊断）。
6. DEE legacy 不动：`cm29_rpu.cpp` 仍调 `dvt_rpu_parse_nal`，两符号共存于同一静态库。

### 3.3 注意

- **不要**对 `BridgeRpuInfoV2` 做 `memcmp`/整结构哈希（有 4 B 隐式填充）。
- 只读 `l2[0..l2_count)`、`l8[0..l8_count)`；数组其余槽位为 0，但不应依赖。
- `l2_count`/`l8_count` 是“已存数”而非总数；当前 8/5 上限下与总数等价。
- `dvt_rpu_parse_nal_v2` 的 `_E_ARG` 是调用方错误（null 指针），`_E_PARSE` 携带 libdovi 文本；`_E_PANIC` 原样透出。
- 头文件里的 `DvtRpuInfoV2` 别名与 Rust 同名，便于对照。

---

## 4. 未确认 / 风险 / 建议

1. **`l2_overflow`/`l8_overflow` 不可达**：libdovi validate 8/5 已强制；若未来放宽，v2 会截断并置位。C++ 必须检查 overflow 后再遍历（已写入头文件注释与 §3.2）。`[源码推导]`
2. **`has_v29` 恒 1（DM 存在时）**：`cmv29_metadata` 总是 `Some`；该字段目前只用于“无 DM / 异常”诊断，不能区分“v29 有内容”。若 lead 想区分“v29 存在但为空”，需另加 `v29_block_count`（当前未加，L1/L2/L5 计数可间接判断）。`[源码推导]`
3. **u32 钳制**：`current_dm_metadata_id`/`scene_refresh_flag` 在 libdovi 未校验，理论上可 >u32::MAX；v2 钳到 `u32::MAX`。实测值仅 0/1；若未来需要精确大值，应改为 u64（ABI 变更）。`[尚未确认]`（是否需要）
4. **L8 `length` >255**：u8 钳制；实际仅 10/12/13/19/25。若未来出现 >255 的合法块，需改 u16。`[尚未确认]`
5. **无顶层版本/`struct_size` 字段**：444 B 固定布局；未来扩展需新增 v3 或使用块内 `reserved`。建议 lead 在集成时决定是否加 `struct_size`（本点未加，避免偏离设计）。`[尚未确认]`
6. **错误文本**：解析错误与旧函数逐字一致；参数/空 NAL/panic 文本带 `_v2`。若验收要求“完全相同的字符串”，需改文案（不推荐，函数名有诊断价值）。
7. **6 L8 / 9 L2 / ms=-1.5 的拒绝**：未在本点重造（libdovi writer 也 validate）；引用复核阶段 dovi_tool 拒绝结果 + 源码。`[官方实测]`（复核）/`[源码推导]`（writer）
8. **未测试 `_E_PANIC`**；未做 fuzz/任意字节流；未验证跨平台 ABI（仅 Linux x86-64 g++/Rust）。
9. **性能**：仅单机 release 微基准；未测多帧长流/多线程（bridge 无全局状态，天然线程安全，但未实测）。
10. **设计字段**：未发现不足；`l2_count` 语义（已存数）与 u32 钳制建议写入 `P1_design.md` §3.4 的“实现注记”。

---

## 5. 复现

```sh
cd /mnt/data/DV/work/v1_2/p1_bridge_v2
bash scripts/build.sh
# 或分步：
cargo build --offline --release --manifest-path rpu_bridge/Cargo.toml --target-dir "$PWD/target"
g++ -std=c++17 -O2 -Wall -Wextra -I . -I /mnt/data/DV/DVTrim/src \
    harness/bridge_v2_dump.cpp target/release/libdvt_rpu_bridge.a -lpthread -ldl -lm -o build/bridge_v2_dump
./build/bridge_v2_dump meta
./build/bridge_v2_dump dump /mnt/data/DV/work/v1_2/p1_design_review/probe/rpu/rv_l8_order_t49_t28_t1.rpu
./build/bridge_v2_dump args
./build/bridge_v2_dump bench <rpu> 2000
python3 scripts/compare.py
python3 scripts/evidence.py
sha256sum -c SHA256SUMS
```

`build.sh` 会重建 `out/crafted/*`（libdovi 写出）与全部 `out/dump/`、`results_p1_bridge_v2.json`。`out/dump/` 为每文件逐帧完整旧/新输出（可单独检查任意字段）。

---

## 6. 文件清单

| 文件 | 说明 |
|---|---|
| `REPORT_p1_bridge_v2.md` | 本报告 |
| `results_p1_bridge_v2.json` | 机器可读：ABI size/offset、对比汇总、`per_rpu`（每 RPU 逐帧完整 v2 结构）、stats、错误/参数/bench、crafted |
| `cm_offline_rpu.hpp` | C++ 镜像 + `static_assert` + ABI 声明 + 集成说明 |
| `rpu_bridge/src/lib.rs` | 旧 bridge + v2 实现（仅追加） |
| `rpu_bridge/Cargo.toml`、`Cargo.lock` | 与仓库一致 |
| `harness/bridge_v2_dump.cpp` | C ABI 调用/对比程序 |
| `scripts/build.sh`、`compare.py`、`evidence.py` | 构建/对比/证据提取 |
| `tools/rpu_craft/` | libdovi 造 no-DM / no-v40 / compressed RPU |
| `out/compare_detail.json` | 每文件/帧的对比明细（JSON sha256、diffs） |
| `out/evidence_tables.json` | 报告表格的机器可读版 |
| `out/crafted/*.rpu` | no_dm / no_v40 / compressed / no_dm_tail |
| `out/errors/*` | 空/截断/CRC/起始字节等错误输入 |
| `out/dump/**` | 每个 RPU 的逐帧旧/新完整 dump |
| `build/` | `bridge_v2_dump`、`libdvt_rpu_bridge.a` |
| `SHA256SUMS` | 全部交付物（不含 `target/`、`SHA256SUMS` 自身）的 sha256 |

**未修改**：`DVTrim/rpu_bridge`、`DVTrim/src`、`DVTrim.py`、构建文件、`DVTrim/docs`、git（`git status --porcelain` 为空，HEAD 仍 `82bbbe2`）。未 commit/push。
