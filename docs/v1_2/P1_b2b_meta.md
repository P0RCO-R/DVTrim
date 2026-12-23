> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_b2b_meta/REPORT_p1_b2b_meta.md`。P1-B2b 离线时间线 + 元数据选择（最终决策）+ warning 聚合/ABI 原型（C++）；未改 `DVTrim/src`、`rpu_bridge`、`DVTrim.py`、构建文件或 git。源码/头文件/测试/结果已提交在 `experiments/v1_2/p1_b2b_meta/`；`build/` 构建产物留在工作目录。
>
> 结论标签：`[官方实测]` / `[源码推导]` / `[实验假设]` / `[尚未确认]`。

# P1-B2b：离线元数据时间线 + 选择层（决策 C 最终版）+ warning 聚合 / ABI 原型

- 日期：2026-12-23
- 角色：实现子智能体 `p1-b2b-meta`（只实现/验证/报告；未修改 `DVTrim/src`、`DVTrim/rpu_bridge`、`DVTrim.py`、构建文件或 git；未 commit/push）
- 工作目录：`/mnt/data/DV/work/v1_2/p1_b2b_meta/`（全部写入均在此目录下）
- 依据：`DVTrim/docs/v1_2/P1_design.md` §2.1–§2.7、§5.1；`P1_design_review.md`；`P1_bridge_v2.md`；`interface_draft.hpp`；`DVTrim/src/cm29_rpu.cpp`（只读）；用户最终决策（target 1 固定、CM 2.9 only、L2 白名单、L8 任意 TID 使用其 trim、任何 L2 禁用 L8、未知 target 仍发 warning）。
- 标签：`[官方实测]` = 本次实际运行 1.1.0 库 / 对照 cm_offline 产物；`[源码推导]` = 读 1.1.0 / libdovi 源码或本原型代码；`[实验假设]` = 机制推断；`[尚未确认]` = 证据不足。
- 范围：**纯逻辑原型**（时间线、继承、选择、warning 聚合/模式、C ABI 头与 `dvt_create_ex` 流程），**不含** CM29 参数 builder、LUT、渲染、YUV 输入输出、Python 绑定、DEE 数学。

---

## 0. 结论速览

1. **时间线/选择/warning 全部实现**，严格按用户最终决策：任何 L2（含未知/neutral）禁用该帧 L8；L2 只认 `{2081,2851,3079}`（TID1>TID28>TID49，同 TID 取最后）；L8 取 RPU 位流首个 L8 的 TID 锁定、同 TID 取最后、**任意 TID 的 6 个 trim 字段一律使用**；L8 mid/clip/vectors 忽略；无 L2 且无 L8 → neutral。缺失/重复/回退/未知 target 只发 warning，不报错。
2. **单测 M1–M24（按最终决策调整 M13/M24）全部通过**：共 **51 个用例 / 274 个断言 / 0 失败**（M1–M24、W1–W11、T1–T16）。关键调整：M13（L8 未知 TID 20 → 仍用其 trim + 信息性 `L8_UNKNOWN_TID` + `L8_TID_FALLBACK` + `L8_FALLBACK`）；M24（未知+已知 → 已知胜出 + `L2_UNKNOWN_TARGET`，`tid`=选中的已知 TID）。
3. **语料测试 0 差异**：59 个 RPU（`probe/rpu` 56 + `probe/crafted` 3；任务描述写 58，实际 `rv_l8_six`/`rv_l2_ms_neg1p5` 被 dovi_tool 拒绝无 RPU，与 P1-B2a 报告一致）/ 63 帧 / 101 个 L2/L8 块；bridge v2 原始块顺序/值逐字段对照 `block_order_summary.json` **0 差异**；选择结果与**独立 Python 实现**（从 summary 重算）逐帧对照（trim 6 字段、source/tid/index/count、warning events、mask）**0 差异**。
4. **cm_offline 31 个用例对照**：`match` **15**、`xml_order_deviation` **4**、`intentional_deviation_unknown_target` **8**、`official_nonstandard_combination` **4**、`unexpected_mismatch` **0**。详见 §4.3/§5。
   - L8 任意 TID（27/37/42/48/16）单块：trim 与官方输出**一致**（`[官方实测]`，0.4 输出）；未知 TID 仅信息性 warning。
   - 4 个 `xml_order_deviation` 是**已知的 XML 文档顺序 vs RPU 位流顺序**问题（P1_design_review §2.1/§2.5）：官方用原始 XML 首块 TID，DVTrim 用 RPU 位流首块；dovi_tool 会按 TID 排序，故 T28/T1、T42/T1、T16/T1、shot T28+frame T1 等用例两者不同。**验收参考 XML 必须从 RPU 重建、扁平化 shot/frame 并保持 RPU 顺序**。
   - 8 个 L2 非白名单偏差 + 4 个 T16 组合（官方输出不属于 neutral/0.2/0.4 任一参考，机制未确认）是**有意偏差**（最终决策，不拟合）。
5. **1.1.0 错误/短 RPU 语义对齐**（`[官方实测]`，调 `DVTrim/build/v110-runtime/libdvtrim.so`）：4 个错误用例（首帧无 DM、压缩 DM 无上一帧、损坏 NAL、空 NAL）错误文本**逐字一致**（仅前缀 `dvt_create:` vs `dvt_create_ex:`）；6 个双方均接受的 L2 白名单用例 rc 一致；短 RPU 旧 warning 的 `video/rpu/padded/message` 与新 `DVT_WARN_SHORT_RPU` 的 `value0/1/2/message` **逐字段一致**；5 个策略差异（重复 2081、无 2081、L8-only、T28-only、T42-only、no-DM 尾部）均按决策 C 有意改变。
6. **发现并处理了 4 处设计/最终决策冲突**（需 lead 确认，均已在代码/本报告中明确）：见 §3.2。最重要的是 `L2_UNKNOWN_TARGET` 在“已知 target 胜出”时也需要发（设计模板假设 neutral）→ 原型用 `tid` 携带选中的已知 TID 并增加消息变体；`L8_UNKNOWN_TID` 模板写“using neutral trim”与最终决策 A 冲突 → 消息改为“using its L8 trim”。
7. **未发现需要修改正式源码/ABI 既有符号的理由**：旧 `dvt_warning`/`dvt_warning_fn`/`dvt_create` 语义不变；新增 `dvt_create_ex` + `dvt_warning_event`（72 B）+ `dvt_create_opts`（32 B）。
8. 交付物：本报告、`results_p1_b2b_meta.json`（含 51 单测、59 语料、31 cmlog、17 时间线、1.1.0 parity）、C++ 头/源、C ABI 头、probe、单测、脚本、`out/` 证据、`SHA256SUMS`。

---

## 1. 交付物

| 路径 | 内容 |
|---|---|
| `offline_meta.hpp` / `offline_meta.cpp` | 类型（`OfflineL2Block`/`OfflineL8Block`/`OfflineRawFrame`/`OfflineTrim`/`OfflineFrameMeta`/`OfflineWarningEvent`/`OfflineTimeline`）、`select_offline_frame`、`build_offline_timeline`、warning 聚合/模式/消息、`dispatch_offline_warnings` |
| `offline_rpu.hpp` / `offline_rpu.cpp` | bridge v2 → `OfflineRawFrame`；Annex B 切分（与 1.1.0 同算法）；`parse_rpu_file_v2`；`prototype_create_ex`（ABI 流程） |
| `warning_abi.h` | C 头草案：`dvt_engine`、`dvt_warning_code`（1–16）、`dvt_warning_event`（72 B）、`dvt_warning_fn2`、`DVT_WARN_MODE_*`、`dvt_create_opts`（32 B）、`dvt_create_ex` 声明；与 `interface_draft.hpp` 逐字段对齐 |
| `warning_collector.hpp` | `dvt_create_opts` 校验、mode→options 映射、`WarningCollector`（C++ 回调收集）、`dvt_create_ex` 调用流程伪代码 |
| `tests/test_offline_meta.cpp` | 51 个纯逻辑用例（M1–M24、W1–W11、T1–T16），输出 JSON |
| `tools/offline_meta_probe.cpp`、`tools/json_helpers.hpp` | 单 RPU 语料 probe：raw/timeline/各 warning 模式/`--create-ex` 的 JSON |
| `scripts/build.sh`、`run_all.sh`、`make_inputs.py`、`compare_corpus.py`、`check_v110_error_parity.py` | 构建、造输入、语料/对照/parity、结果合并 |
| `out/` | `unit_results.json`、`v110_error_parity.json`、`corpus_results.json`、`corpus/<rpu>.json`、`inputs/`（拼接/损坏/空 NAL 输入） |
| `results_p1_b2b_meta.json` | 机器可读结果（单测/语料/cmlog/时间线/1.1.0 parity/summary） |
| `SHA256SUMS` | 全部材料（含 `build/` 二进制；不含 `SHA256SUMS` 自身） |

构建：`bash scripts/build.sh`（`g++ -O2 -std=c++17 -ffp-contract=off -Wall -Wextra`；链接 `p1_bridge_v2/build/libdvt_rpu_bridge.a -lpthread -ldl -lm`）；完整重跑：`bash scripts/run_all.sh`。

---

## 2. 实现

### 2.1 数据结构与接口

- `OfflineFrameMeta`：**120 B**（`OfflineTrim` 16 B、`OfflineRawFrame` 184 B、`OfflineL8Block` 30 B、`OfflineL2Block` 16 B、`OfflineWarningEvent` 96 B；`dvt_warning_event` 72 B、`dvt_create_opts` 32 B，均 `static_assert`）。
- `OfflineRawFrame` 按 P1-A §2.5 定义；**新增 `std::string parse_error`（原型专用）**：bridge 失败/空 NAL 时由 `offline_rpu.cpp` 填入，时间线转成 1.1.0 的 `RPU frame <k>: <text>`；长 RPU 尾部（active 之外）的 `parse_error` 被忽略（与 1.1.0 一致）。生产集成可改为内部错误通道，不进入长期结构。
- 选择结果 `OfflineSelection { OfflineFrameMeta frame; std::vector<OfflineWarningEvent> events; }`；`OfflineFrameMeta` 含 `trim_source`、`trim`（6 个 12-bit 码 + ms）、`selected_tid`、`selected_block_index`、`l2_block_count`、`l8_block_count`、`selected_block_count`、`warning_mask`。
- `OfflineTimeline { frames; warnings; video_frames; rpu_frames; rpu_nals; has_short_rpu; short_rpu_padded_frames; per_frame_events_suppressed; }`；`frames.size()==video_frames`；`rpu_frames=min(rpu_nals, video_frames)`。
- `OfflineRawFrame::frame_index` 由时间线强制为活跃帧序号 `k`（选择层单独调用时使用 raw 自带 `frame_index`）。
- 辅助：`is_known_l2_target`、`l2_tid_of_target`（多对一映射，仅白名单）、`is_known_l8_tid`、`warning_bit(code)=1<<(code-1)`、`is_verbose_warning_code`（9/12/13/14/15）、`l8_extras_flags`、`format_warning_message`、`try_build_offline_timeline`（noexcept）。

### 2.2 时间线（`build_offline_timeline`）

输入：`std::vector<OfflineRawFrame>`（每 NAL 一个）+ `video_frames` + `OfflineTimelineOptions{warning_mode, per_frame_event_cap}`。语义与 1.1.0 `cm29_rpu.cpp` 逐条对齐（错误文本一致）：

| 情形 | 行为 | 标签 |
|---|---|---|
| `video_frames==0` | `std::runtime_error("RPU timeline: video_frames must be greater than zero")` | `[源码推导]` 1.1.0 同文 |
| 无 NAL | `"RPU file is empty: no RPU frames found"` | 同上 |
| 长 RPU | `rpu_frames=min(nals, video)`；尾部 NAL（含损坏/空/无 DM）完全忽略；`rpu_nals` 记录原 NAL 数 | `[官方实测]`/`[源码推导]` |
| 空 NAL | `RPU frame k: empty NAL`（空 NAL 永不跳过，避免后续帧号错位） | 1.1.0 同文 |
| bridge 解析/CRC | `RPU frame k: parse error: <libdovi 文本>` / `libdovi panic: ...` / `invalid argument: ...`；`dvt_rpu_parse_nal_v2` 错误文本直接复用 | `[官方实测]`（见 §4.4） |
| 首帧 `has_dm==0` | `RPU frame 0: no DM metadata and no previous frame to inherit` | 1.1.0 同文 |
| 中间/末尾 `has_dm==0` | 复制上一帧**完整有效** `OfflineFrameMeta`（base、L1/L5、已选 trim、L2/L8 计数、selected_*），只改 `frame_index` 与 `warning_mask`；不重新选择、不新增 metadata warning；verbose `NO_DM_INHERIT` | `[官方实测]`（no_dm_tail） |
| 独立 DM 缺 L1 | `RPU frame k: independent DM frame has no L1 metadata` | 1.1.0 同文 |
| 压缩 DM 无上一帧 | `RPU frame k: compressed DM has no previous base metadata to inherit` | 1.1.0 同文 |
| 压缩 DM 缺 L1 | `RPU frame k: compressed DM frame has no L1 metadata` | 1.1.0 同文 |
| 压缩 DM | base（`source_min/max/diagonal`、`ycc_to_rgb_coef/offset`、`rgb_to_lms_coef`）继承上一帧**有效** base；L1/L2/L5/L8 全部本帧本地；不继承上一帧 L2/L8 | `[官方实测]`（concat 输入） |
| 短 RPU | 尾部复制最后一帧完整有效元数据（含 L5、trim）；一次 `SHORT_RPU`（`frame_index=rpu_frames`、`frame_end=video-1`、`count=padded`、`value0/1/2=video/rpu/padded`）；补出的帧不重新选择、不新增 metadata warning | `[官方实测]` |
| 1.1.0 重复 2081 / 整片无 2081 | **不报错**；重复 → 最后一块 + `L2_DUPLICATE`；无 2081 → T28/T49 或 L8 fallback / neutral | 决策 C；1.1.0 行为见 §4.4 |

**`warning_mask` 定义**（原型约定，供 per-frame 诊断/测试）：该帧可归因的全部 warning 条件位（`bit(code-1)`），**包含 verbose 专用码**，与 `warning_mode` 无关；no-DM 继承帧只置 bit 12（`NO_DM_INHERIT`）；短 RPU 补出的帧只置 bit 0（`SHORT_RPU`）；不继承上一帧 mask。

**错误接口**：`build_offline_timeline` 抛 `std::runtime_error`；`try_build_offline_timeline` 返回 `{ok,error,timeline}`（noexcept）。`prototype_create_ex` 捕获后返回 `dvt_status` 数值（0/1/2）并加 `dvt_create_ex: ` 前缀（与 1.1.0 的 `dvt_create: ` 前缀风格一致）。

### 2.3 选择层（`select_offline_frame`）

逐帧独立，不依赖前后帧；不排序 L2/L8（按 RPU 位流顺序扫描）。辅助映射 `TARGET_CODE={1:2081, 28:2851, 49:3079}`、`neutral={2048×6, ms=2048}`。

**L2 分支**（`raw.l2` 非空）：
1. 统计未知 target（∉ `{2081,2851,3079}`）：`first_unknown` = RPU 顺序第一个未知 `target_max_pq`；`unknown_count` = 未知块总数。
2. 按 TID1→28→49 找第一个存在的白名单 target；同 target 取**最后**一块；记录该 TID 的块数 `cnt`。
3. 有已知 TID：`trim=trim_from_l2(最后一块)`、`trim_source=L2`、`selected_tid`、`selected_block_index`、`selected_block_count=cnt`；`cnt>1` → `L2_DUPLICATE(tid,cnt)`；`tid!=1` → `L2_TID_FALLBACK(tid,cnt)`。
4. 无已知 TID：neutral、`trim_source=Neutral`、`selected_tid=0`、`selected_block_index=0xFFFFFFFF`、`selected_block_count=0`。
5. **只要 `unknown_count>0`** → `L2_UNKNOWN_TARGET`：`value0=first_unknown`、`block_count=unknown_count`、`tid=` 选中的已知 TID（无已知则 0）。
6. 该帧有 L8 → verbose `L8_IGNORED_BY_L2`（L8 完全不参与）。
7. 对每个**未选中**的白名单 TID，若块数 >1 → verbose `L2_NONSELECTED_DUPLICATE(tid,count)`（未知 target 的重复不单独发，由 `L2_UNKNOWN_TARGET.block_count` 覆盖）。

**L8 分支**（无 L2 且 `raw.l8` 非空）：
1. `first_tid = raw.l8[0].target_display_index`（RPU 位流第一个）；`l8.size()>1` → `L8_MULTIPLE(first_tid, total)`。
2. 扫描所有块：同 `first_tid` 取**最后**一块；`cnt` = 该 TID 块数；其他 TID 忽略。
3. **无条件**使用选中块的 6 个 trim 字段（`trim_from_l8`，与 L2 同一 12-bit 编码，1:1；`ms_weight` 12-bit unsigned → int32 直拷）；`trim_source=L8`、`selected_tid=first_tid`、`selected_block_index`、`selected_block_count=cnt`。
4. `L8_FALLBACK(first_tid, block_count=0)`；`first_tid!=1` → `L8_TID_FALLBACK(first_tid,cnt)`（含 28/49 及其他 TID）；`first_tid∉{1,28,49}` → `L8_UNKNOWN_TID(first_tid,cnt)`（信息性，仍用 trim）；`cnt>1` → `L8_DUPLICATE(first_tid,cnt)`。
5. 选中块 extras：`mid/clip != 2048`、`satvec/huevec 任一项 != 128` → `L8_EXTRAS_IGNORED(flags)`，flags bit0=mid、bit1=clip、bit2=satvec、bit3=huevec；仅 verbose。**按值判定，不做 length 门控**（libdovi 对缺省字段填 2048/128，`[官方实测]`；若 length 缺字段却非中性，仍会告警——防御性，libdovi 3.3.2 不产生）。
6. 每个未选中 TID 若块数 >1 → verbose `L8_NONSELECTED_DUPLICATE(tid,count)`。

**无 L2 且无 L8**：neutral + `NEUTRAL_NO_TRIM`。

**事件字段约定**（`OfflineWarningEvent`，per-frame 时 `count=1`、`frame_index=frame_end=raw.frame_index`）：

| code | 名称 | tid | block_count | 其它 |
|---:|---|---|---|---|
| 2 | `L2_TID_FALLBACK` | 选中 TID | 选中 TID 块数 | |
| 3 | `L8_TID_FALLBACK` | 选中 TID | 选中 TID 块数 | |
| 4 | `L2_DUPLICATE` | 选中 TID | 选中 TID 块数 | |
| 5 | `L8_DUPLICATE` | 选中 TID | 选中 TID 块数 | |
| 6 | `L8_FALLBACK` | 选中 TID | **0**（按 §2.7.2 字段表） | |
| 7 | `NEUTRAL_NO_TRIM` | 0 | 0 | |
| 8 | `L8_MULTIPLE` | 首个 L8 TID | L8 总数 | |
| 9 | `L8_EXTRAS_IGNORED` | 0 | 0 | flags=extras 位 |
| 10 | `L2_UNKNOWN_TARGET` | **选中已知 TID 或 0**（见 §3.2-①） | 未知块总数 | value0=首个未知 target |
| 11 | `L8_UNKNOWN_TID` | 首个 L8 TID | 选中 TID 块数 | |
| 12 | `L8_IGNORED_BY_L2` | 0 | 0 | |
| 13 | `NO_DM_INHERIT` | 0 | 0 | 时间线级 |
| 14 | `L2_NONSELECTED_DUPLICATE` | 非选中 TID | 该 TID 块数 | |
| 15 | `L8_NONSELECTED_DUPLICATE` | 非选中 TID | 该 TID 块数 | |
| 16 | `TRUNCATED` | 0 | 0 | value0=cap；count=被抑制事件数；range=首末被抑制帧 |
| 1 | `SHORT_RPU` | 0 | 0 | value0/1/2=video/rpu/padded；count=padded；frame_index=rpu_frames；frame_end=video-1 |

`warning_mask` = 该帧所有上述 code 的 `bit(code-1)` 并集（含 verbose 码）；`SHORT_RPU`/`NO_DM_INHERIT` 为时间线级，见 §2.2。

### 2.4 Warning 聚合 / 模式 / 消息

- 模式：`aggregate`（默认，bit 全 0）、`per-frame`（bit0）、`verbose`（bit1）、`none`（bit2）；`per-frame` 与 `none` 互斥，未知位/非零 reserved/`struct_size<sizeof` 拒绝（`DVT_E_ARG`）。
- **aggregate**：按 `(code, tid, flags, block_count, value0)` 分组；`frame_index/frame_end`=首/末受影响帧；`count`=帧数（每帧同 key 至多一次）。`SHORT_RPU` 单独一个事件（`count=padded`）。输出按 `(frame_index, code, tid, flags, block_count, value0)` 排序，`SHORT_RPU` 因 `frame_index=rpu_frames` 自然排最后。
- **per-frame**：每个条件一个事件，`count=1`、`frame_index==frame_end`；`SHORT_RPU` 仍为一个 clip 级事件（**例外**，见 §3.2-④）；`TRUNCATED` 不计入 cap；事件顺序：metadata 事件（帧序、帧内按 code）→ `TRUNCATED` → `SHORT_RPU`。
- **verbose**：额外发 9/12/13/14/15；`NO_DM_INHERIT` 仅 verbose；`L8_IGNORED_BY_L2`/`L8_EXTRAS_IGNORED`/非选中重复仅 verbose。
- **none**：**全不发**（含 `SHORT_RPU`）；`frames`/`warning_mask`/`has_short_rpu` 仍计算，渲染不受影响。
- **per-frame cap**：`OfflineTimelineOptions.per_frame_event_cap` 默认 **65536**（`kDefaultPerFrameEventCap`），0=不限；超过时停止发 metadata 事件，追加一个 `TRUNCATED`：`value0=cap`、`count=被抑制事件数`、`frame_index/frame_end`=首/末被抑制事件帧；`per_frame_events_suppressed` 记录被抑制数。`SHORT_RPU`/`TRUNCATED` 不占 cap。
- **消息**：英文，按 §2.7.2 模板；**10/11 有两个变体**（见 §3.2）。`format_warning_message` 在事件生成/聚合时重建；`message` 只在回调期间有效。
- **短 RPU**：metadata warning 只统计实际 RPU 帧（`0..rpu_frames-1`）；补出的帧只带 `SHORT_RPU` mask bit，不重复 metadata warning（M17/T 用例验证）。
- **不改变渲染**：选择/时间线/warning 与渲染完全解耦；`none` 只影响事件，不影响 `frames` 的 trim/L1/source/L5。

### 2.5 C ABI 与 `dvt_create_ex` 流程

- `warning_abi.h`：与 `interface_draft.hpp` 对齐；`dvt_warning_event` 72 B（偏移 0/4/8/16/24/28/32/40/48/56/64）、`dvt_create_opts` 32 B；`DVT_WARN_*` 1–16；`DVT_WARN_MODE_*` 0/1/2/4；`dvt_create_ex` 声明。独立编译时 `DVT_API` 为空、`dvt_clip` 前置声明；与 `cm29_api.h` 同时包含时复用 `DVT_API`（重复 `dvt_clip` typedef 合法）。
- `WarningCollector`：C++ 回调，复制 `dvt_warning_event` 字段与 `message` 字符串（回调后指针失效）；`dispatch_offline_warnings` 逐事件转换并调用 `dvt_warning_fn2`，**每个事件 try/catch(...) 吞掉回调异常并继续**（W10 验证：抛出异常的回调仍收到全部事件）。
- `prototype_create_ex`（`offline_rpu.cpp`）：校验参数（null/空路径、`video_frames`、`opts`、DEE 未实现）→ 解析文件 → `build_offline_timeline` → `dispatch_offline_warnings` → 返回状态；RPU 错误加 `dvt_create_ex: ` 前缀。**不创建 `dvt_clip`/不渲染**。
- `warning_collector.hpp` 给出生产 `dvt_create_ex` 的完整调用流程伪代码（参数校验 → engine dispatch → 解析/时间线 → 构建不可变 clip + 懒参数缓存 → 同步 dispatch warning → 返回）；旧 `dvt_create` 保持旧 `dvt_warning`（仅短 RPU），元数据 warning 仅 `dvt_create_ex`。

---

## 3. 决策映射与实现取舍

### 3.1 最终决策逐条映射

| 最终决策 | 实现 | 验证 |
|---|---|---|
| target 1 固定；CM 2.9 only；不做 CM4.0 L8 插值/multiscale | 无 target 选项；L8 只取 6 个 trim；mid/clip/vectors 仅用于 `L8_EXTRAS_IGNORED` 诊断 | M10/M13/M21、语料 |
| 任何 L2（任何 target/值/neutral）禁用该帧 L8 | `if (!raw.l2.empty())` 分支完全不使用 L8；verbose `L8_IGNORED_BY_L2` | M2/M3/M4/M12/M22、`rv_l2_t42_l8_t1` |
| L2 只认 `{2081,2851,3079}`；TID1>TID28>TID49；同 TID 取最后 | 固定优先级扫描；`known_last` 覆盖 | M1/M14/M15/M24、`rv_l2_order_t49_t28_t1`、`rv_l2_nine` |
| 选中 TID≠1 → `L2_TID_FALLBACK` | 2/28/49 分支 | M1/M3/M4/M5/M15/M24 |
| 任何非白名单 L2 target（即使已知胜出）→ `L2_UNKNOWN_TARGET`，value0=首个未知、数量 | 未知扫描独立于选中；`value0=first_unknown`、`block_count=unknown_count` | M12/M24、`rv_l2_nine`/`rv_l2_t42_t1` |
| 无已知 TID → neutral + `L2_UNKNOWN_TARGET`，L8 仍禁用 | 无已知时 neutral；L8 分支不进入 | M12、`rv_l2_t42_only`/`rv_l2_t37_only` |
| 无 L2 → L8 首个 RPU 块 TID 锁定；同 TID 最后；其他 TID 忽略 | `first_tid=raw.l8.front()`；`idx` 取最后匹配 | M6–M9、`rv_l8_order_*`、`rv_unsorted_l8_t28_then_t1` |
| L8 TID 不限 `{1,28,49}`，一律用其 6 个 trim 字段 | 无条件 `trim_from_l8`；`L8_UNKNOWN_TID` 仅信息性 | M13、`rv_l8_t27/t37/t42/t48/t16_only`（与官方一致） |
| L8 mid/clip/vectors 忽略；非中性 verbose `L8_EXTRAS_IGNORED` | `l8_extras_flags`；仅选中块；verbose | M10、`rv_l8_extras`/`len12/13/19/25` |
| 无 L2 且无 L8 → neutral + `NEUTRAL_NO_TRIM` | 第三分支 | M11/M16、`rv_shot2` 等 |
| 不因缺失/重复/回退/未知 target 报错 | 全部 warning；仅关键错误抛异常 | M12–M15/M24、T1–T8、语料 59/59 ok |
| 仅 RPU 解析/CRC/缺 L1/首帧无 DM/压缩 DM 无上一帧等关键错误报错 | 时间线异常表见 §2.2；1.1.0 文本一致 | T1–T8、§4.4 parity |
| 非标准 L2 target 官方行为有意偏差、不拟合 | 只白名单；偏差表见 §5 | §4.3（8 个 unknown-target + 4 个 T16 组合） |
| 短 RPU 尾部复制完整有效元数据；`SHORT_RPU` 一次 | 复制 `OfflineFrameMeta`（含 L5/trim）；一次事件 | M17、`no_dm_tail_short` |
| 长 RPU 尾部忽略 | `active=min`；尾部 parse_error 忽略 | M18、`corrupt_tail_ignored`/`no_dm_tail_long` |
| no-DM 继承完整有效元数据（含 L5、已选 trim）；首帧无 DM 报错；verbose `NO_DM_INHERIT` | 复制 meta；mask bit13 | M19、T7、`no_dm_tail_*`/`concat_*_no_dm` |
| compressed DM base 继承、扩展块本帧；缺 L1/无上一帧报错 | `resolve_compressed`；检查 L1/prev | M20、T4/T5/T7/T8、`concat_*_compressed` |
| 独立 DM 缺 L1 报错 | 检查 | T3 |
| 记录 1.1.0 重复 2081/无 2081 报错改为不报错 | 不报错；`L2_DUPLICATE`/fallback/neutral | T10、§4.4 |

### 3.2 与 P1-A 设计/最终决策的差异与需 lead 确认点

> 以下均按“最终决策优先”实现；若 lead 希望改回设计字面，改动点很小，已注明位置。

1. **`L2_UNKNOWN_TARGET` 的 `tid` 字段（重要）**：§2.7.2 只定义 `value0/block_count/count`，且消息模板假设“无可用已知 TID → neutral”。最终决策要求“已知 target 胜出时也发”，此时原消息 `... no usable L2 TID1/28/49; using neutral trim ...` 会与事实不符，且同一 `(value0, block_count)` 下不同选中 TID 会被聚合进同一组、消息无法唯一。**原型**：`tid` = 选中的已知 TID（无已知=0）；`tid==0` 用原模板，`tid!=0` 用变体 `... unknown target_max_pq=%u ignored; using known L2 TID%u trim ...`。若 lead 坚持 `tid=0`，需另加字段或接受消息歧义。
2. **`L8_UNKNOWN_TID` 消息**：§2.7.2 写 `using neutral trim`，但最终决策 A 要求“仍使用其 trim”。**原型**消息改为 `target 1: first L8 block has unknown TID=%u; using its L8 trim in ...`。`L8_UNKNOWN_TID` 仍为默认（非 verbose）信息性 warning。
3. **`L8_TID_FALLBACK` 与 `L8_UNKNOWN_TID` 叠加**：按最终决策“selected TID != 1（含 28/49 及其他 TID）”，TID20/42/27/48 同时发 `L8_TID_FALLBACK` + `L8_UNKNOWN_TID`。注意 TID27/48 是标准 600/1000-nit TargetDisplay（P1_design_review §2.9），这里“unknown”仅指 ∉ `{1,28,49}`；**行为**（用其 trim）与官方一致，仅告警措辞可能被理解为“未知内容”。建议 lead 确认是否把标准 TID 16/18/21/27/37/38/42/48 仅从 `L8_UNKNOWN_TID` 中豁免（不影响 trim 选择）。
4. **`SHORT_RPU` 在 per-frame 模式**：§2.7.2 说“per-frame 每个事件 `count=1`”，但 `SHORT_RPU` 是 clip 级事件。**原型**在 per-frame 模式仍只发一个事件，`count=padded`、`frame_index=rpu_frames`、`frame_end=video-1`（不按补帧展开）。若 lead 要严格 `count=1`，需改为每个补帧一个事件或单独模式。
5. **per-frame 事件上限默认值**：设计未给数值；**原型**默认 **65536**（`kDefaultPerFrameEventCap`），未暴露到 ABI。若需可配置，建议加 `dvt_create_opts.reserved` 或新字段（当前 reserved 必须 0）。
6. **`TRUNCATED` 语义**：`value0=cap`、`count=被抑制事件数`、`frame_index/frame_end`=首/末被抑制事件帧；不占 cap；`none` 模式不发。设计只写 `value0=上限`；如需“cap 含 TRUNCATED”或“只报一次不报范围”，可调整。
7. **`warning_mask` 语义**：原型定义为“该帧全部 warning 条件位（含 verbose 码），与 mode 无关”；no-DM 继承帧仅 bit12、补帧仅 bit0、不继承上一帧 mask。若 lead 希望 mask 随 mode 过滤或继承上一帧，需明确。
8. **no-DM 帧的 `l2_block_count/l8_block_count/selected_*`**：原型连同上一帧完整 meta 一起复制（“完整有效元数据”），因此这些计数是来源帧的；若希望 no-DM 帧计数为 0，需只保留 trim/L1/L5/source 等有效字段。
9. **`L2_UNKNOWN_TARGET.block_count`** = **未知 target 块总数**（不是首个未知 target 的重复数）；`L8_UNKNOWN_TID.block_count` = 选中 TID 的块数；`L8_FALLBACK.block_count=0`；`L2_TID_FALLBACK.block_count` = 选中 TID 块数；`L8_MULTIPLE.block_count` = L8 总数。设计字段表未逐一写死，原型按上述约定，语料/单测已固化。
10. **`L2_NONSELECTED_DUPLICATE` 只覆盖白名单 TID**；未知 target 的重复由 `L2_UNKNOWN_TARGET.block_count` 汇总，不单独告警。
11. **L8 extras 按值判定**（`mid/clip != 2048`、`satvec/huevec != 128`），不做 `length` 门控；libdovi 缺省为中性（`[官方实测]`），结果等价；防御性覆盖 length 缺字段却非中性的畸形输入（T16 单测）。只检查**选中块**的 extras；非选中块 extras 不告警。
12. **`L2_UNKNOWN_TARGET` 聚合分组**：key 含 `tid`（选中 TID）、`value0`（首个未知）、`block_count`（未知总数）；因此“首个未知相同但未知总数不同”或“选中 TID 不同”会分成不同组。这是设计分组键的直接结果。
13. **`dvt_create_ex` + DEE**：原型对 `DVT_ENGINE_DEE` 返回 `DVT_E_ARG`（“not implemented in prototype”）。生产按设计应为：DEE 走 1.1.0 路径、只经 `warn` 发 `SHORT_RPU`（元数据 warning 是 offline 专属）。需 lead 在实现时二选一。
14. **`prototype_create_ex` 的 RPU 错误前缀**：加 `dvt_create_ex: `，与 1.1.0 的 `dvt_create: ` 风格一致；时间线函数本身不加前缀。生产 ABI 层应同样处理。
15. **`parse_rpu_nals_v2` 解析全部 NAL**（含长 RPU 尾部），尾部错误由时间线忽略；1.1.0 只解析 active 前缀。语义等价，但尾部损坏/超大 RPU 会多解析；生产可改为只解析 `min(nals, video_frames)`（需保留 `rpu_nals` 计数）。
16. **`OfflineRawFrame::parse_error`** 是原型字段；生产可改为 `parse_rpu_file` 返回 `(frames, per-frame error)` 或直接抛错（但需保留“长 RPU 尾部错误忽略”的语义）。
17. **`L8_FALLBACK` 与 `L8_TID_FALLBACK` 的 block_count 约定**：`L8_FALLBACK` 按 §2.7.2 字段表用 0，`L8_TID_FALLBACK` 用选中 TID 块数；若希望两者一致，可改。
18. **`L1/L5` 重复**：bridge 暴露 `l1_count/l5_count`，libdovi validate 限 1，本原型不产生重复告警；若 lead 希望，可加 verbose 告警（无新 code 则复用现有码不合适，需决策）。
19. **`affected_dm_metadata_id/current_dm_metadata_id/scene_refresh_flag`**：保存在 `OfflineRawFrame`，不进入 `OfflineFrameMeta`（按 P1-A §2.5）；如需诊断可加字段。
20. **`selected_tid` 类型**：`uint8_t`（L8 TID 可到 255）；L2 仅 1/28/49 或 0。

---

## 4. 测试结果

### 4.1 单元测试（51 用例 / 274 断言 / 0 失败）

`tests/test_offline_meta.cpp`，纯 `OfflineRawFrame`；完整断言见 `results_p1_b2b_meta.json` 的 `unit_tests`。M1–M24 与 P1-A §5.1 对应（M13/M24 按最终决策调整）：

| # | 用例 | 断言数 | 结果 |
|---|---|---|---|
| M1 | L2 TID 优先级 T1>T28>T49，与顺序无关 | 9 | PASS |
| M2 | L2 T1 neutral + T28 lift + L8：T1 neutral 胜出，L8 不参与 | 2 | PASS |
| M3 | L2 T28 neutral + L8 T1 lift：T28 胜出，`L2_TID_FALLBACK` | 2 | PASS |
| M4 | L2 T49 lift + L8 T1 lift：T49 胜出，fallback | 2 | PASS |
| M5 | 仅 L2 T28 / 仅 L2 T49 | 4 | PASS |
| M6 | 无 L2，单 L8 T1/T28/T49：fallback trim + warning | 6 | PASS |
| M7 | 无 L2，多 L8（T1=0.2,T28=0.4）两种顺序 | 5 | PASS |
| M8 | 无 L2，多 L8（T28=0.4,T1=0.2）：首 RPU TID 锁定 | 2 | PASS |
| M9 | 无 L2，L8 同 TID 重复：后者；`L8_MULTIPLE`+`L8_DUPLICATE` | 7 | PASS |
| M10 | L8 T1 lift + 非中性 extras：trim 仍用，extras 忽略 | 8 | PASS |
| M11 | 无 L2、无 L8：neutral + `NEUTRAL_NO_TRIM` | 4 | PASS |
| M12 | 仅 L2 未知 target + L8：neutral + `L2_UNKNOWN_TARGET`，L8 禁用 | 4 | PASS |
| M13 | 仅 L8 未知 TID（20）：**仍用其 trim** + 信息性 `L8_UNKNOWN_TID`（调整后） | 4 | PASS |
| M14 | L2 T1 重复（0.4, neutral）：后者 + `L2_DUPLICATE` | 3 | PASS |
| M15 | L2 T28 重复无 T1：后者 + `L2_DUPLICATE` + `L2_TID_FALLBACK` | 4 | PASS |
| M16 | 多帧：f0 L2、f1 L8、f2 无：逐帧独立 | 9 | PASS |
| M17 | 短 RPU：2 RPU / 4 video：尾部复制 + `SHORT_RPU` | 14 | PASS |
| M18 | 长 RPU：4 RPU / 2 video：尾部忽略 | 5 | PASS |
| M19 | no-DM 中间/末尾：继承有效元数据；verbose `NO_DM_INHERIT` | 11 | PASS |
| M20 | compressed DM：base 继承；L1/L2/L5 本地；缺 L1/无上一帧报错 | 9 | PASS |
| M21 | 独立 DM 无 L2 + L8：L8 fallback（1.2.0 变化） | 2 | PASS |
| M22 | L2 T1 neutral + L8：L2 胜出；L8 忽略（verbose 12） | 4 | PASS |
| M23 | L2 offset>2048 + 无 L5：**不夹取**（trim 原样 2867） | 3 | PASS |
| M24 | 未知 + 已知 L2 并存：已知胜出 + `L2_UNKNOWN_TARGET`（调整后） | 11 | PASS |
| W1 | aggregate 分组/帧范围/count | 5 | PASS |
| W2 | per-frame：count=1、frame_index==frame_end | 3 | PASS |
| W3 | verbose：9/12/13/14/15 仅 verbose 发 | 8 | PASS |
| W4 | none：全不发；frames/mask 仍计算 | 5 | PASS |
| W5 | 未知 target 聚合：neutral vs 已知选中分组 | 6 | PASS |
| W6 | per-frame cap + `TRUNCATED`（16） | 8 | PASS |
| W7 | `SHORT_RPU`：除 none 外各模式一个 clip 级事件 | 9 | PASS |
| W8 | 1–16 消息模板（含 10/11 变体） | 16 | PASS |
| W9 | 非连续帧聚合（0 与 2） | 2 | PASS |
| W10 | `WarningCollector` + `dispatch_offline_warnings`（含抛出回调） | 4 | PASS |
| W11 | `dvt_create_opts` 校验、mode 映射、原型参数/缺文件错误 | 18 | PASS |
| T1 | 时间线参数错误 | 2 | PASS |
| T2 | 首帧无 DM 报错 | 1 | PASS |
| T3 | 独立 DM 缺 L1 报错 | 2 | PASS |
| T4 | 压缩 DM 首帧报错 | 1 | PASS |
| T5 | 压缩 DM 缺 L1（帧号保留） | 1 | PASS |
| T6 | 空 NAL / 解析错误文本 | 2 | PASS |
| T7 | 继承链 f0 DM → f1 no-DM → f2 compressed | 5 | PASS |
| T8 | 压缩 DM 不继承上一帧 L2/L8 | 5 | PASS |
| T9 | `raw_from_bridge` overflow/count 防御 | 6 | PASS |
| T10 | 1.1.0 重复 2081/无 2081 报错不再适用 | 4 | PASS |
| T11 | warning_mask 位（code-1） | 4 | PASS |
| T12 | `try_build_offline_timeline` 不抛异常 | 2 | PASS |
| T13 | `parse_rpu_nals_v2` 空输入 / 裸 start code | 4 | PASS |
| T14 | L5 不参与选择 | 3 | PASS |
| T15 | 最大块数：8 L2 / 5 L8 | 11 | PASS |
| T16 | extras 按值判定（缺省中性；防御） | 3 | PASS |

> 说明：W3 中 f1 与 f4 的 `L8_FALLBACK` 同 key（code6/tid1/block_count0）聚合为 `frames 1..4, count 2`，这是分组键的直接结果，已在测试中固化。

### 4.2 语料测试（59 RPU / 63 帧 / 101 块 / 0 差异）

输入：`p1_design_review/probe/rpu/*.rpu`（56）+ `probe/crafted/*.rpu`（3：`rv_dup_l2_2081`、`rv_dup_l8_t1`、`rv_unsorted_l8_t28_then_t1`）。每文件用 `dvt_rpu_parse_nal_v2` 解析，`video_frames=block_order_summary` 帧数。

- **bridge 原始块 vs `block_order_summary.json`**：逐帧比较 L2/L8 的**顺序与值**（L2 target/5 trim/ms；L8 TID/length/5 trim/ms/mid/clip/vectors 0 与 5；缺省字段必须为 2048/128；length 门控；`has_v29/has_v40/scene_refresh_flag`）：**101 块 / 63 帧，0 差异**。
- **选择 vs 独立 Python 重算**（`compare_corpus.py` 中 `select_from_summary`，从 summary 的 L2/L8 列表按最终决策重算）：逐帧比较 `trim_source`、`selected_tid`、`selected_block_index`、`selected_block_count`、`l2_block_count`、`l8_block_count`、trim 6 字段、`warning_mask`、per-frame verbose 事件（code/tid/flags/block_count/value0 序列）：**0 差异**。
- 覆盖：`rv_l2_nine`（5 个 target，未知+已知并存）、`rv_l2_allfields`/`rv_l8_allfields`（6 字段非中性）、`rv_l2_ms_minus1`/`rv_l2_ms_neg0p5`（L2 ms 13-bit signed）、`rv_l8_len12/13/19/25` 与 `rv_l8_extras`（extras flags）、`rv_l8_ms1p0`/`rv_l8_ms_neg0p5`（L8 ms 12-bit unsigned）、`rv_l8_dup_t28`（dovi_tool 折叠）、crafted 重复/未排序、`rv_shot2_*`（多帧）。
- 所有 59 个文件时间线均 `ok`（无错误）；`rv_unsorted_l8_t28_then_t1` 首 L8 TID=28 → 选 T28 trim（0.4），`L8_MULTIPLE`+`L8_TID_FALLBACK`，验证“RPU 顺序首块”而非最小 TID。
- 每文件 probe 输出保存于 `out/corpus/<name>.json`。

### 4.3 cm_offline 对照（31 用例）

映射来自 `probe/scripts/run_cm_offline.sh`；官方输出为 `probe/cmout/*.tif`（P0-1b `small.tif` 单帧），参考 trim 由 P0-1b 已知输出哈希映射（neutral `0aa7f6dd…`、lift 0.2 `b89b5b45…`、lift 0.4 `23ddfecb…`）；其他哈希记为 `nonstandard`。判定逻辑见 `compare_corpus.py`。

| 用例 | RPU | 官方 targetId | 官方 trim | 我方 source/TID (slope,offset) | 判定 |
|---|---|---|---|---|---|
| eightonefirst | rv_l8_order_t1_t28 | 1 | lift 0.2 | L8/1 (1638,2458) | match |
| eighttwentyeightfirst | rv_l8_order_t28_t1 | 28 | lift 0.4 | L8/1 (1638,2458) | xml_order_deviation |
| eightshottwentyeightframeone | rv_l8_shot_t28_frame_t1 | 28 | lift 0.4 | L8/1 (1638,2458) | xml_order_deviation |
| eightfortytwoonly | rv_l8_tid42 | - | lift 0.4 | L8/42 (1229,2867) | match |
| eightfortytwothenone | rv_l8_t42_then_t1 | 42 | lift 0.4 | L8/1 (1638,2458) | xml_order_deviation |
| eightonethenfortytwo | rv_l8_t1_then_t42 | 1 | lift 0.2 | L8/1 (1638,2458) | match |
| eightsixteenonly | rv_l8_t16_only | - | lift 0.4 | L8/16 (1229,2867) | match |
| eightsixteenthenone | rv_l8_t16_t1 | 16 | lift 0.4 | L8/1 (1638,2458) | xml_order_deviation |
| eighttwentysevenonly | rv_l8_t27_only | - | lift 0.4 | L8/27 (1229,2867) | match |
| eightfortyeightonly | rv_l8_t48_only | - | lift 0.4 | L8/48 (1229,2867) | match |
| eightthirtysevenonly | rv_l8_t37_only | - | lift 0.4 | L8/37 (1229,2867) | match |
| twofortytwoonly | rv_l2_t42_only | - | lift 0.4 | Neutral/0 (2048,2048) | intentional_deviation_unknown_target |
| twofortytwothentwentyeight | rv_l2_t42_t28 | - | lift 0.4 | L2/28 (1638,2458) | intentional_deviation_unknown_target |
| twotwentyeightthenfortytwo | rv_l2_t28_t42 | - | lift 0.4 | L2/28 (1638,2458) | intentional_deviation_unknown_target |
| twofortytwothenfortynine | rv_l2_t42_t49 | - | lift 0.2 | L2/49 (1229,2867) | intentional_deviation_unknown_target |
| twofortyninethenfortytwo | rv_l2_t49_t42 | - | lift 0.2 | L2/49 (1229,2867) | intentional_deviation_unknown_target |
| twosixteenonly | rv_l2_t16_only | - | nonstandard | Neutral/0 (2048,2048) | official_nonstandard_combination |
| twosixteenthenone | rv_l2_t16_t1 | - | lift 0.2 | L2/1 (1638,2458) | match |
| twoonethensixteen | rv_l2_t1_t16 | - | lift 0.2 | L2/1 (1638,2458) | match |
| twosixteenzero | rv_l2_t16_zero | - | neutral | Neutral/0 (2048,2048) | match |
| twofortytwozero | rv_l2_t42_zero | - | neutral | Neutral/0 (2048,2048) | match |
| twosixteenthenfortytwo | rv_l2_t16_t42 | - | nonstandard | Neutral/0 (2048,2048) | official_nonstandard_combination |
| twofortytwothensixteen | rv_l2_t42_t16 | - | nonstandard | Neutral/0 (2048,2048) | official_nonstandard_combination |
| twosixteenthtwentyeight | rv_l2_t16_t28 | - | nonstandard | L2/28 (1638,2458) | official_nonstandard_combination |
| twofortytwothenone | rv_l2_t42_t1 | - | lift 0.2 | L2/1 (1638,2458) | match |
| twothirtysevenonly | rv_l2_t37_only | - | lift 0.4 | Neutral/0 (2048,2048) | intentional_deviation_unknown_target |
| twothirtyseventhtwentyeight | rv_l2_t37_t28 | - | lift 0.2 | L2/28 (1638,2458) | match |
| twofortytwowitheightone | rv_l2_t42_l8_t1 | - | lift 0.4 | Neutral/0 (2048,2048) | intentional_deviation_unknown_target |
| twofortytwowitheightoneswapped | rv_l2_t42_l8_t1_swapped | - | lift 0.4 | Neutral/0 (2048,2048) | intentional_deviation_unknown_target |
| twoliftfourwithoutlfive | rv_l2_lift04_nol5 | - | lift 0.4 | L2/1 (1229,2867) | match |
| twoliftfourwithlfive | rv_l2_lift04_l5 | - | lift 0.4 | L2/1 (1229,2867) | match |

汇总：**match 15 / xml_order_deviation 4 / intentional_deviation_unknown_target 8 / official_nonstandard_combination 4 / unexpected 0**。

要点：
- **L8 任意 TID 单块**（T42/T16/T27/T48/T37）trim 与官方输出一致（0.4）；`L8_UNKNOWN_TID`/`L8_TID_FALLBACK` 只是 warning（`[官方实测]` 输出哈希）。
- **L8 多块 4 个 xml_order 偏差**：官方 targetId 为原始 XML 首块 TID（T42/T16/T28/28），DVTrim 为 RPU 位流首块（均为 T1，因为 dovi_tool 按 TID 排序）。这是 P1_design_review §2.1/§2.5 已确认的“参考 XML 必须扁平化 shot/frame 并保持 RPU 顺序”，**不是**选择规则偏差；验收时应使用从 RPU 重建的参考 XML。
- **L2 T1 白名单 case 全部与官方一致**：`rv_l2_t16_t1`、`rv_l2_t1_t16`、`rv_l2_t42_t1`（T1 胜出，0.2）、`rv_l2_t37_t28`（T28 胜出，0.2）、`rv_l2_t16_zero`/`rv_l2_t42_zero`（neutral）、`rv_l2_lift04_l5/nol5`（0.4，无 L5 夹取）。这些用例同时验证了“未知 target 存在但已知胜出”时 trim 与官方一致。
- **8 个 unknown-target 偏差**：官方使用 T42/T37（或 T42 优先于 T28/T49、T42 与 L8 并存时 L2 胜出），DVTrim 只认白名单 → neutral 或已知 T28/T49；均发 `L2_UNKNOWN_TARGET`。**有意偏差**（最终决策）。
- **4 个 T16 组合**：官方输出 `61acc58e`（T16 only）、`72439c83`（T16+T42）、`175609d5`（T16+T28），不属于 neutral/0.2/0.4 参考；P1_design_review §2.9 标为 `[尚未确认]`（疑为按 target 插值/混合）。DVTrim 按最终决策：T16 视为未知，neutral 或已知 T28；**不拟合**。
- `twofortytwowitheightone`：L2 T42 + L8 T1，官方输出 0.4（L2 T42 胜出并禁用 L8）；DVTrim neutral（未知 L2）+ `L2_UNKNOWN_TARGET` + verbose `L8_IGNORED_BY_L2`。**有意偏差**。

### 4.4 1.1.0 错误 / 短 RPU 语义对齐（`[官方实测]`）

`scripts/check_v110_error_parity.py` 通过 ctypes 调 `DVTrim/build/v110-runtime/libdvtrim.so`（`dvt_version()=="1.1.0"`）。比较时去掉 `dvt_create: ` / `dvt_create_ex: ` 前缀。

| 用例 | 期望 | 1.1.0 rc/文本 | 本原型 status/文本 | 结果 |
|---|---|---|---|---|
| no_dm_first | error | 2 `RPU frame 0: no DM metadata and no previous frame to inherit` | 2 同文 | PASS |
| compressed_first | error | 2 `RPU frame 0: compressed DM has no previous base metadata to inherit` | 2 同文 | PASS |
| corrupt_tail (video=2) | error | 2 `RPU frame 1: parse error: Invalid RPU length: 8` | 2 同文 | PASS |
| empty_nal_first | error | 2 `RPU frame 0: empty NAL` | 2 同文 | PASS |
| no_v40 / rv_l2_allfields / rv_l2_order_t49_t28_t1 / rv_l2_dup_t1 / twoliftfourwithoutlfive / rv_l2_ms_minus1 | ok | 0 | 0 | PASS（6/6） |

- **短 RPU warning 载荷**（`rv_shot2_l2_t28_frame1_t1.rpu`，video=4）：1.1.0 旧 `dvt_warning` = `{video=4, rpu=2, padded=2, message="RPU shorter than video: video frames=4, RPU frames=2, padded frames=2"}`；新 `DVT_WARN_SHORT_RPU` = `value0=4,value1=2,value2=2,count=2,frame_index=2,frame_end=3`，message 逐字一致。PASS。
- **策略差异（有意）**：`rv_l8_only`（1.1.0 无 2081 报错；1.2.0 L8 T1 0.4）、`rv_l2_only_t28`（1.1.0 报错；1.2.0 T28 0.4）、`rv_l2_t42_only`（1.1.0 报错；1.2.0 neutral+unknown）、`rv_dup_l2_2081`（1.1.0 重复 2081 报错；1.2.0 后者 820 + `L2_DUPLICATE`）、`no_dm_tail` video=3（1.1.0 无 2081 报错；1.2.0 no-DM 继承 L8 T28 0.4）。均按决策 C 改变，`differs_as_intended=true`。
- 另：`dvt_create` 旧入口的 `dvt_warning` 语义未改；本原型只验证了旧库行为，未实现旧入口（生产集成时保持）。

### 4.5 时间线用例（17 个，全通过）

`out/inputs/` 由 `scripts/make_inputs.py` 从语料拼接/截断生成（只写本工作目录）。`create_ex_*` 走 `prototype_create_ex` + `WarningCollector`，与 `build_offline_timeline` 的对应模式事件逐字段一致。

| 用例 | video | 结果 | 要点 |
|---|---:|---|---|
| no_dm_first | 1 | error `RPU frame 0: no DM metadata and no previous frame to inherit` | 首帧无 DM |
| compressed_first | 1 | error `RPU frame 0: compressed DM has no previous base metadata to inherit` | 压缩首帧 |
| corrupt_tail_error | 2 | error `RPU frame 1: parse error: Invalid RPU length: 8` | 损坏第二 NAL |
| empty_nal_first | 2 | error `RPU frame 0: empty NAL` | 空 NAL |
| no_v40 | 1 | ok | L2 T1 allfields：slope 1393/offset 2908，无 L8，mask 0 |
| no_dm_tail_long | 2 | ok | 第 3 个 no-DM NAL 被忽略；f1 L8 T28 0.4，mask 0x24（3+6） |
| no_dm_tail_inherit | 3 | ok | f2 继承 L8 T28 0.4 + L5；mask bit13；verbose `NO_DM_INHERIT` 帧 2 |
| no_dm_tail_short | 4 | ok | f2 继承；f3 补帧 mask bit0、继承 L8 T28 0.4 + L5；`SHORT_RPU` (3..3,count1,4/3/1)；`none` 空 |
| concat_l2_plus_compressed | 2 | ok | f0 L2 T1 0.4；f1 compressed：base 继承 f0、L2 T28 0.2、L5 本地、事件 {2,12} |
| concat_l8_plus_compressed | 2 | ok | f0 L8 T1 0.4；f1 compressed：base 继承、L2 T28 0.2、L8 禁用 |
| concat_l8_plus_no_dm | 2 | ok | f1 继承 L8 T1 0.4 + L5；mask bit13；事件 {13} |
| concat_l2_plus_no_dm | 2 | ok | f1 继承 L2 T1 0.4 + L5 + L2 计数 |
| corrupt_tail_ignored | 1 | ok | 长 RPU：第 2 个损坏 NAL 被忽略；f0 L2 T1 |
| create_ex_per_frame_verbose | 2 | ok | status 0；事件与 per-frame-verbose 完全一致 |
| create_ex_aggregate | 2 | ok | status 0；事件与 aggregate 完全一致 |
| create_ex_error | 1 | error | status 2；`dvt_create_ex: RPU frame 0: no DM...`；events 空 |
| create_ex_none | 4 | ok | status 0；events 空（`none` 连 `SHORT_RPU` 也抑制）；frames 4 |

### 4.6 其他验证

- `-D_GLIBCXX_ASSERTIONS -D_GLIBCXX_DEBUG` 重新编译单测与 probe：51/51 通过；probe 对 73 个输入（59 语料 + 4 crafted_extra + 10 自造输入）全部正常退出。`[官方实测]`
- ASan/UBSan 运行时在本机未安装（`libasan.so.8`/`libubsan.so.1` 缺失），**未运行**；已用 libstdc++ debug 模式做边界检查替代。`[尚未确认]`（建议 CI 上补 ASan/UBSan）。

---

## 5. 与官方偏差清单

| # | 情形 | 官方 cm_offline | DVTrim 1.2.0（最终决策） | 性质 | 证据 |
|---:|---|---|---|---|---|
| 1 | L2 target ∉ `{2081,2851,3079}`（T42/T37/T16 等） | 使用其 trim；近似“较小 target 优先”；T16 机制异常 | 视为未知：无已知 TID → neutral；有已知 → 已知胜出；均发 `L2_UNKNOWN_TARGET` | **有意偏差**（决策 C） | 8 个 cmlog + 4 个 T16 组合；P1_design_review §2.9 |
| 2 | L8 TID ∉ `{1,28,49}`（T16/27/37/42/48 等） | 首块 TID 的 trim 被使用 | **同样使用**其 6 个 trim（最终决策 A）；仅信息性 `L8_UNKNOWN_TID` | **行为一致**；仅告警措辞（“unknown”= ∉ `{1,28,49}`） | cmlog 单块 T27/T37/T42/T48/T16 输出 0.4 与官方一致 |
| 3 | L8 多块、XML 首块 TID ≠ RPU 首块 TID | 按原始 XML 文档顺序（shot 先于 frame）锁定首块 | 按 RPU 位流首块锁定（最终决策） | **参考/规则差异**（P1_design_review 已确认；验收 XML 必须从 RPU 重建并扁平化） | 4 个 cmlog：`rv_l8_order_t28_t1`、`rv_l8_t42_then_t1`、`rv_l8_t16_t1`、`rv_l8_shot_t28_frame_t1`；crafted `rv_unsorted_l8_t28_then_t1` |
| 4 | 1.1.0 只认 L2 2081、L8 完全忽略 | 1.1.0 行为 | L2 白名单 T1/T28/T49 + L8 fallback | **有意改变**（决策 C） | §4.4：`rv_l8_only`/`rv_l2_only_t28`/`rv_l2_t42_only`/`no_dm_tail` |
| 5 | 重复 L2 2081 | 1.1.0 报错 | 后者生效 + `L2_DUPLICATE` | **有意改变**（决策 C） | §4.4：`rv_dup_l2_2081` |
| 6 | 整片无 2081 | 1.1.0 报错 | 不报错：T28/T49/L8 fallback/neutral | **有意改变**（决策 C） | §4.4 |
| 7 | 无 L5 时 `trim_offset>2048` | 官方 cm_offline 未观察到夹取（no-L5 XML 触发 validation FAIL，禁用后输出 0.4） | 不夹取，原样使用 2867 | **与官方一致**（`[官方实测]`；建议用干净 no-L5 夹具再签收） | cmlog `twoliftfourwithoutlfive`；M23 |
| 8 | L8 extras（mid/clip/vectors） | CM2.9 忽略 | 忽略；verbose `L8_EXTRAS_IGNORED` | 一致（仅诊断） | `rv_l8_extras`/`len*`；M10 |
| 9 | `L2_UNKNOWN_TARGET` 在已知胜出时也发 | 无此 warning（无 warning 机制） | 发；`tid`=选中已知 TID，消息变体 | DVTrim 诊断扩展（非渲染偏差） | M24、`rv_l2_nine`/`rv_l2_t42_t1` |
| 10 | `L8_UNKNOWN_TID` 对标准 TID27/48 等 | 无 warning | 发信息性 warning（TID∉{1,28,49}） | 仅告警；行为一致 | cmlog 单块 |
| 11 | `L2_UNKNOWN_TARGET` 的 `tid` 语义 | 无 | 选中的已知 TID 或 0 | ABI 扩展（需确认） | §3.2-① |
| 12 | 短 RPU 的 metadata warning 只统计实际 RPU 帧 | 无 warning | 补帧不重复计数；`SHORT_RPU` 单独 | 设计选择 | M17、`no_dm_tail_short` |
| 13 | `L8` fallback 条件：1.1.0 曾中性 | 官方会使用 L8 | 1.2.0 使用 L8 | **有意改变** | M21、§4.4 |

> 注：`L2_UNKNOWN_TARGET` 的 `value0` 在 `rv_l2_nine` 中为 1787（RPU 顺序第一个未知 target），`block_count=2`（1787、2112 两个未知块）；`rv_l2_t42_t28` 中为 2112、`tid=28`、`block_count=1`。这是“第一个未知 target + 未知块总数”的直接体现。

---

## 6. 未确认项 / 风险

1. **官方非白名单 L2 target 的精确机制**（T16 异常、近似“较小 target 优先”、是否插值/混合）：`[尚未确认]`；不在 1.2.0 范围，不拟合。4 个 T16 组合输出无法用简单 trim 解释。
2. **验收参考 XML 生成器**：必须从 RPU 重建、扁平化 shot/frame、保持 RPU 顺序；L2 target→TID 映射对非白名单 target 未定义（建议验收排除或标注预期偏差）。否则 L8 多块用例会与官方原始 XML 不一致（4 个 cmlog）。
3. **无 L5 夹取**：官方 no-L5 XML 触发 metadata validation FAIL（`--disable-validation` 后输出 0.4，与有 L5 相同）；建议用更干净的官方 no-L5 夹具签收 M23/偏差 #7。
4. **`L2_UNKNOWN_TARGET` / `L8_UNKNOWN_TID` 的 ABI/消息变体**（§3.2-①/②）：需 lead 确认；若要求严格按 §2.7.2 模板，需改 `tid`/消息并调整聚合。
5. **标准 L8 TID 27/48 等的 `L8_UNKNOWN_TID` 告警**：行为与官方一致，但“unknown”措辞可能误导；建议 lead 决定是否对标准 TargetDisplay 豁免该信息性 warning（不影响 trim）。
6. **`L8_TID_FALLBACK` 对任意 TID≠1**：按任务字面实现；对 TID20/42 会与 `L8_UNKNOWN_TID` 同时出现。需确认是否仅 28/49 发 `L8_TID_FALLBACK`。
7. **per-frame cap 默认值/TRUNCATED 语义**（§3.2-④/⑤/⑥）：未在 ABI 暴露；需产品/ABI 决策。
8. **`SHORT_RPU` per-frame 模式**：clip 级单事件 vs 每补帧事件（§3.2-④）。
9. **`warning_mask` 语义**（§3.2-⑦）：含 verbose、no-DM/补帧特例、不继承；若用于外部诊断需文档化。
10. **no-DM 帧的块计数/selected_* 继承**（§3.2-⑧）。
11. **`L8_FALLBACK`/`L2_TID_FALLBACK`/`L8_UNKNOWN_TID` 的 `block_count` 约定**（§3.2-⑨/⑰）。
12. **ASan/UBSan 未运行**（运行时缺失）；libstdc++ debug 已过。
13. **长 RPU 尾部解析**：原型解析全部 NAL（错误忽略）；生产可只解析 active 前缀（§3.2-⑮）。
14. **`dvt_create_ex` + DEE**：原型拒绝；生产需实现“DEE 只发 SHORT_RPU”或明确不支持（§3.2-⑬）。
15. **1.1.0 旧 `dvt_create` 默认切 cm_offline** 是产品决策（P1_design §6.3），本原型未改旧入口；集成时需在 CHANGELOG/README 明示行为变化（重复 2081/无 2081 不再报错、L8 fallback）。
16. **`video_frames` 上限**：原型检查 `> 0xFFFFFFFF` 返回 `DVT_E_ARG`；`OfflineFrameMeta.frame_index` 为 u32；1.1.0 同样限制。生产需保持。
17. **`l1_count/l5_count` 重复**：bridge 暴露但 libdovi validate 限 1；未产生告警；若未来 libdovi 放宽需决策。
18. **L8 extras 的 length 门控**：原型按值判定（缺省中性）；若未来 libdovi 改变缺省值，需回到 `length` 门控（§3.2-⑪）。
19. **`L2_UNKNOWN_TARGET` 聚合 key 中 `block_count` 为未知总数**：同一首个未知 target 但未知总数不同的帧会分组；若希望合并，需改 key（§3.2-⑫）。
20. **`L8_NONSELECTED_DUPLICATE` 对未知 TID 也发**：按“非选中 TID 的重复”字面实现（如首个 TID=1、另有两个 TID42 → 发 tid42）；未知 TID 的重复在 `L8` 中确实存在，故保留。需确认是否只对白名单 TID 发（L2 侧只对白名单发）。

---

## 7. 集成建议

### 7.1 建议的正式文件布局（仅建议，本次未改正式源码）

| 正式文件 | 来源 | 说明 |
|---|---|---|
| `DVTrim/src/cm_offline_meta.hpp` | `offline_meta.hpp` | 去掉 `parse_error`/原型注释；`OfflineRawFrame` 可留在 `cm_offline_rpu.cpp` 内部 |
| `DVTrim/src/cm_offline_select.cpp` | `offline_meta.cpp` 的选择/消息部分 | 纯逻辑，可单测 |
| `DVTrim/src/cm_offline_rpu.cpp` | `offline_rpu.cpp` + `offline_meta.cpp` 的时间线部分 | bridge v2 解析 + 继承 + 短/长 RPU；复用 `split_annexb_nals`（与 DEE 共用一个 helper 或各自保留） |
| `DVTrim/src/cm_offline_warn.cpp` | `offline_meta.cpp` 的聚合/dispatch | warning 聚合、模式、消息、`dvt_warning_fn2` 转换 |
| `DVTrim/src/cm_offline_api.cpp`（或并入 `cm29_api.cpp`） | `prototype_create_ex` + `warning_collector.hpp` 流程 | `dvt_create_ex`、`dvt_create` 的 offline 分支、clip 生命周期 |
| `DVTrim/src/cm_offline_rpu.hpp`（或放 `src/` 内） | `cm_offline_rpu.hpp`（P1-B2a） | bridge v2 镜像；不要复制到 `rpu_bridge/` |
| `DVTrim/src/cm29_api.h` | 合并 `warning_abi.h` 新增符号 | 旧 `dvt_warning`/`dvt_warning_fn` 不动；`dvt_create_ex` 加导出 map |
| 测试 | `tests/test_offline_meta.cpp` + 语料脚本 | 纯逻辑单测进仓；语料/对照可放 `experiments/v1_2/p1_b2b_meta/` |

### 7.2 替换 1.1.0 时间线/选择

- 1.2.0 默认 engine = `DVT_ENGINE_CM_OFFLINE`；`dvt_create` 旧入口按产品决策切到 offline 路径（只经旧 `dvt_warning` 发短 RPU，元数据 warning 不经旧回调）。
- offline 路径：
  1. `parse_rpu_file_v2(path)` → `std::vector<OfflineRawFrame>`（或直接桥接，错误带帧号）。
  2. `build_offline_timeline(raw, video_frames, options)` → `OfflineTimeline`（frames + warnings）。
  3. `clip->timeline = std::move(timeline)`（不可变）；`clip->params_cache = OfflineParamsCache(...)`（懒构建、线程安全，key 见 P1-A §2.6，不含 L5/target）。
  4. `dispatch_offline_warnings(clip->timeline.warnings, warn, warn_user)`；在 create 内、返回前同步完成。
  5. 旧 `dvt_create`：`warn` 为 `dvt_warning_fn`，只把 `DVT_WARN_SHORT_RPU` 转成旧 `dvt_warning{video,rpu,padded,message}`；其他事件不通过旧回调。
- **DEE 引擎**：保留 `cm29_rpu.cpp` / 旧 bridge / DEE 数学不动；`dvt_create_ex(engine=DEE)` 走旧路径并只发 `SHORT_RPU`。若本期不做 DEE 的 `dvt_create_ex`，建议返回 `DVT_E_ARG` 并写清（原型即如此）。
- **不要**复用 1.1.0 `select_trims`（无 L5 夹取、只认 2081）；offline 参数 builder 直接消费 `OfflineFrameMeta.trim`。
- 旧 `dvt_create` 的默认行为变化（重复 2081/无 2081 不再报错、L8 fallback、T28/T49 可用）需在 CHANGELOG/README 与 1.1.0 回归说明中明示。

### 7.3 `dvt_create_ex` 调用流程（生产）

见 `warning_collector.hpp` 的完整伪代码；要点：

```c
int dvt_create_ex(rpu_path_utf8, video_frames, opts, warn, warn_user,
                  out_clip, err_buf, err_cap) {
  // 1) args: path != NULL/empty, out_clip != NULL, video_frames in (0, u32max],
  //    validate_create_opts(opts) (struct_size/reserved/engine/mode).
  // 2) engine:
  //    CM_OFFLINE: raw = parse_rpu_file_v2(path);
  //                tl  = build_offline_timeline(raw, video_frames,
  //                        timeline_options_from_opts(opts));
  //                catch std::runtime_error -> DVT_E_RPU, "dvt_create_ex: " + what.
  //    DEE: legacy 1.1.0 path; only SHORT_RPU through `warn`.
  // 3) build immutable clip {timeline, lazy params cache}.
  // 4) dispatch_offline_warnings(clip->timeline.warnings, warn, warn_user);
  //    (synchronous, before return; callback exceptions swallowed per event).
  // 5) *out_clip = clip; return DVT_OK.
}
```

- `opts==NULL` → cm_offline + aggregate（非 verbose）。
- `warning_mode`：bit0 per-frame、bit1 verbose、bit2 none；per-frame 与 none 互斥；未知位/非零 reserved/`struct_size<sizeof` → `DVT_E_ARG`。
- `dvt_create` 旧入口与 `dvt_create_ex` 不混用回调；一个入口一个回调。
- 导出：`dvt_version`、`dvt_create`、`dvt_create_ex`、`dvt_destroy`、`dvt_render`；`cm29_exports.map` 增加 `dvt_create_ex`；`dvt_version()` 返回 `"1.2.0"`。
- Python：`dvt_create_ex` 回调只收集事件（复制 `message`），create 返回后逐条 `warnings.warn("DVTrim: " + message)`；不要从回调里抛异常；`none` 时不发；短 RPU 文案保持 1.1.0。
- 线程：create 单线程完成解析/选择/warning；`timeline` 不可变；render 只读 `frames[frame_index]`，不读 warning；warning 不在 render 产生。
- 诊断：`OfflineFrameMeta.warning_mask` 可留在内部（不暴露 ABI），用于测试/日志；如未来暴露 per-frame 查询，需新 API，避免改 `dvt_warning_event`。

### 7.4 建议的后续工作（不在本点）

- 将 `L2_UNKNOWN_TARGET`/`L8_UNKNOWN_TID` 的 ABI/消息变体按 lead 决策定稿（§3.2-①/②/⑤/⑥）。
- 补 ASan/UBSan CI；补 CM29Params builder 对 `OfflineFrameMeta.trim` 的消费（P1-B3）。
- 用干净 no-L5 夹具签收 M23/偏差 #7；用 RPU 重建参考 XML 签收 L8 多块用例。
- 视需要把 `l1_count/l5_count` 纳入 verbose 告警（需 ABI/语义决策）。
- 1.1.0 回归：确认 DEE 路径完全未变；旧 `dvt_create` 行为变化文档化。

---

## 8. 复现

```sh
cd /mnt/data/DV/work/v1_2/p1_b2b_meta
# 需要 P1-B2a 的 build/libdvt_rpu_bridge.a（只读复用）；如缺失先跑
#   bash /mnt/data/DV/work/v1_2/p1_bridge_v2/scripts/build.sh
bash scripts/run_all.sh          # build -> inputs -> unit -> 1.1.0 parity -> corpus/cmlog/timeline
sha256sum -c SHA256SUMS
```

单步：

```sh
bash scripts/build.sh
python3 scripts/make_inputs.py
./build/test_offline_meta > out/unit_results.json
python3 scripts/check_v110_error_parity.py
python3 scripts/compare_corpus.py
# 单个 RPU：
./build/offline_meta_probe /mnt/data/DV/work/v1_2/p1_design_review/probe/rpu/rv_l8_t42_then_t1.rpu 1
```

环境：g++ 16.2.1、Python 3.14.10、Rust/cargo（P1-B2a 已构建）、1.1.0 运行时 `DVTrim/build/v110-runtime/libdvtrim.so`、cm_offline 产物来自 P0-1b/P1-A 复核（未重跑 cm_offline）。ASan/UBSan 运行时缺失，未运行。

---

## 9. 证据与材料清单

- 机器可读结果：`results_p1_b2b_meta.json`（summary + 51 单测 + 59 语料 + 31 cmlog + 17 时间线 + 1.1.0 parity）。
- 逐文件 probe 输出：`out/corpus/<rpu>.json`（59 + 输入用例）。
- 1.1.0 parity 明细：`out/v110_error_parity.json`。
- 输入：`out/inputs/`（拼接/截断/空 NAL；由 `scripts/make_inputs.py` 生成，源为只读语料与 P1-B2a crafted RPU）。
- 构建产物：`build/test_offline_meta`、`build/offline_meta_probe`。
- 复现脚本：`scripts/`。
- 全部文件哈希：`SHA256SUMS`（含 `build/`、`out/`、源码、报告、结果；不含 `SHA256SUMS` 自身）。
- 只读依据：`DVTrim/docs/v1_2/P1_design.md`、`P1_design_review.md`、`P1_bridge_v2.md`、`DVTrim/experiments/v1_2/p1_design/interface_draft.hpp`、`DVTrim/src/cm29_rpu.cpp`、`DVTrim/src/cm29_api.h`、`p1_design_review/probe/*`、`p1_bridge_v2/*`。

**未修改**：`DVTrim/src`、`DVTrim/rpu_bridge`、`DVTrim.py`、构建文件、`DVTrim/docs`、`p1_bridge_v2/`、git；未 commit/push。
