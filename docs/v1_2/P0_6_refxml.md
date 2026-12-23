> **仓库记录说明**：本报告来自另一会话的 P0-6 研究（`work/v1_2/p0_6_refxml/`）。RPU→cm_offline 参考 XML 重建（shot/frame 扁平化、RPU 位流顺序、L1/source/MD nits/trim 反解、版本规则、case 分类与验收矩阵）；未改生产源码。材料（`ROOT_REVIEW.md`、`REPRODUCE.md`、`SHA256SUMS`、`scripts/`、`results/`、`xml/`、`logs/`、`out/`）已提交在 `experiments/v1_2/p0_6/`。
>
> 关键结果：69/69 cm_offline 运行成功、69/69 roundtrip；**29 个 case 可作 1.2.0 RGB16 0-LSB 夹具候选**（16 id_accept + 5 flatten_accept + 3 rpu_order_accept + 5 extras）；2 个 dedup DOC-ONLY；**26 个 unknown_target 排除**（有意偏差）。验收必须用 RPU 重建 XML（保留 RPU 顺序、扁平化 shot/frame），不能用原始 XML。
>
> 结论标签：`[官方实测]` / `[源码推导]` / `[外部工具事实]` / `[实验假设]` / `[尚未确认]`。

# P0-6：RPU → cm_offline 参考 XML 重建（1.2.0 RGB16 验收夹具）研究

- 日期：2026-12-23
- 角色：全新独立 Claude Code 子智能体，**spec/research only**。只写 `work/v1_2/p0_6_refxml/`；未改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建配置、正式文档；未 commit/push。
- 范围：把已有 P0-1b/P1-A review/P0-2 的 RPU 证据重建为 cm_offline 可读的参考 XML，并核查 9 个指定问题。**不实现生产 metadata bridge，不声称 L5 或 YUV420 bit-exact。**
- 标签：`[官方实测]` 本子智能体新运行 cm_offline/dovi_tool 得到的观测；`[源码推导]` 读 libdovi 3.3.2 / 现有 Python 参考 / P0-2/P1-A review 报告中的代码事实；`[外部工具事实]` 已有报告/工具输出（P0-1b review、P1-A review、P0-2、P0-2 review、cm_offline_reverse）里记录的直接测量，本轮未重跑；`[实验假设]` 机制推断；`[尚未确认]` 证据不足。
- 操作事实：cm_offline 6.0.0-alpha1（sha256 `9d77554a…485a437`），dovi_tool 2.3.4（sha256 `92bd2591…804239`）；所有本轮 cm_offline 子进程均 `CUDA_VISIBLE_DEVICES=""` 且带 `--disable-gpu`，69/69 日志均含 `GPU: none`。

---

## 0. 结论速览（逐条回答重点 1–9）

| # | 问题 | 判定 | 证据标签 |
|---|---|---|---|
| 1 | shot/frame flatten 到同一作用域 | **可行且必要**。RPU 没有 shot 对象；每帧 `vdr_dm_data` 的 L2/L8 列表就是该帧生效集。参考 XML 必须把每帧的生效块写在同一作用域（本实现：每帧一个 `<Shot>`，无 `<Frame>`）。原 XML 的 shot→frame 文档顺序不能用于 L8 首块 TID 判定。 | `[官方实测]`（新跑 69 例）+ `[源码推导]`（libdovi 生成/解析）；基线 `[外部工具事实]` P1-A review §2.5 |
| 2 | 保留 RPU block 位流顺序 | **可行且必要**。重建器按 dovi_tool export JSON 的块顺序逐个写出 L2/L8；`rv_unsorted_l8_t28_then_t1` 的 RPU 顺序 T28→T1 被保留，cm_offline 日志 `targetId=28`，与按 TID 排序的输入（`targetId=1`）输出不同（80afc6eb… vs 467e1fa0…）。 | `[官方实测]`（kcc 日志） |
| 3 | L1 = float32(code/4095) | **确认**。L1 文本用 `%.12g` 全精度 decimal，解析后 = `float32(code/4095)`；69/69 重建 XML 的 L1 与 RPU 码 0 差（float32 级）。 | `[官方实测]` roundtrip_check + `[源码推导]` P0-2 |
| 4 | L2/L8 trim 反解 lift/gain/gamma/chroma/sat/ms | **确认**。用 cm_offline 参数化（不是 dovi_tool 编码参数化）反解：`gain=S+O, lift=2O/(S+2+O), gamma=2(2/(P+2)-1), chroma=(c-2048)/2048, sat=(s-2048)/2048, ms=(m-2048)/2048`。69/69 例的 6 码全部与 RPU export 回算 0 差（libdovi f32 公式）。 | `[官方实测]` roundtrip_check；公式 `[源码推导]` P0-2 / P0-2 review |
| 5 | mastering nits = inverse-PQ(source_min/source_max codes) | **确认**。`MinimumBrightness=PQ_EOTF(source_min_pq/4095)`、`PeakBrightness=PQ_EOTF(source_max_pq/4095)`；69/69 XML 的 nits 反算回 PQ 码与 RPU source 码 0 差（≤0.51 码容差内，实测 max 0）。 | `[官方实测]` roundtrip_check；`[源码推导]` P0-2 §5 |
| 6 | L2 target_max_pq→TID（2081→1、2851→28、3079→49） | **确认，且映射是多对一**。2081→1、2851→28、3079→49 已在 P1-A review 实测；其它码（1787/2112/3388）对应多个 TID（16/18/21、42、37/38），不能唯一还原 TID。未知 target 在 26 个 `unknown_target` 类 case 中已明确标注/排除，不在 1.2.0 验收内。 | `[源码推导]` libdovi `nits_to_pq_12_bit`；`[外部工具事实]` P1-A review §2.2/§2.4 |
| 7 | L8 首块 TID 选择与重复块 | **确认**。cm_offline（CM2.9，无 L2）取“第一个 L8 块（XML 文档顺序）的 TID”锁定，然后取该 TID 的最后一个块（后者生效）。重建 XML 保留 RPU 顺序时：`rv_l8_order_t1_t28`/`rv_l8_order_t28_t1`/`rv_l8_shot_t28_frame_t1` 均 `targetId=1`，输出 `467e1fa0…`；`rv_unsorted_l8_t28_then_t1` 为 `targetId=28`。原始 RPU 重复块 `rv_dup_l8_t1`（3 个 L8：T1、T28、T1）在重建 XML 里全部保留、`targetId=1`，输出 `bbe0c881…`（0 LSB 与 Python 参考）。 | `[官方实测]`（新跑 kcc/ka/kb/kd/kce 日志） |
| 8 | v2.0.5 CM2.9 与 v5.1.0+L254 CMVersion 2 2 | **确认等价**。6 个 P0-2 case 的 v5.1.0+L254 2 2 与 v2.0.5 重建 XML 的输出 sha256 完全相同（6/6），并与 P0-2 `reffull` 的 6 个 sha 完全一致。L1/L2-only 用 v2.0.5；含 L8 必须 v5.1.0+L254 2 2（v2.0.5 无 L8）。 | `[官方实测]`（12 个新跑 p02_* 例） |
| 9 | mixed shot/frame、L8 多块、重复、T16/T42/T37 等 case 分类 | **见 §3**：共 57 个 P1-A review 派生 case（另 12 个 P0-2 交叉核对）：16 id_accept、5 flatten_accept、3 rpu_order_accept、5 extras、2 dedup_note、26 unknown_target。**验收-eligible（含 DOC-ONLY）= 16+5+3+5+2 = 31；仅“可作 1.2.0 RGB16 0-LSB 夹具候选”= 16+5+3+5 = 29**（DOC-ONLY 2 不计入）；**unknown_target 26 仅元数据研究/有意偏差（排除）**。 | `[官方实测]` 分类来自本轮 69 次运行 |

---

## 1. 实验环境、输入与材料

| 项 | 值 |
|---|---|
| 工作目录 | `/mnt/data/DV/work/v1_2/p0_6_refxml/`（只写这里） |
| cm_offline | `/mnt/data/DV/extracted/cm_offline`，6.0.0-alpha1，sha256 `9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437` |
| dovi_tool | `/home/shad/.local/bin/dovi_tool` 2.3.4，sha256 `92bd25917f33c034448690cb674eeb0d21fb3119ab54037d7f3be92873804239` |
| libdovi | 3.3.2（`~/.cargo/registry/.../dolby_vision-3.3.2`，源码只读引用） |
| 输入 TIFF | `/mnt/data/DV/work/v1_2/p0_1b_review/input/small.tif`（64×64 RGB16，sha256 `5d252c9c…9ab8afd`）；多帧用同目录 `seq/frame_###.tif` |
| cm_offline flags | `--targ 1 --disable-gpu --disable-validation`；`--source-format "rgb bt2020 pq u16 full 64x64 24fps"`，`--output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps"`；子进程 env `CUDA_VISIBLE_DEVICES=""` |
| 输入证据 | P1-A review `probe/json/*.json`（dovi_tool export，59 个），`probe/xml/*.xml`（58 个），`probe/cmout/*.tif`（31 个原 XML 输出）；P0-2 `json/<case>.json`（6 个）、`xml/ref/*`、`results_compare.json`；P0-1b review `REPORT_review.md`、`out/*.tif` 作为原 XML 参考哈希 |
| 参考 Python | `/mnt/data/DV/cm_offline_reverse/python/cm_offline_ref.py`（`parse_xml`、`render_rgb16`）与 `cm29_params.py`（`CM29Params.from_l1_l2`，`source_min_pq/source_max_pq` 直传） |

**用的已有材料，不假设其结论**：
- P1-A review `results_p1_design_review.json`、`REPORT_p1_design_review.md`（L8 顺序、shot/frame 扁平化、TID 多对一、缺省值等）。
- P0-1b review `REPORT_review.md`（L8 多块首 TID、L2 禁用 L8、重复 L2 后者生效、v2.0.5 无 L8、数字别名规则）。
- P0-2 `REPORT_p0_2.md`（L1/L2/MD 映射、v2.0.5↔v5.1.0 输出等价）、P0-2 review `REPORT_p0_2_review.md`（sourceMid clamp、L1 量化边界）。
- `cm_offline_reverse/report/appendices/META_REPORT.md`（CM2.9 元数据规则、RPU↔XML 字段表）。

---

## 2. 参考 XML 重建规则（本子智能体实现，脚本见 §5）

`scripts/refxml.py` 实现 `reconstruct(frames_json, version=None)`：

1. **作用域扁平化（问题 1）**：`frame_scope()` 把每帧 `vdr_dm_data` 的 `cmv29_metadata.ext_metadata_blocks`（L1/L2）与 `cmv40_metadata.ext_metadata_blocks`（L8）各自按原顺序取出。`reconstruct` 对每帧写一个 `<Shot>`（`Record/Duration=1`，无 `<Frame>`），因此每帧的 L2/L8 都在同一作用域、原样该帧生效集。`[官方实测]` L8 multi-TID 与 shot+frame 混合用例均与 RPU 一致。
2. **RPU 位流顺序（问题 2）**：L2 列表按 JSON 顺序写 `<Level2>`；L8 列表按 JSON 顺序写 `<Level8>`（不排序）。JSON 的块顺序就是 libdovi `blocks_ref()` 解析顺序（dovi_tool export 不重排）。`[官方实测]` `rv_unsorted_l8_t28_then_t1`（crafted）顺序 T28→T1 保留，cm_offline 日志 `targetId=28`。
3. **L1（问题 3）**：`<ImageCharacter>min avg max</ImageCharacter>`（v5.1.0 空格；v2.0.5 逗号），值 = `%.12g` 的 `code/4095`；解析后 = `float32(code/4095)`。`roundtrip_check`: 69/69 例 L1 0 差（float32）。
4. **L2/L8 trim 反解（问题 4）**：从 RPU 6 个码反解为 XML 值：
   - `S=trim_slope/2048-1, O=trim_offset/2048-1, P=trim_power/2048-1`
   - `gain=S+O; lift=2O/(S+2+O); gamma=2*(2/(P+2)-1)`
   - `chroma=(trim_chroma_weight-2048)/2048; sat=(trim_saturation_gain-2048)/2048; ms=(ms_weight-2048)/2048`
   - L2 写 `<Trim>0 0 0 lift gain gamma chroma sat ms</Trim>`；L8 写 `<L8Trim>lift gain gamma chroma sat ms</L8Trim>`。
   - 全部 `%.12g` 全精度；roundtrip_check 用 libdovi f32 解析公式反算 6 码，69/69 例 0 差。
5. **Mastering（问题 5）**：`MinimumBrightness = PQ_EOTF(source_min_pq/4095)`，`PeakBrightness = PQ_EOTF(source_max_pq/4095)`（ST2084 常量，double）。69/69 例 `PQ_OETF(nits)*4095` 反算回 source 码 0 差（容差 ≤0.51 code）。保留 11 个 preset TargetDisplay（见下）。
6. **L2 target→TID（问题 6）**：`TARGET_TO_TID={2081:1, 2851:28, 3079:49}`；其它 target 码用 research 代表 TID `{1787:16, 2112:42, 3388:37}` 仅供元数据研究，并在 `unknown_values` 中标注（`unknown_target` 类，**排除出 1.2.0 验收**）。这个映射多对一（1787 也对应 18/21，3388 也对应 37/38）——不能从 target 码唯一还原真实 TID。
7. **L8 首块 TID / 重复（问题 7）**：写出的 L8 列表顺序即 RPU 顺序；cm_offline 的日志 `N Level8 trims found at frame f, using trims for targetId=X` 可见其锁定结果。原 XML 里 shot 先 scan 的文档顺序在重建 XML 中不再出现（每帧一个 shot，块按 RPU 顺序）。重复块保留（`rv_dup_l8_t1` 3 个 L8：T1、T28、T1 均写出并已观测）。
8. **版本（问题 8）**：`any_l8 → v5.1.0`（`<Version>5.1.0</Version>`，`<Level254><DMMode>0</DMMode><DMVersion>2</DMVersion><CMVersion>2 2</CMVersion></Level254>`）；只有 L1/L2 → `v2.0.5`（`<AlgorithmVersions>2,2</AlgorithmVersions>`）。p02 6 个 case 的 v510/v205 重建输出 6/6 互相同 sha 且 = P0-2 reffull 已验 sha（neutral `bb67eb50…`, lift `80afc6eb…`, full `5668a933…`, asym `e45a8e25…`, other `d4513793…`, wide `328dc53e…`）。
9. **L8 extras**：cm_offline 的 XML parser 对 `<Level8>` **要求** `<MidContrastBias>`、`<HighlightClipping>`、`<SaturationVectorField>`、`<HueVectorField>` 四个子节点（缺任一 → `FAIL xml/parser: missing XML tag …`）。重建器总是写出这四个（用 libdovi 缺省 2048/128→0）；`length` 变体（12/13/19/25）的 values 按 RPU 值写回（mid/clip → (code-2048)/2048，vec → (code-128)/128）。这些字段在 CM2.9 fallback 下被忽略（输出与 neutral 等价，见 §3 extras 类）。

> 说明：dovi_tool 2.3.4 用 `s nits` 的整数 PeakBrightness（`u16`）转源码，而 cm_offline 接受浮点 nits。本重建只给 cm_offline 读，非回灌 dovi_tool；故写反量化浮点 nits。若需回灌 dovi_tool，须另取整除。`[源码推导]`

---

## 3. case 分类与验收矩阵（问题 9）

完整清单：`results/case_list.json`、`results/CASE_LIST.md`、`results/acceptance_matrix.tsv`。**57 个 P1-A review 派生 case**（6 类）：

| class | n | 定义 | 本轮 rc0 | cm_offline vs Python 参考 0-LSB | 1.2.0 RGB16 验收 |
|---|---:|---|---:|---|---|
| `id_accept` | 16 | 仅 known TID {1,28,49}；RPU 顺序 L8 多块 / L2 多 TID / allfields / ms / L2+L8 / 2 帧 shot-level | 16 | **16/16 0 LSB**（逐像素） | **ACCEPT-CORE** |
| `flatten_accept` | 5 | 需要 shot/frame 扁平化后才一致（shot L8 T28+frame T1、shot L2 T28+frame T1、两帧合并/覆盖） | 5 | **5/5 0 LSB** | **ACCEPT-CORE** |
| `rpu_order_accept` | 3 | crafted RPU（libdovi 3.3.2 写）：未排序 L8 T28→T1、重复 L2 2081 追加末尾、重复 L8 T1 追加末尾 | 3 | **3/3 0 LSB** | **ACCEPT-RPUORDER**（仅 bitstream-order 固定点，不是 dovi_tool 可产输入） |
| `extras` | 5 | L8 mid/clip/satvec/huevec 非零 + length 12/13/19/25 | 5 | **5/5 0 LSB**（CM2.9 ignores extras） | **ACCEPT-AUX** |
| `dedup_note` | 2 | dovi_tool 已折叠 XML 重复（L8 T28 重复、L2 T1 重复） | 2 | 2/2 0 LSB | DOC-ONLY（RPU 无重复，仅记录 dovi_tool 行为） |
| `unknown_target` | 26 | L2 target 非 {2081,2851,3079} (1787/2112/3388) 或 L8 TID 非 {1,28,49} (16/27/37/42/48) | 26 | 不适用（本重建给 research TID；不是 1.2.0 规则） | **EXCLUDE**：元数据研究 / 有意偏差 |

**读数**：ACCEPT-CORE 21（16+5）+ ACCEPT-RPUORDER 3 + ACCEPT-AUX 5 = **29 个可作 1.2.0 RGB16 0-LSB 夹具候选**（其中 3 个 crafted RPU 只在“RPU 位流顺序”固定点上；5 个 extras 仅 CM2.9 忽略 extras）；DOC-ONLY 2 不计入验收；**26 个 unknown_target 只属元数据研究/有意偏差**。
（本轮 P0-2 12 个交叉核对另计，不算 1.2.0 L8 夹具。）

### 3.1 关键差异（原 XML vs 重建；maxdiff/差异像素来自 `roundtrip_check.json`）

- **`rv_l8_order_t28_t1`**：原 XML 文档 T28→T1（先出现 T28）cm_offline = `23ddfecb…` (0.4)；重建 XML（RPU T1→T28） = `467e1fa0…`；两者 maxdiff 36704 / 3072/4096 px 差。`[官方实测]`
- **`rv_l8_shot_t28_frame_t1`（mixed shot/frame 混合 TID）**：原 XML shot T28=0.4 → `targetId=28` 输出 `23ddfecb…`；重建（RPU 扁平 T1→T28）→ `targetId=1` 输出 `467e1fa0…`；maxdiff 36704。**必须用重建 XML；原 XML 会与 DVTrim 按 RPU 顺序的选择不一致。** `[官方实测]`（也复现 P1-A review 的结论）
- **`rv_l8_order_t1_t28`**：原 XML 与重建顺序相同（T1→T28），但原 XML 的 L8Trim 用了 dovi_tool 编码值/lift 量化，输出仍有 66 LSB 差（2912/4096 px）：这说明“原始 XML 的十进制值经 12-bit 量化后不能恢复”；验收必须对比重建 XML（与 P0-2 结论一致）。
- **`rv_l8_t16_only` / `rv_l8_t27_only` / `rv_l8_t48_only` / `rv_l8_t37_only`**：原 XML 输出 `23ddfecb…` (0.4) 或 `61acc58e…`；重建 XML 的 research TID 映射使 cm_offline 走 target 1 的 `unknown→` 分支（不同输出）。这些是 **未知 TID 有意偏差**，排除。
- **`rv_l2_t16_only`**：原 XML 输出 `61acc58e…`；重建（research TID 16）`bb76cef3…`，maxdiff 47（2528/4096 px）。T16 官方行为有插值异常（P1-A review），**尚未确认**；不纳入验收。
- **`rv_l2_lift04_l5` vs `nol5`**：重建两者同为 `80afc6eb…`（原 XML 两者也同 `23ddfecb…`，逐像素相等），**无 L5 夹取** 复现。`[官方实测]`
- **`rv_l2_ms_minus1`**：重建 L2 `ms_weight=-1` → XML ms = `(-1-2048)/2048 = -1.00048828125`；cm_offline 日志出现 `FAIL cm_offline/CM29Config: setTrim: expected -1 <= MultiScale <= 1` 但 rc=0、输出 `80afc6eb…` = 0 LSB（target 1 SDR ms 惰性）。**注意这一 FAIL 行**：这是 cm_offline 的 `ms` 边界告警，不是重建错误。`[官方实测]`

---

## 4. 逐条重点核查证据

### 4.1 shot/frame flatten（问题 1）

- 事实：RPU 没有 shot 对象；libdovi 的 `DoviRpu/vdr_dm_data` 是逐帧结构；dovi_tool 生成时把 shot 块铺到 shot 内每一帧、frame 同 TID 替换/不同 TID 合并（P1-A review §2, `[源码推导]`；P0-1b review `[外部工具事实]`）。
- 本轮：`flatten_accept` 5 例（`rv_l8_shot_t28_frame_t1`, `rv_l2_dup_t28_shot_frame`, `rv_shot2_l8_t28_frame1_t1`, `rv_shot2_l8_t28_frame1_t28`, `rv_shot2_l2_t28_frame1_t1`）重建 XML 每帧一个 `<Shot>`，69 次运行中这些 rc=0、Python 参考 0 LSB。
- 证据：`results/recon_manifest.json` 每个 case 的 `frames[i].l2_order/l8_order`；`results/cm_offline_recon_runs.json` 逐帧输出 sha；`results/roundtrip_check.json` 的 `diffs` 显示 mixed shot/frame 原 XML ≠ 重建（`rv_l8_shot_t28_frame_t1` maxdiff 36704）。
- **未确认**：若某编码器只在 shot 首帧写 L2、后续帧不写，DVTrim/参考 XML 都无法恢复 shot 作用域；本轮所有证据来自 dovi_tool，其它编码器行为 `[尚未确认]`。

### 4.2 RPU block 位流顺序（问题 2）

- `reconstruct()` 按 JSON 块顺序逐个写 L2、L8，不排序、不合并。
- 新跑：`rv_unsorted_l8_t28_then_t1`（crafted，RPU 顺序 T28→T1）→ cm_offline 日志 `2 Level8 trims found at frame 0, using trims for targetId=28`，输出 `80afc6eb…`（0.2-lift，因为 T28 是 0.4-lift？由该 case 的 T28=0.4 块对应）。与 `rv_l8_order_t1_t28`（`targetId=1`, `467e1fa0…`）不同 —— **证明顺序保留生效**。
- `rv_dup_l2_2081`（crafted，v29 末尾重复 2081 slope+1）和 `rv_dup_l8_t1`（crafted，v40 末尾重复 T1 slope+1）重建 XML 后 cm_offline 也 0 LSB 与 Python 参考一致；`rv_dup_l8_t1` 的 `targetId=1` 日志出现 2 个 Level8 trims（block 总数为 3，N 的口径 `[尚未确认]`；见 §4.7）。
- **注意**：dovi_tool 生成的 RPU 是排序后的（L2 target 升序、L8 TID 升序）；非 dovi_tool/原生 RPU 的顺序由 libdovi parse 保持。本轮 crafted RPU 证明确实可观测到非排序顺序，并证明重建保留该顺序。

### 4.3 L1 float32（问题 3）

- `refxml.l1_from_codes()` 用 `%.12g` 输出 `code/4095`（例 0.300122100122）；`verify_roundtrip.py` 解析 XML 后 `float(np.float32(x))` 与 `float(np.float32(code/4095))` 逐位相等 → 69/69 例 0 差。
- 复核 P0-2 的结论：P0-2 曾验证 6 位小数会 1 LSB 差、全精度 0 差；本轮重建沿用全精度。`[官方实测]`（新 69 例 roundtrip）；6 位对比是 `[外部工具事实]` P0-2 §3。

### 4.4 L2/L8 trim 反解（问题 4）

- 公式（cm_offline 参数化，**不是** dovi_tool 的编码参数化）：
  `S=trim_slope/2048-1; O=trim_offset/2048-1; P=trim_power/2048-1; gain=S+O; lift=2O/(S+2+O); gamma=2*(2/(P+2)-1); chroma=(chroma_w-2048)/2048; sat=(sat-2048)/2048; ms=(ms-2048)/2048`。
- 例：`rv_l8_allfields` 与 `rv_l2_allfields` 的 6 码 1393/2908/1676/2662/2867/3072 → XML：lift=0.399906998372, gain=0.10009765625, gamma=0.199785177229, chroma=0.2998046875, sat=0.39990234375, ms=0.5；两者重建 XML 均输出 `5c977e6b…` 且 Python 参考 0 LSB（证明两路径等价）。
- `rv_l8_allfields` 的 L8Trim 符号是 `L8Trim[lift,gain,gamma,chroma,sat,ms]`，`L2 Trim pos3–8` 同 6 项；由 libdovi parser 的两段公式逐字相同确认（`[源码推导]` `xml/parser.rs:610-670, 702-850`）。
- 全 4096 码 roundtrip 不是本轮新造（见 §5 的有限实验），但 69 例 + 6 个 P0-2 case 覆盖 lift 0/0.2/0.4/0.6、allfields、ms 负值、ms 1.0 等。

### 4.5 mastering nits（问题 5）

- 6 个 P0-2 重建（x2 版本）和 57 个 P1-A 重建的 MD nits 均由 `PQ_EOTF(source_code/4095)` 得出；`verify_roundtrip.py` 的 MD 反算检查 69/69 OK。
- 背景（`[外部工具事实]` P0-2）：`MD 0.0001/1000 → codes 7/3079 → nits 0.000104340545/1000.600637`；`PQ(code/4095)` 相对原 nits 有 +2.53%/+0.0087% 偏差，但这是 RPU 12-bit 码的固有量化。重建用反量化 nits，不保留原 XML 的十进制 nits。

### 4.6 L2 target→TID（问题 6）

- `TARGET_TO_TID = {2081:1, 2851:28, 3079:49}` 由 `nits_to_pq_12_bit`（libdovi `utils.rs`）复算：PQ(100)*4095=2081、PQ(600)=2851、PQ(1000)=3079；`[源码推导]` + P1-A review `[外部工具事实]`。
- 其它：PQ(48)=1787 → TID16/18/21；PQ(108)=2112 → TID42；PQ(2000)=3388 → TID37/38。**多对一**，不能还原真实 TID。
- 未知 target 类 case 全在 `unknown_target`（26 个），本轮 `unknown_values` 字段列出：如 `rv_l2_t42_only` → `[2112]`，`rv_l2_t16_only` → `[1787]`，`rv_l8_t42_then_t1` → `[42]`，`rv_l8_t16_only` → `[16]`。
- **验收边界**：1.2.0 用户决策是未知 target/TID 视为不可用→中性+warning（P1-A review 记录）。26 个 unknown_target 本轮用 research TID 映射重建、仅用于观察官方行为，**明确排除**出 1.2.0 RGB16 0-LSB 验收。

### 4.7 L8 首块 TID / 重复（问题 7）

- 重建 XML（保留 RPU 顺序）实测：
  - `rv_l8_order_t1_t28` (RPU T1→T28) → `targetId=1`；`rv_l8_order_t28_t1` (RPU 也是 T1→T28) → `targetId=1`；`rv_l8_shot_t28_frame_t1` → `targetId=1`；`rv_l8_order_t49_t28_t1` (T1→T28→T49) → `targetId=1`。
  - `rv_unsorted_l8_t28_then_t1`（RPU T28→T1，crafted）→ `targetId=28` → 输出 `80afc6eb…`（与 `rv_l8_order_t1_t28` 的 `467e1fa0…` 不同）。
  - `rv_l8_dup_t28`（dovi_tool 折叠后单个 T28）；`rv_dup_l8_t1`（crafted 3 个 L8：T1→T28→T1）重建后 cm_offline 输出 `bbe0c881…`（0 LSB 与 Python 参考）；日志 `2 Level8 trims found at frame 0, using trims for targetId=1`（N=2 与 3 块不一致，可能按不同 TID 计数；N 的确切含义 `[尚未确认]`）。实际观测是 `targetId=1` 与 0-LSB 匹配。
- P0-1b review `[外部工具事实]` 的原始 XML 文档顺序观察（shot 先于 frame 扫描）与 P1-A review 的时序一致；本轮用重建 XML（每帧按 RPU 顺序）确认官方取“第一个 L8 块 TID”。
- **未确认**：「第一个 L8 块 TID」机制是行为归纳（P0-1b review `[实验假设]`），未反编译二进制。

### 4.8 v2.0.5 / v5.1.0+L254 2 2（问题 8）

- 本轮 P0-2 重建：6 case × (v510 v205) 共 12 次新跑，`results/p0_6_analysis.json` 的 `p02` 中每个 `matches_p02_reffull` = true；v510 与 v205 各自输出 sha 相同（`bb67eb50…` neutral, `80afc6eb…` lift, `5668a933…` full, `e45a8e25…` asym, `d4513793…` other, `328dc53e…` wide）。`[官方实测]`
- 57 个 P1-A 重建 case 的版本由 `any_l8` 决定：29 个 v510（有 L8）、28 个 v205（仅 L2/L1）。v2.0.5 无 L8 → 不能用于 L8 case（P0-1b review 已证实 v2.0.5 + `<DolbyEDR level="8">` 解析失败）。
- v5.1.0 的 `<Level254><CMVersion>2 2</CMVersion>` 是 cm_offline 判定 CM2.9 的信号（META_REPORT `[外部工具事实]`：v5.1.0 without L254 → warning + CM4.0 default；v5.1.0 with L254 4.x → CM4.0）。本轮重建 v510 输出日志均为 `Content Mapping Algorithm: CM 2.9`（69/69 日志检查）。
- **注意**：P1-A review 说 cm_offline 6.0.0-alpha1 对 v5.1.0 XML 的 validation 会失败（L9/L11 不支持 / Level11 missing），需要 `--disable-validation`；本轮用 `--disable-validation`，输出 sha 与 P0-2 reffull 完全相同。`[官方实测]`

### 4.9 case 分类（问题 9）

见 §3 表。关键细节：
- **mixed shot/frame**：`rv_l8_shot_t28_frame_t1`（flatten_accept, ACCEPT-CORE）必须用重建 XML；原 XML 与重建 36704 LSB 差异（`roundtrip_check.json`）。
- **L8 多块**：`rv_l8_order_t1_t28`, `rv_l8_order_t28_t1`, `rv_l8_order_t49_t28_t1`（id_accept, ACCEPT-CORE）；全部 0 LSB 与 Python 参考。
- **重复**：`rv_l2_dup_t1`, `rv_l8_dup_t28` 是 dovi_tool 折叠后的 dedup_note（不是真正 RPU 重复）；真正 RPU 重复是 crafted `rv_dup_l2_2081`, `rv_dup_l8_t1`（rpu_order_accept，3 个里的 2 个）。
- **T16/T42/T37**：全部 `unknown_target`，**有意偏差**（1.2.0 规则按用户决策 2 视为不可用→中性+warning；官方 cm_offline 有更宽/异常行为，见 P1-A review `[外部工具事实]`）。
- **L2+L8 混合**：`rv_l2_t28_l8_t1`（id_accept；L2 存在时 L8 被忽略，重建 XML 的 L2 T28 为 neutral? 实际输出 `80afc6eb…` 与 Python 0 LSB）。

---

## 5. 有限可复现实验清单（本轮实际执行）

所有脚本/输入/输出/日志在 `work/v1_2/p0_6_refxml/`；命令见 `REPRODUCE.md`。

| 实验 | 内容 | 规模 | 结果 |
|---|---|---:|---|
| E1 | `build_recon.py` 重建 57 个 P1-A review case + 12 个 P0-2 case 的参考 XML | 69 XML | `recon_manifest.json`，SHA 见 `SHA256SUMS` |
| E2 | `run_cm_offline.py` 用重建 XML 跑 cm_offline（`CUDA_VISIBLE_DEVICES=""`, `--disable-gpu`） | 69 runs / 73 frame 输出 | **69/69 rc=0**；69/69 日志 `GPU: none`；输出在 `out/`，日志 `logs/` |
| E3 | `verify_roundtrip.py` 重建 XML ↔ RPU 码 roundtrip（L1、L2/L8 6 码、MD nits、dovi_tool f32 编码公式） | 69 XML × frames | **69/69 roundtrip OK**；`roundtrip_check.json` |
| E4 | 原 XML vs 重建 XML cm_offline 输出差异（P1-A review 31 个原 XML 输出） | 30 有交集 case | 30/30 不等；见 §3.1 表 |
| E5 | Python 参考 `cm_offline_ref.render_rgb16` vs cm_offline（重建 XML） | 31 个 acceptance-eligible case（id+flatten+rpuorder+extras+dedup） | **31/31 逐像素 0 LSB**（`p0_6_analysis.json` `py_ref_0lsb`；其中 29 个 0-LSB 夹具候选 + 2 个 DOC-ONLY） |
| E6 | P0-2 版本等价（v5.1.0+L254 2 2 vs v2.0.5，6 case） | 12 runs | 6/6 输出 sha 相同且 = P0-2 reffull |

**边界/未做**：
- L5 / YUV420 bit-exact：**不在本报告范围，未做，也不声称**。本报告只涉及 RGB16→RGB16（源/目标都是 64×64 rgb u16）。
- 4K/多帧大图、`--targ 28/49` 的渲染（本轮全部 `--targ 1`）、CM4.0：未做。
- L8 多块 >5（dovi_tool 拒绝，P1-A review）、未知 TID 官方精确规则（T16 插值异常）：`[尚未确认]`，只标注不解决。
- `rv_l2_t16_only` 等 unknown_target 的重建用 research TID 16/42/37；**不是** 1.2.0 规则，不能作为验收。

---

## 6. 明确的“可作 1.2.0 RGB16 0-LSB 验收”与“仅元数据研究/有意偏差”

**可作验收（29 个）**：
- `id_accept` 16 + `flatten_accept` 5：**ACCEPT-CORE**。用重建 XML（从 RPU）作为 cm_offline 参考；本轮 21/21 与 Python 参考 0 LSB。
- `rpu_order_accept` 3：**ACCEPT-RPUORDER**。只用 crafted RPU（libdovi 写出、非 dovi_tool 生成）作固定点；用重建 XML，本轮 3/3 0 LSB。
- `extras` 5：**ACCEPT-AUX**。L8 extras/length 变体，CM2.9 忽略 extras；本轮 5/5 0 LSB。

**仅元数据研究/有意偏差（剔除出验收）**：
- `unknown_target` 26：L2 target ∈ {1787, 2112, 3388} 或 L8 TID ∈ {16, 27, 37, 42, 48}。1.2.0 用户决策：未知 target/TID 视为不可用→中性+warning。官方 cm_offline 行为更宽（见 P1-A review `[外部工具事实]`：L2 T42/T37/T16 应用，L8 TID16/27/37/42/48 应用；L2 “smaller target first”+T16 异常）。**偏离且不验收。**
- `dedup_note` 2：dovi_tool 已在 generate 时折叠重复同 TID；RPU 本身不含重复，所以不能作为“重复块”验收；真正的重复块只有 crafted `rv_dup_*`。
- **原 XML 的任何输出**（非 RPU 重建）：不得作为验收基准。P0-2 及本轮 §3.1 都显示原 XML 的十进制值经 RPU 12-bit 量化不可恢复；差异最高 107 LSB（P0-2 asym）与 36704 LSB（本轮 mixed shot/frame 因顺序不同）。

---

## 7. 未确认/限制

1. `[尚未确认]` 未知 target/TID 的官方精确机制（T16 插值异常、L2 “smaller-target-first” 规则的来源）；只用作排除边界，1.2.0 规则按用户决策 2。
2. `[尚未确认]` L8 多块“第一个块 TID 锁定”的行为机制（只由 14 个 P0-1b review 观测 + 本轮 69 重建验证归纳；未反编译）。
3. `[尚未确认]` v5.1.0 XML 的 validation（L9/L11）细节；本轮依赖 `--disable-validation`，与 P0-2 一致。
4. `[尚未确认]` 非 dovi_tool 编码器对 shot 级元数据是否物化到每帧；本轮只覆盖 dovi_tool RPU 与 crafted libdovi RPU。
5. `[尚未确认]` `rv_l2_ms_minus1` 的 `FAIL ... setTrim: expected -1 <= MultiScale <= 1` 是否会影响非 SDR target；本轮只观察 target 1（输出 0 LSB，ms 惰性）。
6. `[尚未确认]` 非中性 L1 / `sourceMid` clamp（P0-2 review 已闭合公式，本轮未新测）；重建只忠实写 L1 码。
7. `[尚未确认]` 其它 target (28/49) 的渲染与 L8 插值（P1-A review 标注）。
8. 未做 L5 / YUV420 相关任何研究；**本报告不声称解决 L5 或 YUV420 bit-exact**。

---

## 8. 材料索引

参见 `REPRODUCE.md` 与 `SHA256SUMS`。核心：
- `REPORT.md`（本文件）、`REPRODUCE.md`、`SHA256SUMS`
- `results/case_list.json`（57 case 分类 + 逐 case sha/0-LSB）、`results/CASE_LIST.md`、`results/acceptance_matrix.tsv`
- `results/recon_manifest.json`（69 重建 XML 的路径/版本/每帧 L1/L2/L8 顺序/unknown）
- `results/cm_offline_recon_runs.json`（69 runs：rc、cmd、log、outputs sha）、`results/alias_map.json`
- `results/p0_6_analysis.json`、`results/roundtrip_check.json`
- `scripts/refxml.py`、`build_recon.py`、`cases_p0_6.py`、`run_cm_offline.py`、`analyze.py`、`verify_roundtrip.py`、`make_tables.py`
- `xml/recon/*.xml`（69）、`logs/*.log`（69）、`out/*.tif`（73）
- 只读输入：P1-A review `probe/json/`（`rv_*.json`）、P0-2 `json/`、`cm_offline_reverse/python/`。

---

## 9. 环境/模型/effort/Bypass 可核验信息

- 模型：`ANTHROPIC_MODEL=cn:deepseek-v4.1-flash`（`CCR_CLAUDE_CODE_MODEL` 同；`ANTHROPIC_DEFAULT_OPUS_MODEL=global:deepseek-v4.1-flash`，`ANTHROPIC_DEFAULT_SONNET_MODEL=global:deepseek-v4.1-flash`，`ANTHROPIC_DEFAULT_FABLE_MODEL=cn:deepseek-v4.1-flash`）。这是本会话环境变量可核验值；是否等于服务端实际模型**无法从本会话确认**。
- effort：`CLAUDE_EFFORT=high`（环境变量）。
- Bypass：本进程 `/proc/<pid>/cmdline` 含 `--permission-mode bypassPermissions --allow-dangerously-skip-permissions --no-session-persistence`（`ps -ww -p $CLAUDE_PID -o args=` 可复现）；`~/.claude/settings.json` 有 `skipDangerousModePermissionPrompt: true`。会话 sdk/entrypoint：`CLAUDE_CODE_ENTRYPOINT=sdk-ts`，`CLAUDE_AGENT_SDK_VERSION=0.3.263`，`CLAUDE_CODE_SESSION_ID=8192a3f4-262a-426e-80a1-48aba18714ee`，`AI_AGENT=claude-code_2-1-263_agent`。
- **无法确认**：服务端实际 token/模型路由、是否启用额外工具权限（仅能确认上述环境变量与进程参数）。DVTrim 仓库状态（只读核对）：HEAD `63c9285`、分支 `v1.2.0`、无修改（`git status --short` 空；本子智能体未 commit/push）。
