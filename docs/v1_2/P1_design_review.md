> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_design_review/REPORT_p1_design_review.md`。独立复核 P1-A 设计的 10 条事实性声明；材料（`results_p1_design_review.json`、`SHA256SUMS`、`scripts/`（不含 Rust `target/`）、`probe/`）已提交在 `experiments/v1_2/p1_design_review/`。
>
> **复核结论**：10 条关键声明全部 confirmed；需修正：65³ LUT 块起点 `0x11c44a0`（含 31 B 头）/payload `0x11c44bf`；参考 XML 必须扁平化 shot/frame + 保留 RPU 顺序；官方对非 `{1,28,49}` target 会使用 L8/L2 trim（用户决策 ② 为有意偏差）；bridge max 8/5；L2 优先级措辞等。详见本报告 §0/§3/§4。

# DVTrim 1.2.0 阶段 1（P1-A）设计报告独立复核：事实性核验

- 复核日期：2026-12-23
- 复核角色：独立复核子智能体 `p1-design-review`（不参与设计；只读源码/二进制/数据，只在 `work/v1_2/p1_design_review/` 写入）
- 被复核报告：`/mnt/data/DV/work/v1_2/p1_design/REPORT_p1_design.md`（sha256 `9680de94…57d3a10`）
  - 仓库副本 `DVTrim/docs/v1_2/P1_design.md`（sha256 `0edd3b32…123e987`）= 工作副本 + 6 行“用户决策（19:27）/仓库记录说明”头，正文一致；本复核以工作副本正文为准。
- 约束：未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建文件、`DVTrim/docs`、git；未 commit/push。未使用 DEE 数学，只调用现有 1.1.0 库观察其 RPU 策略。
- 标签：`[官方实测]` = 本复核实际运行 dovi_tool / cm_offline / 1.1.0 库得到；`[源码推导]` = 读 libdovi 3.3.2 / 1.1.0 源码；`[实验假设]` = 机制推断；`[尚未确认]` = 证据不足。

---

## 0. 结论速览

1. **10 条关键事实性声明全部 `confirmed`**；其中第 9 条“偏移”措辞需修正（0x11c44a0 是含 31 字节头的**块起点**，payload 在 0x11c44bf），第 2/3/5/7 条有精度或范围补充。**没有 refuted 的核心事实声明。**
2. **L8 多块顺序**：`[源码推导]` + `[官方实测]` 确认 dovi_tool 按 `(level,target)` 排序写出，L8 为 TID 升序；原始 XML 文档顺序不可从 RPU 恢复；libdovi `parse` 不排序、保持位流顺序。用 libdovi 写出的“未排序/重复”RPU 证明：RPU 位流中“第一个 L8 块”可以不是最小 TID（构造了 T28→T1），且 dovi_tool export 原样保留。**设计报告“按 RPU 位流顺序、参考 XML 保留 RPU 顺序”正确且必要。**
3. **但参考 XML 重建还有一个设计报告未点明的必要条件**：必须把 shot/frame **扁平化到同一作用域**。`[官方实测]` shot T28=0.4 + frame T1=0.2 时，原始 XML 让 cm_offline 选 T28（0.4，日志 `targetId=28`），而同一 XML 生成的 RPU 顺序是 T1→T28，DVTrim 按 RPU 顺序会选 T1（0.2）。按 RPU 顺序重建的参考 XML（T1 在前）才与 DVTrim 一致。
4. **发现一项设计层面的重要偏差**：官方 cm_offline 并不把 `{1,28,49}` 以外的 target 当作“不可用”。`[官方实测]` L2 T42（108 nit）、T37（2000 nit）单独存在时均输出 0.4；T42 与 T28/T49 并存时 T42 优先（与 XML 顺序无关）；T16（48 nit）也参与并产生与 T1 同 trim 不同的输出；任何 L2（含未知 target）都会禁用 L8。**L8 的 TID 白名单 `{1,28,49}` 更明显偏窄**：TID16/27/37/42/48 的 L8 trim 都被官方应用（TID27/48 是标准 600/1000-nit target ID）。按用户决策 ② 的“未知→中性”是对官方的**有意偏差**，需在文档/验收矩阵中明确；且 L2“未知+已知并存”时设计当前不会发 warning（静默偏差）。建议先明确“未知 target/TID”的定义（是“不在 {1,28,49}”还是“没有对应 TargetDisplay”）。
5. 其余：TID 映射非单射（TID27/28→2851、TID48/49→3079、TID16/18/21→1787、TID42→2112）；L2 `ms_weight` 13-bit signed 但 libdovi validate 只接受 `[-1,4095]`；L8 `ms_weight` 12-bit unsigned `[0,4095]`；libdovi validate 上限 L2=8、L8=5，设计 bridge 的 16 上限导致 overflow 标志实际不可达；v29 在 DM 存在时总是 Some。
6. 1.1.0 的 R05 行为、无 L5 夹取、只读 v29 均 `[官方实测]`/`[源码推导]` 确认。65³ LUT 的 sha256、大小、31 字节头与 PQ 表 932/944/1025 均核对通过。`norm_scale=0x37800080` 精确等于 float32(1/65535)。输出量化 FMA vs 两步在 LUT 值、200 万随机、定向半整数边界共约 460 万个样本上 0 差异。

---

## 1. 复核环境、工具与输入

| 项 | 值 |
|---|---|
| dovi_tool | 2.3.4，`/home/shad/.local/bin/dovi_tool`，sha256 `92bd2591…804239` |
| libdovi 源码 | `dolby_vision` 3.3.2（`~/.cargo/registry/src/index.crates.io-*/dolby_vision-3.3.2`） |
| cm_offline | 6.0.0-alpha1，`/mnt/data/DV/extracted/cm_offline`，sha256 `9d77554a…485a437` |
| 1.1.0 库 | `DVTrim/build/v110-runtime/libdvtrim.so`，`dvt_version()=="1.1.0"` |
| cm_offline 输入 | P0-1b `input/small.tif`（64×64 RGB16），sha256 `5d252c9c…9ab8afd` |
| P0-1b 参考 | refNeutral `0aa7f6dd…38e093`；refLiftTwo `b89b5b45…50e7d91a`；refLiftFour `23ddfecb…ed478125` |
| 复核 harness | `scripts/rpu_harness`（Rust，`dolby_vision =3.3.2`，`cargo build --offline --release`） |

说明：dovi_tool 二进制不内嵌 libdovi 版本字符串；其排序、校验报错（`There must be at most 5 L8 metadata blocks`）、JSON 结构与 libdovi 3.3.2 源码一致，按 3.3.2 语义对照。`[源码推导]`

**输入 XML 来源**：本复核**新写**了 `probe/xml/rv_*.xml`（模板结构取自 P0-1b XML 的 schema `dvmd/5_1_0`，但未逐字复用 P0-1b 用例）；XML/RPU/JSON 的 sha256 见 `SHA256SUMS`。命令：

```sh
dovi_tool generate -x probe/xml/<case>.xml -o probe/rpu/<case>.rpu
( cd probe/json && dovi_tool export -d all=json=<case>.json ../rpu/<case>.rpu )   # 2.3.4 写出文件名带 "json=" 前缀
```

---

## 2. 逐项证据

### 2.1 L8 多块顺序（重点）— `[源码推导]` + `[官方实测]`

**源码**（libdovi 3.3.2）：
- `extension_metadata/mod.rs:48-53`：`update_extension_block_info()` 先 `set_num_ext_blocks` 再 `sort_blocks()`；`add_block()`/`remove_level()` 都调用它。
- `sort_key`：L2 `(2, target_max_pq)`（`level2.rs`）；L8 `(8, target_display_index)`（`level8.rs`）。
- `DmData::parse`（`extension_metadata/mod.rs:112-134`）按位流 `push`，**不排序**；`parse_unspec62_nalu` 只做 CRC/validate。
- `vdr_dm_data.rs`：`replace_metadata_block` → `replace_level2_block`/`replace_level8_block`（按 target 原地替换，再 `update_extension_block_info`）；`generate.rs:155-185` 每帧先铺 shot 块、再应用 frame edit。

**dovi_tool 生成（新 XML）**：

| 用例 | XML L8 文档顺序（TID=lift） | RPU 中 L8（TID, slope, offset） |
|---|---|---|
| `rv_l8_order_t49_t28_t1` | T49=0.4, T28=0.2, T1=0.6 | **T1(819,3277), T28(1638,2458), T49(1229,2867)** |
| `rv_l8_order_t42_t28_t1` | T42=0.4, T28=0.2, T1=0.6 | **T1(819), T28(1638), T42(1229)** |
| `rv_l8_order_t28_t1` | T28=0.4, T1=0.2 | **T1(1638), T28(1229)** |
| `rv_l8_order_t1_t28` | T1=0.2, T28=0.4 | T1(1638), T28(1229) |
| `rv_l8_dup_t28` | T28=0.4, T28=0.2 | 仅 1 个 T28(1638)（后者生效） |
| `rv_l8_shot_t28_frame_t1` | shot T28=0.4, frame T1=0.2 | T1(1638), T28(1229) |
| `rv_shot2_l8_t28` | shot T28=0.4, 2 帧 | f0 T28(1229)，f1 T28(1229) |
| `rv_shot2_l8_t28_frame1_t28` | shot T28=0.4, frame1 T28=0.2 | f0 T28(1229)，f1 T28(1638) |
| `rv_shot2_l8_t28_frame1_t1` | shot T28=0.4, frame1 T1=0.2 | f0 T28；f1 T1(1638)+T28(1229) |

→ dovi_tool 写出前确实排序；L8 按 TID 升序；同 TID 重复被折叠为后者；shot 块铺到每帧、frame 同 TID 覆盖、不同 TID 合并。原始 XML 顺序（如 T49→T28→T1）无法从 RPU 恢复。`[官方实测]`

**libdovi 解析保持位流顺序 + 原始 RPU 可含未排序/重复块**（`scripts/rpu_harness`，用 libdovi 3.3.2 写 RPU）：
- `rv_unsorted_l8_t28_then_t1.rpu`：从 `rv_l8_order_t28_t1.rpu` 交换两个 L8 位置（不排序、只修 num_ext_blocks）；`dovi_tool export` 输出 **L8 顺序 T28(1229) → T1(1638)**，未被重排。`[官方实测]`
- `rv_dup_l2_2081.rpu`：在 v29 末尾追加重复的 2081 L2（slope+1）；export 输出 `… L5, L6, L2(2081,820)`，重复块保留在末尾。`[官方实测]`
- `rv_dup_l8_t1.rpu`：在 v40 末尾追加重复 L8 T1（slope+1）；export 输出 `L3, L8(T1,1638), L8(T28,1229), L9, L11, L254, L8(T1,1639)`。`[官方实测]`
- 结论：`parse` 保持位流顺序；raw RPU 中“第一个 L8 块 TID”可以不是最小 TID；同 TID 重复在原始 RPU 中可观察（后者生效需按扫描顺序）。`[官方实测]`

**cm_offline 的“第一个 L8 块 TID”**（XML 文档顺序，shot 先于 frame）：
- 日志 `CM29ParamsBuilder: N Level8 trims found at frame 0, using trims for targetId=X` 直接给出锁定 TID：`rv_l8_order_t1_t28`→1；`rv_l8_order_t28_t1`→28；`rv_l8_shot_t28_frame_t1`→**28**（shot 先扫）；`rv_l8_t16_t1`→16；`rv_l8_t42_then_t1`→42。`[官方实测]`
- 输出：T1 先→0.2（`b89b5b45`）；T28 先→0.4（`23ddfecb`）；T16 先→0.4；T42 先→0.4。`[官方实测]`

**结论**：
1. 设计报告“RPU 位流顺序”规则**必要且正确**：dovi_tool 生成的 RPU 中它等价于“最低 TID”，但对任意编码器的未排序 RPU 必须按位流首块。`[官方实测]`
2. “原始 XML 文档顺序不可恢复”成立。`[官方实测]`
3. “参考 XML 重建必须保留 RPU 顺序”成立，**且必须扁平化 shot/frame**；否则 shot+frame 混合 TID 用例会不一致（见 §2.5/§4）。`[官方实测]`

### 2.2 TID 推断与 L2 排序 — `[源码推导]` + `[官方实测]`

- `ExtMetadataBlockLevel2` 字段：`target_max_pq + trim_slope/offset/power/chroma_weight/saturation_gain/ms_weight`，**无 TID**；`ExtMetadataBlockLevel8` 有显式 `target_display_index`。`[源码推导]`
- `nits_to_pq_12_bit`（libdovi `utils.rs`，ST2084 常量）：48→1787、100→2081、108→2112、600→2851、1000→3079、2000→3388。`[源码推导]`
- `rv_l2_order_t49_t28_t1`：XML T49=0.4、T28=0.2、T1=0.6 → RPU L2 **target 2081(819), 2851(1638), 3079(1229)**，按 target 升序。`[官方实测]`
- `rv_l2_dup_t1`（T1 0.4→0.2）→ 单个 2081(1638)，后者生效；`rv_l2_dup_t28_shot_frame`（shot 0.4, frame 0.2）→ 单个 2851(1638)，frame 覆盖 shot。`[官方实测]`
- `rv_l2_nine`：9 个 TargetDisplay（1,16,18,21,27,28,42,48,49）→ 仅 5 个不同 L2 target：**1787, 2081, 2112, 2851, 3079**（按 target 排序），说明同 peak nits 的 TID 被折叠。`[官方实测]`
- 结论：L2 顺序 target 升序；dovi_tool 折叠同 target 重复；原始 RPU 可含重复（§2.1）。`[官方实测]`

**补充（精度）**：L2 的 TID 推断是**多对一**：TID27/28 都→2851；TID48/49 都→3079；TID16/18/21 都→1787；TID42→2112。因此“TID 由 target_max_pq 推断”应表述为“由 target code 推断名义 TID”，不能据此还原真实 TID。`[源码推导]`

### 2.3 L8Trim 编码、缺省值、长度 — `[源码推导]` + `[官方实测]`

- XML parser 的 `parse_level2_trim` 与 `parse_level8_trim` 对 6 个字段的公式**逐字相同**（lift/gain/gamma→slope/offset/power；chroma/sat/ms→*2048+2048，clamp 4095）；L8Trim[0:6] ↔ L2 Trim[3:9]。`[源码推导]`
- 实测：`rv_l8_allfields`（L8Trim 0.4 0.1 0.2 0.3 0.4 0.5）与 `rv_l2_allfields`（L2 Trim `0 0 0 0.4 0.1 0.2 0.3 0.4 0.5`）得到**完全相同**的六值：`1393, 2908, 1676, 2662, 2867, 3072`。`[官方实测]`
- lift→(slope,offset)：0.2→(1638,2458)；0.4→(1229,2867)；0.6→(819,3277)。`[官方实测]`
- `ms_weight`：L2 解析 13-bit signed（>4095 减 8192），但 `validate` 只接受 `[-1,4095]`；L8 为 12-bit unsigned，`validate` `[0,4095]`。实测：L8 ms=1.0→4095，ms=-0.5→1024；L2 ms=-0.5→1024，L2 ms=-1.00048828125→**-1**（负值可往返）；L2 ms=-1.5 被 dovi_tool 拒绝（`ms_weight >= -1`）。`[官方实测]`
- L8 `Default`：`target_mid_contrast/clip_trim=2048`，`satvec/huevec=128`，六 trim=2048；`parse` 用 `..Default::default()`。文件头注释 “fields parsed default to zero” 是陈旧表述。`[源码推导]`
- 长度与字段（harness inspect，RPU 中实际值）：

| length | mid | clip | satvec[0..5] | huevec[0..5] | JSON 额外字段 |
|---:|---:|---:|---|---|---|
| 10 | 2048 | 2048 | 128×6 | 128×6 | 无 |
| 12 | 2253 | 2048 | 128×6 | 128×6 | mid |
| 13 | 2048 | 2253 | 128×6 | 128×6 | mid, clip |
| 19 | 2048 | 2048 | 141×6 | 128×6 | +satvec |
| 25 | 2458 | 2253 | 141×6 | 154×6 | +huevec |

→ 设计报告的 extras 阈值（`>10` mid、`>12` clip、`>13` satvec、`>19` huevec）与源码/实测一致；`length=10` 缺省为中性 2048/128 而非 0。`[官方实测]`

- 上限：libdovi `CmV40DmData::validate` 要求 `level8_count <= 5`；`CmV29DmData` 要求 `level2_count <= 8`。`rv_l8_six`（6 个 L8）被 dovi_tool 拒绝：`There must be at most 5 L8 metadata blocks`。`[官方实测]`
- L8 extras（mid/clip/vectors）在 RPU 中存在且被 libdovi 解析；CM2.9 下忽略（P0-1b 已实测）。`[官方实测]`（本复核只核对存在/默认值）

### 2.4 Bridge v29/v40 — `[源码推导]` + `[官方实测]`

- 当前 `rpu_bridge/src/lib.rs:102` 只匹配 `DmData::V29(v29)`；只统计/保存第一个 target 2081 L2；不读 v40、不暴露 L8。`[源码推导]`
- `CmV29DmData::ALLOWED_BLOCK_LEVELS=[1,2,4,5,6,255]`；`CmV40DmData=[3,8,9,10,11,254]`。`[源码推导]`
- L8-only 用例（`rv_l8_only`、`rv_l8_tid42`、`rv_l8_t42_then_t1`）：v29 = `[L1,L5,L6]`（无 L2）；v40 = `[L3,L8,L9,L11,L254]`。`[官方实测]`
- L2-only：v29 = `[L1,L2…,L5,L6]`；v40 = `[L3,L9,L11,L254]`。混合（`rv_l2_t28_l8_t1`）：v29 有 L2(2851)，v40 有 L8(T1)。`[官方实测]`
- 解析路径：`vdr_dm_data_payload` 先 `DmData::parse::<CmV29DmData>`（总是 `Some`），再在 `available() >= 56` 时解析 v40。`[源码推导]`
- 结论：新 bridge 必须读 `cmv40_metadata`；L8 只在 v40；旧 `dvt_rpu_parse_nal`/`DvtRpuInfo` 可保持不变。`[源码推导]`
- 注意：v40 中 L3/L9/L11 是 dovi_tool/XML 默认生成路径的产物，L254 是 libdovi validate 强制；其他编码器的 v40 块集合可能不同。v29 在 DM 存在时几乎总是存在（`has_v29` 基本恒为 1）。`[源码推导]`

### 2.5 1.1.0 冲突、无 L5 夹取、shot+frame — `[官方实测]` + `[源码推导]`

**1.1.0 库实测**（`scripts/check_v110_rpu_policy.py`，`dvt_create`）：

| RPU | 结果 |
|---|---|
| `rv_l8_only`（仅 L8） | rc=2 `RPU has no effective L2 block with target_max_pq 2081` |
| `rv_l8_tid42` | rc=2 同上（L8 被忽略） |
| `rv_l2_only_t28` | rc=2 同上（只认 2081） |
| `rv_l2_t28_l8_t1` | rc=2 同上（L8 不参与、无 2081） |
| `rv_l2_order_t49_t28_t1` | rc=0（有 2081） |
| 构造 `rv_dup_l2_2081` | rc=2 `RPU frame 0: duplicate L2 blocks with target_max_pq 2081 (2 occurrences)` |
| `rv_l2_t42_only` / `rv_l2_t16_only` | rc=2 无 2081 |

→ 重复 2081 报错、整片无 2081 报错、只认 2081、忽略 L8 全部确认。`[官方实测]`
- `select_trims` 无 L5 夹取：`cm29_tables.cpp:479-485`，`if (!frame.has_l5 && trims.trim_offset > 2048) trims.trim_offset = 2048;`。`[源码推导]`
- R05 文本（`docs/V1_1_DECISIONS.md`）字面写“严格匹配 2081，重复报错；局部只有其他目标时用中性，整片无有效 2081 则拒绝；有意不模拟官方的其他目标回退”，**没有字面写“忽略 L8”**；“忽略 L8”是 1.1.0 bridge 只读 v29 的实现结果。`[源码推导]`
- 无 L5 夹取是否 DEE 专属：`[官方实测]` 用不含 `CanvasAspectRatio/ImageAspectRatio` 的 XML（因此无 `<Level5>` 元素）跑 cm_offline，L2 lift=0.4（`trim_offset=2867`）输出 `23ddfecb`，与有 L5 时完全相同 → **未观察到夹取**；但该 XML 触发 `FAIL metadata/xml: expected both 'CanvasAspectRatio' and 'ImageAspectRatio'`（`--disable-validation` 下继续），建议实施前用更干净的官方 no-L5 夹具再签收。`[官方实测]`

**shot+frame L8 混合 TID（设计报告未点明）**：
- `rv_l8_shot_t28_frame_t1`（shot T28=0.4；frame T1=0.2）：cm_offline 日志 `targetId=28`，输出 `23ddfecb`（0.4）；同一 XML 生成的 RPU 顺序为 T1→T28，DVTrim 按 RPU 顺序会选 T1（0.2，`b89b5b45`）。按 RPU 顺序重建的 XML（`rv_l8_order_t1_t28`，T1 先）输出 `b89b5b45`，与 DVTrim 一致。`[官方实测]`
- 结论：**验收参考 XML 不能直接用原始 XML**（对 shot+frame 混合 TID 会与 DVTrim 不一致）；必须从 RPU 重建、扁平化 shot/frame、保持 RPU 顺序。设计报告“保留 RPU 顺序”的结论正确，但需补充“扁平化”这一条。

### 2.6 输入量化 — `[源码推导]` + `[官方实测]`

- `0x37800080` 按 float32 = `1.5259021893143654e-05`；float32(1/65535) 的十六进制正是 `37800080`；float32(1/65536) = `37800000`。`[源码推导]`
- 1.1.0 打包常量：`DVTrim/scripts/gen_cm29_fixed.py:140` `('norm_scale', 0x37800080)`；`tests/native/test_fixed.py:90` 断言同值。`[源码推导]`
- cm_offline 参考：`cm_offline_input_exact.py:45` `INV65535 = F32(1.0/65535.0)`；`:181` `F32(F32(int(v)) * INV65535)`。`[源码推导]`（该模型已在 P0-3a/b 被官方输出验证）
- 结论：刻度一致（1/65535）；剩余 YUV420P12→RGB16 夹具/量化问题确实未决（用户决策 ④ 先做 test-only RGB16→RGB16）。`[尚未确认]`（仅剩夹具问题）

### 2.7 65³ LUT 与 PQ 表 — `[官方实测]`

- 块起点 `0x11c44a0`，31 字节头：`0066` + `lipt2rgb ` + dims `(65,65,65)` + domain int16 `(494,16648,-16648,16648,-16648,16648)`。
- payload 起点 `0x11c44a0+31 = 0x11c44bf`，长度 `3×65³×2 = 1,647,750` B；sha256 = **`c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3`**（精确匹配）；823,875 个 uint16，范围 0..65535。
- **修正**：若按报告 §7.1 字面“偏移 0x11c44a0；长度 1,647,750；sha256 …”从 `0x11c44a0` 直接取 1,647,750 B，得到 sha256 `a3423ea4df319956ce85a9cf5c7795488c14ab2cbcc551de09a68c464da9553a`，**不匹配**。应改为“块起点 0x11c44a0（含 31 字节头），payload 0x11c44bf”。`[官方实测]`
- PQ 表（`cm_offline_reverse/assets/lut0/1/2.npy`）：932 / 944 / 1025 个 float32；共 2901 个 float = 11,604 B ≈ 11.33 KiB；数值与 `PQ_EOTF(i*1.1/1024)`（LUT0/LUT2）、`930.909*PQ_OETF((exp(i/83.4796219)-1)/8)`（LUT1）在 float32 误差内一致。`[官方实测]`
- 结论：大小、sha256、PQ 表数量确认；偏移语义需修正。

### 2.8 输出量化 — `[源码推导]` + `[独立扫描]`

- `cm_offline_lut_verified.py:332-343`：`trunc(fma(x, 65535.0, 0.5))`（FMA 单次舍入；docstring 引 JIT `vfmadd213ps`/`vcvttpsdq`）。`[源码推导]`
- `cm29_lut.py:91-92`：`q = F32(F32(v*65535) + 0.5); trunc(q)`（两步）。`[源码推导]`
- 独立扫描（float64 精确乘积+0.5 后舍入到 float32 作为正确 FMA，与两步比较）：
  - LUT 值 823,875 个；随机均匀 2,000,000 个；`k/65535` 65,536 个；`k/65536` 65,537 个；
  - 定向：`(k+0.5)/65535` ±6 ulp 共 851,955 个；`k/65535` ±6 ulp 共 851,968 个；
  - **差异均为 0**。`[官方实测]`（本机扫描）
- 结论：设计报告“扫描未见差异”可复现；“以 JIT 证据为准”合理（JIT 为 `vfmadd213ps`；P0-3a/P0-3b 反汇编证据，本复核未重新反汇编）。C++ 仍应采用单次舍入 FMA。`[源码推导]`/`[既有 JIT 证据]`

### 2.9 额外发现：官方 cm_offline 对非 `{1,28,49}` target 的行为 — `[官方实测]`

这是设计报告标为 `[尚未确认]` 的“未知 target 官方行为”，本复核用 T16（48 nit）、T42（108 nit）、T37（2000 nit）、T27（600 nit）、T48（1000 nit）做了探测：

| 用例（XML） | cm_offline 输出 | 说明 |
|---|---|---|
| L2 T42=0.4 only | `23ddfecb`（0.4） | 非 `{1,28,49}` target 被**实际使用** |
| L2 T42=0.4 + T28=0.2（两种顺序） | `23ddfecb`（0.4） | T42 优先于 T28，且与顺序无关 |
| L2 T42=0.2 + T49=0.4（两种顺序） | `b89b5b45`（0.2） | T42 优先于 T49 |
| L2 T42=0.4 + L8 T1=0.2（两种顺序） | `23ddfecb`（0.4） | 任何 L2（含未知 target）禁用 L8；L2 T42 生效 |
| L2 T16=0.4 only | `61acc58e` | 与 T1 lift=0.4（`23ddfecb`）不同 |
| L2 T16=0.4 + T28=0.2 | `175609d5` | 与单 T16、单 T28 均不同 |
| L2 T16=0.4 + T42=0.2（两种顺序） | `72439c83` | 与顺序无关 |
| L2 T16=0.4 + T1=0.2 / T1=0.2 + T16=0.4 | `b89b5b45`（0.2） | T1 优先 |
| L2 T42=0.4 + T1=0.2 | `b89b5b45`（0.2） | T1 优先 |
| L2 T16=0 / T42=0 | `0aa7f6dd`（中性） | 中性 trim 得中性 |
| L8 T42=0.4 only | `23ddfecb`（0.4） | L8 非 `{1,28,49}` TID 也被使用 |
| L8 T42=0.4 先 + T1=0.2 | `23ddfecb`（0.4，日志 targetId=42） | 首块 TID 锁定 |
| L8 T1=0.2 先 + T42=0.4 | `b89b5b45`（0.2，日志 targetId=1） | 首块 TID 锁定 |
| L8 T16=0.4 only / T16 先 + T1 | `23ddfecb`（0.4，targetId=16） | 首块 TID 锁定 |
| L2 T37=0.4 only | `23ddfecb`（0.4） | T37（2000 nit，target 3388）也被应用 |
| L2 T37=0.4 + T28=0.2 | `b89b5b45`（0.2） | T28（2851）优先于 T37（3388）：较小 target 优先 |
| L8 T27=0.4 only / T48=0.4 only / T37=0.4 only | `23ddfecb`（0.4） | 标准 TID 27/48/37 的 L8 trim 也被应用 |

结论（`[官方实测]`）：
- 官方对 target 1 的 L2/L8 选择**并不限于 `{1,28,49}`**；非标准 target 的 trim 会被应用（T42、T37、T16 等）。
- L8 是“首个 L8 块 TID 锁定”，TID 可以是 16/27/37/42/48 等；**不是“只接受 1/28/49”**。TID27/48 是标准 600/1000-nit target ID，设计白名单会把这些内容误判为未知而输出中性。
- L2 在 `{1,28,49}` 内的观察（T1>T28>T49）与“target 越小越优先”一致；T42（2112）优先于 T28（2851）/T49（3079）、T28 优先于 T37（3388）也与“较小 target 优先”一致；T16（1787，低于 100 nit）行为异常，机制 `[尚未确认]`（不在 1.2.0 的 `{1,28,49}` 范围内）。
- `[实验假设]` T16（48 nit）与 T42（108）/T28（600）组合的输出既不等于单 T16 也不等于单 T42/T28（`72439c83` / `175609d5`），提示官方可能按 target 在 L2 trim 之间做插值/混合，而不是简单选一个块；T16 单独（无上界 target）时输出 `61acc58e`。该机制未反编译确认，`[尚未确认]`。
- 设计当前算法：L2 只认 `{2081,2851,3079}`，其余视为未知；L8 只认 `{1,28,49}`。因此对 T42/T37/T16 等输入，DVTrim 1.2.0 会输出中性（L8 先块未知时也中性），与官方不同。**这符合用户决策 ② 的字面（若“未知”= 不在 {1,28,49}），但属于对官方的有意偏差。**
- 建议先明确“未知”的定义：若“未知”= 没有对应 TargetDisplay（如 TID99），则 TID27/48/16/37/42 等已知 target 应被使用（L8 接受首块 TID 的 trim；L2 扩展 target 映射），才与官方一致；若“未知”= 不在 `{1,28,49}`，则应把 TID27/48 等标准 target 列入白名单，否则会误伤常见内容。
- 额外风险：L2 **未知+已知并存**且未知 target 更小（如 T42 2112 + T28 2851）时，设计会选已知 T28 且**不发** `L2_UNKNOWN_TARGET`，而官方选 T42 → 静默偏差。建议只要存在任何非 `{1,28,49}` 的 L2 target 就发 warning（而不是仅“无已知 TID”时）。

---

## 3. 对 10 条关键事实性声明的判定

| # | 声明（摘要） | 判定 | 标签 | 说明/修正 |
|---|---|---|---|---|
| 1 | RPU 逐帧；无 shot/frame 作用域；dovi_tool 铺 shot 到每帧、frame 同 TID 覆盖；DVTrim 只能按该帧块列表 | **confirmed** | [源码推导][官方实测] | `rv_shot2_*` 实测 |
| 2 | L2 无 TID；TID 由 target_max_pq 推断（2081/2851/3079）；L8 TID 显式 | **confirmed** | [源码推导][官方实测] | 映射多对一（27/28→2851、48/49→3079、16/18/21→1787、42→2112）；L2 的“TID”是 target code |
| 3 | L8Trim 与 L2 Trim 同 12-bit 编码；6 字段 1:1；不做 lift/gain 转换；L2 ms 13-bit signed、L8 12-bit unsigned | **confirmed** | [源码推导][官方实测] | 六字段全等实测；L2 ms validate 仅 `[-1,4095]`，L8 `[0,4095]` |
| 4 | dovi_tool 按 `(level,target)` 排序；L8 TID 升序；XML 顺序不可恢复；首块规则按 RPU 位流顺序；参考 XML 保留 RPU 顺序 | **confirmed** | [源码推导][官方实测] | 未排序 RPU 构造证明必要；**补充：参考 XML 还必须扁平化 shot/frame**（shot+frame 混合 TID 时原始 XML ≠ RPU 顺序） |
| 5 | 当前 bridge 只读 V29；L8 在 V40；L8-only v29=L1/L5/L6、v40=L3/L8/L9/L11/L254 | **confirmed** | [源码推导][官方实测] | v29 总是 Some；v40 仅当剩余 ≥56 bit；v40 的 L3/L9/L11 依赖生成路径，L254 为 validate 强制 |
| 6 | L8 缺省 2048/128（非 0）；length=10 字段存在性；ms 12-bit unsigned | **confirmed** | [源码推导][官方实测] | 10/12/13/19/25 全部核对；文件头“default to zero”陈旧 |
| 7 | 1.1.0 R05 重复/无 2081 报错、只认 2081、忽略 L8；无 L5 夹 offset 为 DEE 专属；bridge 只读 v29 | **confirmed** | [源码推导][官方实测] | 1.1.0 库实测 rc=2/rc=0；R05 文本未字面写“忽略 L8”，是实现结果；无 L5 夹取实测未观察到（夹具仍有 validation FAIL） |
| 8 | `norm_scale=0x37800080` = 1/65535；与 cm_offline code/65535 一致；建议 test-only RGB16 验收 | **confirmed** | [源码推导][官方实测] | 位型/常量/参考实现三方一致；YUV 夹具仍未决（符合用户决策 ④） |
| 9 | 65³ LUT 偏移 0x11c44a0、31 B 头、3×65³ u16、1,647,750 B、sha256 c0ecf235…；PQ 932/944/1025 | **confirmed（偏移措辞需修正）** | [官方实测] | 0x11c44a0 是块起点（含头）；payload 0x11c44bf 才匹配 sha256；从 0x11c44a0 取 1,647,750 B 得 `a3423ea4…`。PQ 表确认 |
| 10 | JIT/`cm_offline_lut_verified.py` 用 FMA `trunc(fma(v,65535,0.5))`；`cm29_lut.py` 两步；扫描无差异；以 JIT 为准 | **confirmed** | [源码推导][独立扫描][既有 JIT 证据] | LUT 823,875 + 随机 2M + 定向 1.7M 等共约 460 万样本 0 差异；JIT 证据来自 P0-3a/b，本复核未重反汇编 |

**与设计报告不一致/需修正之处（不迁就）**：
1. **§7.1 LUT 偏移语义**（第 9 条）：0x11c44a0 是块起点，不是 payload 起点；按原文取 1,647,750 B 的 sha256 不匹配。必须改文档/生成脚本。
2. **参考 XML 重建的 shot/frame 扁平化**（第 4 条）：设计报告只写“保留 RPU 顺序”；实测 shot+frame 混合 TID 时，原始 XML 参考（0.4）与 RPU 顺序规则（0.2）不一致。参考 XML 必须从 RPU 重建并扁平化，不能直接用原始 XML 做验收。
3. **未知 target 的官方行为**（第 2/7 条相关）：设计报告标 `[尚未确认]`；本复核实测官方会使用 T42/T37/T16 的 L2 trim 与 TID16/27/37/42/48 的 L8 trim，且 L2 近似“较小 target 优先”。按用户决策 ② 的“未知→中性”是**有意偏差**，需明确记录；L8 白名单 `{1,28,49}` 会误伤标准 TID27/48；L2 未知+已知并存（未知更小）时当前会**静默**偏差，建议增加 warning 并明确“未知”的定义。
4. **第 2 条 TID 映射非单射**；**第 3 条 L2 ms validate 下限 -1**；**第 5 条 v40 块集合依赖生成路径**；**第 7 条 R05 未字面写“忽略 L8”**——均为表述精度问题，不是核心事实错误。

---

## 4. 对设计建议的审查意见（合理性，不做实验）

1. **并行 cm_offline 路径**：**同意**。1.1.0 的重复/无 2081 报错、只认 2081、忽略 L8 与决策 C 直接冲突；独立路径可保 DEE 回归。1.1.0 库实测已验证冲突真实存在。
2. **RPU 位流顺序规则**：**同意，且必要**。dovi_tool 路径下等于最低 TID，但任意 RPU 下必须按位流首块（已构造反例）。
3. **参考 XML 重建**：**同意，但必须补充“扁平化 shot/frame + 单作用域按 RPU 顺序写出”**；否则 shot+frame 混合 TID 用例会失败。另：L2 参考 XML 需要 TID，而 RPU 的 L2 只有 target_max_pq；重建器需定义 target→TID 映射（`{2081→1, 2851→28, 3079→49}` 之外怎么办？）。若验收只用 `{1,28,49}`，可明确排除其他 target。
4. **未知 L2/L8 target**：用户决策 ② 可实施，但**必须作为对官方的偏差**写入 CHANGELOG/README/验收矩阵。建议：(a) 明确“未知”定义；(b) L8 至少把标准 TID 27/48（以及 16/18/21/37/38/42）纳入可用集合，或直接“首块 TID 的 trim 一律使用”，否则标准 600/1000-nit L8 内容会被误判为中性；(c) L2 对任何非 `{1,28,49}` target 发 warning（不仅“无已知 TID”时），避免静默偏差；(d) 若未来要贴合官方，扩展 target 映射并研究 T16 异常与“较小 target 优先”规则（`[尚未确认]`）。
5. **Bridge v2**：**同意**。字段足够（L2/L8 位流顺序、has_v29/v40、DM ID、counts/overflow、L8 length/extras）；保留旧 ABI 正确。注意：
   - libdovi validate 上限 L2=8、L8=5；`DVT_RPU_MAX_L2/L8=16` 时 `l2_overflow/l8_overflow` 经 `parse_unspec62_nalu` **不可达**。建议改 8/5 或在文档注明“防未来 libdovi 放宽”。
   - v29 基本恒存在，`has_v29` 信息量有限。
   - 新 bridge 应保持 CRC 校验（`parse_unspec62_nalu` 已做）。
6. **Warning ABI**：**同意**。create 时同步回调避免 render 线程问题；旧 `dvt_warning`/`dvt_warning_fn` 不动；`dvt_create_ex` + `struct_size` 前向兼容合理。需明确：
   - `dvt_create_ex(engine=DEE)` 应只发 SHORT_RPU（元数据 warning 是 offline 专属），避免语义混淆；
   - 旧 `dvt_create` 默认切 cm_offline 是行为变化，未做版本检查的旧 C 调用方会静默改变输出（产品决策 1，已在报告说明）；
   - `message` 生命周期、回调异常吞掉、`none` 模式包括 SHORT_RPU 等已写清。
7. **模块布局**：**合理**。`cm_offline_types/select/rpu/params/fastmath/input/tone/lut/color/frame/avx2` 的拆分便于单测与 AVX2 隔离；DEE 文件不动。注意：复用 `split_annexb_nals` 时避免耦合 DEE 可变状态；fastmath/常量与 DEE 分开是合理的；LUT+PQ 数据嵌入/分发已由用户决策 ③ 允许；`DVTRIM_CORE_TESTS_ONLY` 是否包含 offline 数据需 lead 决定。
8. **L8 extras/默认值**：**同意**；阈值与 libdovi 一致；`length=10` 默认 2048/128 已实测。
9. **LUT 文档**：**需修正**（见 §2.7）。
10. **`ms_weight`**：L2/L8 在 target 1 惰性，保留字段供调试合理；注意 L2 的 validate 下限 -1（若未来支持其他 target 需重审）。

---

## 5. 未确认 / 风险项

1. **官方非 `{1,28,49}` target 的选择机制**（L2 近似“较小 target 优先”：T42>T28/T49、T28>T37；T16 异常；L8 任意 TID 均应用）`[尚未确认]` 其精确规则；不在 1.2.0 范围内，但需记录偏差。
2. **L2 未知+已知并存时的静默偏差**：建议增加 warning 或明确接受。
3. **参考 XML 生成器**：需定义 shot/frame 扁平化、RPU 顺序、L2 target→TID 映射；对非 `{1,28,49}` 输入要么排除要么标注预期偏差。
4. **shot+frame 混合 TID L8 的验收**：必须用 RPU 重建参考（P0-1b `lEightShotTwentyEightFrameOne` 原始 XML 输出 0.4，RPU 顺序规则输出 0.2）。
5. **dovi_tool 2.3.4 内嵌 libdovi 版本**无法从二进制确认；行为与 3.3.2 一致。生成验收夹具时建议记录/固定版本。
6. **无 L5 夹取夹具**：本复核的 no-L5 XML 触发 metadata validation FAIL（禁用 validation 后继续）；建议用更干净的官方 no-L5 夹具签收 C4。
7. **旧 C 调用方**：`dvt_create` 默认 offline 的静默行为变化（产品决策 1）。
8. **`DVTRIM_CORE_TESTS_ONLY`** 与 offline 数据/测试的关系未定。
9. 设计报告已有的其他风险（YUV420P12→RGB16 夹具、输出 >65535 行为、CM4.0 不支持、L5 bypass 等）仍有效；本复核未扩展验证。

---

## 6. 可复现材料清单

全部位于 `/mnt/data/DV/work/v1_2/p1_design_review/`：

| 路径 | 内容 |
|---|---|
| `REPORT_p1_design_review.md` | 本报告 |
| `results_p1_design_review.json` | 机器可读结果（判定、证据、表格、设计审查、风险） |
| `SHA256SUMS` | 全部复核材料（XML/RPU/JSON/日志/TIFF/脚本）的 sha256 |
| `scripts/make_xml.py` | 生成 58 个新 XML 用例（L8/L2 顺序、重复、长度、ms、T16/T27/T37/T42/T48、2 帧 shot/frame、无 L5） |
| `scripts/run_dovi_tool.sh` | 批量 generate + export，日志在 `probe/logs/` |
| `scripts/analyze_blocks.py` | 汇总 `probe/block_order_summary.json` |
| `scripts/rpu_harness/` | Rust harness（libdovi 3.3.2）：inspect / reverse-l8 / move-l8 / dup-l2 / dup-l8；生成 `probe/crafted/*.rpu` |
| `scripts/run_cm_offline.sh` | 31 个 cm_offline 用例（字母输出名），日志 `probe/cmlogs/`，输出 `probe/cmout/` |
| `scripts/check_v110_rpu_policy.py` | 调 1.1.0 `dvt_create` 验证 R05 |
| `scripts/build_results.py` | 生成本 JSON |
| `probe/xml/` | 新写 XML（`rv_*.xml`） |
| `probe/rpu/`、`probe/json/` | dovi_tool 生成的 RPU 与 export JSON |
| `probe/crafted/` | libdovi 写出的未排序/重复 RPU |
| `probe/cmout/`、`probe/cmlogs/` | cm_offline 输出与日志 |
| `probe/block_order_summary.json` | 每个用例的 v29/v40 块顺序与关键值 |

复现顺序：

```sh
cd /mnt/data/DV/work/v1_2/p1_design_review
python3 scripts/make_xml.py
bash    scripts/run_dovi_tool.sh
python3 scripts/analyze_blocks.py
( cd scripts/rpu_harness && cargo build --offline --release )
# 构造 crafted RPU（见 REPORT §2.1 或 results 的 artifacts 说明）
bash    scripts/run_cm_offline.sh
python3 scripts/check_v110_rpu_policy.py
python3 scripts/build_results.py
sha256sum -c SHA256SUMS
```

---

## 7. 复核命令摘要

```sh
# 1) dovi_tool：生成 + 导出
dovi_tool generate -x probe/xml/rv_l8_order_t49_t28_t1.xml -o probe/rpu/rv_l8_order_t49_t28_t1.rpu
( cd probe/json && dovi_tool export -d all=json=rv_l8_order_t49_t28_t1.json ../rpu/rv_l8_order_t49_t28_t1.rpu )

# 2) libdovi harness：查看块顺序 / 写未排序与重复 RPU
scripts/rpu_harness/target/release/rpu_harness inspect probe/rpu/rv_l8_order_t28_t1.rpu
scripts/rpu_harness/target/release/rpu_harness move-l8 probe/rpu/rv_l8_order_t28_t1.rpu probe/crafted/rv_unsorted_l8_t28_then_t1.rpu 1 28
scripts/rpu_harness/target/release/rpu_harness dup-l2  probe/rpu/rv_l2_order_t49_t28_t1.rpu probe/crafted/rv_dup_l2_2081.rpu 2081

# 3) cm_offline：L8 顺序 / shot+frame / T16,T42 / 无 L5
bash scripts/run_cm_offline.sh
sha256sum probe/cmout/*.tif

# 4) 1.1.0 R05
python3 scripts/check_v110_rpu_policy.py

# 5) LUT / norm / 量化
python3 -c "import struct; print(struct.unpack('>f', bytes.fromhex('37800080'))[0])"
# 65^3 LUT：0x11c44a0 读 31 B 头，0x11c44bf 读 1,647,750 B，sha256 c0ecf235...
```
