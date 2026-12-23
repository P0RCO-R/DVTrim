> **独立复核结果（2026-12-23）**：6 条关键结论全部 **confirmed**（独立子智能体用 49 个新用例复核；详见 [P0_1b_review.md](P0_1b_review.md)）。复核新增：L8 多块不按 TID 优先级（第一个 L8 块的 TID 锁定 + 同 TID 后者生效）；L8Trim 非零时 mid/clip/vectors 仍忽略。产品规则仍需 lead/用户决策，尚未修改实现。
>
> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_1_l2l8/REPORT_boundary.md`。脚本、XML、结果、日志已提交在 `experiments/v1_2/p0_1b/`；输入/输出 TIFF 留在工作目录（sha256 见 `results_boundary.json`）。
>
> 结论标签：`[官方实测]` = cm_offline 实际运行；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-1b：cm_offline CM2.9 target 1 的 L2/L8 边界、全局 L2 规则、重复 L2、多帧序列、v2.0.5+L8 实测

- 日期：2026-12-23
- 范围：`lima`–`tango` 单帧 9 例 + `seqA`–`seqE` 3 帧 5 例；另加 12 个**补充判别用例**（`supp*`）用于消除原用例的歧义。
- 未重做 P0-1a 的 `alpha`–`kilo`；仅复用其输出作参考。未修改正式源码、未改动 git、未 commit。
- 所有写入均在 `/mnt/data/DV/work/v1_2/p0_1_l2l8/` 下。

## 1. 环境 / 工具 / 命令 / flags

- 工具：`/mnt/data/DV/extracted/cm_offline`，`cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da) built Dec 11 2026 06:22:09`（官方 Dolby 工具；未使用 DEE/dee_dv_renderer/dvcmrenderer）。
- 工作目录：`/mnt/data/DV`（命令中的相对路径均相对此目录）。
- flags（F1）：`--targ 1 --disable-gpu --disable-validation`
- 输入/输出格式：
  - `--source-format "rgb bt2020 pq u16 full 64x64 24fps"`
  - `--output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps"`
- 单帧命令模板：
  ```
  cm_offline -m work/v1_2/p0_1_l2l8/xml/<case>.xml \
      work/v1_2/p0_1_l2l8/input/small.tif \
      work/v1_2/p0_1_l2l8/out/<case>.tif \
      --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
      --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
      --targ 1 --disable-gpu --disable-validation
  ```
- 多帧命令模板（`###` 帧号模板）：
  ```
  cm_offline -m work/v1_2/p0_1_l2l8/xml/seqX.xml \
      work/v1_2/p0_1_l2l8/input/seq/frame_###.tif \
      work/v1_2/p0_1_l2l8/out/seqX_###.tif <同上 flags/format>
  ```
  实测输入模板 `frame_###.tif` 可读 3 帧，输出生成 `seqX_000/001/002.tif`，日志 `Wrote frame 0/1/2`。
- 输入：`input/small.tif` 与 `input/seq/frame_00{0,1,2}.tif` 四者 sha256 完全相同（`5d252c9c…8afd`，即三帧内容与 `small.tif` 相同）；它们也与 `/mnt/data/DV/work/reverse_meta/meta/assets/seq/frame_000..002.tif` 逐字节相同，实际命令使用工作目录内的副本（`input/seq/`）。
- 参考基准（P0-1a 已产出，`out/`）：
  | 参考 | 含义 | sha256（前 16 位） |
  |---|---|---|
  | `alpha` | L2 TID1 neutral，无 L8（中性基准） | `0aa7f6dd1874ab0d` |
  | `bravo` | L2 TID1 lift=0.4，无 L8 | `23ddfecbc9e1742c` |
  | `foxtrot` | 无 L2 + L8 TID1 lift=0.4 | `23ddfecbc9e1742c`（= bravo） |
  | `echo` | L2 TID1 lift=0.4 + L8 TID1 lift=0.2 | `23ddfecbc9e1742c`（= bravo） |
  | `suppRef02`（本实验新增） | L2 TID1 lift=0.2，无 L8 | `b89b5b45fdd63531` |
  - `alpha` vs `bravo`：max diff **47956**、mean 12684.34（8896/12288 像素变化）；`suppRef02` vs `alpha` 36195、vs `bravo` 36759。基准可区分。

## 2. XML 核对

用 `check_xml.py` 批量核对 `Version / CMVersion / TID / Trim / L8Trim / Frame 数 / Shot 数 / L8 位置`，结果 `xml_check.json`。**未发现需要修正的字段**；`lima`–`sierra`、`seqA`–`seqE`、`v205_l8_ref` 的 sha256 与 `cases.json` 一致。

- `lima`–`quebec`、`seqA`–`seqE`：`<Version>5.1.0</Version>`，`<CMVersion>2 2</CMVersion>`，`DolbyLabsMDF` 5_1_0 命名空间。
- `romeo`/`sierra`/`tango`：v2.0.5（根元素 `version="2.0.5"`，`<AlgorithmVersions>2,2</AlgorithmVersions>`，**无 `<Version>` 子元素、无 `<CMVersion>`、无 `<Frame>` 级条目**，仅 shot 级）。
- `tango` 的 XML 文件是 `xml/v205_l8_ref.xml`（`cases.json` 映射；不存在 `xml/tango.xml`）。
- 帧数：`seq*` 均 1 shot、3 Frame（EditOffset 0/1/2）；其余单帧均 1 shot、1 Frame。
- `papa`/`quebec` 的重复 L2 只在 shot 级，Frame 级无 L2（与任务描述一致）。

## 3. 单帧用例结果

记号：`=X` 表示与参考 X **bit-identical**（max diff 0）；`≠X(47956)` 表示 max diff 47956。全部成功用例日志均有 `Content Mapping Algorithm: CM 2.9`、`Target: 1 (100-nit, BT.709, BT.1886, Full (HOME))`，无 `ERROR`/`FAIL`，`Wrote frame 0` 一次。

| case | XML 内容（target 1 相关） | 输出 | 与参考比较 | 日志算法 | 结论 | 标签 |
|---|---|---|---|---|---|---|
| `lima` | L2 **TID28** lift=0.4（无 TID1）+ L8 **TID1** lift=0.4 | `out/lima.tif` | =bravo, =foxtrot；≠alpha(47956) | CM 2.9 | 输出 lift=0.4。**该用例无法区分 L2/L8**：L2(TID28) 与 L8(TID1) 数值相同；由 `suppX`/`suppY` 区分。另证 TID28 的 L2 会作用于 target 1。 | [官方实测] |
| `mike` | 仅 L2 **TID28** lift=0.4 | `out/mike.tif` | =bravo；≠alpha(47956) | CM 2.9 | **无 TID1 时 target1 使用 TID28 的 L2**，非中性、不报错。 | [官方实测] |
| `november` | 无 L2 + 仅 L8 **TID28** lift=0.4 | `out/november.tif` | =bravo, =foxtrot；≠alpha(47956) | CM 2.9 | 无 L2 → L8 fallback 生效；**L8 TID28 也可作 target1 的 anchor**，非中性、不报错。 | [官方实测] |
| `oscar` | L2 TID1 0.4 + L2 TID28 0.4 + L8 TID1 **0.2** | `out/oscar.tif` | =bravo, =echo；≠alpha(47956) | CM 2.9 | L2 存在 → L8(0.2) 被忽略；target1 取 L2 TID1=0.4；TID28 不改变结果。 | [官方实测] |
| `papa` | 重复 L2 TID1：先 lift=0.4，后 neutral（仅 shot 级） | `out/papa.tif` | =alpha；≠bravo(47956) | CM 2.9 | 重复同 TID：**后者（neutral）生效**。 | [官方实测] |
| `quebec` | 重复 L2 TID1：先 neutral，后 lift=0.4（仅 shot 级） | `out/quebec.tif` | =bravo；≠alpha(47956) | CM 2.9 | 重复同 TID：**后者（lift=0.4）生效**。 | [官方实测] |
| `romeo` | v2.0.5，L2 TID1/28/49 全 neutral，无 L8 | `out/romeo.tif` | =alpha；≠bravo(47956) | CM 2.9 | v2.0.5 正常解析/渲染；无 L8 基线。 | [官方实测] |
| `sierra` | v2.0.5，L2 TID1 lift=0.4 + TID28/49 neutral | `out/sierra.tif` | =bravo；≠alpha(47956) | CM 2.9 | v2.0.5 正常；TID1 精确匹配优先于 TID28/49。 | [官方实测] |
| `tango` | v2.0.5 + `<DolbyEDR level="8">`（L8 TID1 lift=0.4） | **无输出** | — | — | **解析失败，rc=1**（详见 §6）。 | [官方实测] |

输出 sha256（完整值见 `results_boundary.json`）：`lima/mike/november/oscar/quebec/sierra` 均为 `23ddfecb…8125`；`papa/romeo` 为 `0aa7f6dd…e093`。

## 4. 多帧用例逐帧比较

| case | XML 逐帧内容 | 帧0 | 帧1 | 帧2 | 日志 | 结论 |
|---|---|---|---|---|---|---|
| `seqA` | f0 L2 TID1 0.4；f1 L8 TID1 0.4；f2 无 | =bravo | =bravo, =foxtrot；≠alpha(47956) | =alpha | 3 帧，CM 2.9 | **frame1 的 L8 在 frame0 有 L2 时仍然生效**（按帧判断，非全片）；f2 中性 |
| `seqB` | f0 L2 TID1 0.4；f1/f2 L8 TID1 0.4 | =bravo | =bravo | =bravo | 3 帧，CM 2.9 | f1/f2 的 L8 均生效 |
| `seqC` | f0 L2 TID1 0.4；f1/f2 无 | =bravo | =alpha | =alpha | 3 帧，CM 2.9 | 局部缺失 L2 → 中性，**不继承** frame0 的 L2 |
| `seqD` | 三帧均 L8 TID1 0.4 | =bravo | =bravo | =bravo | 3 帧，CM 2.9 | L8-only fallback 每帧生效 |
| `seqE` | f0 L2 **TID28** 0.4；f1 L8 TID1 0.4；f2 无 | =bravo | =bravo | =alpha | 3 帧，CM 2.9 | f0 的 TID28 L2 仍作用于 target1；f1 的 L8 仍生效（即使 f0 有 L2） |

补充交叉核对（`results_boundary.json` 的 `extra_cross_checks`）：
- `seqA_001 == seqD_001`、`seqB_001 == seqD_001`、`seqB_002 == seqD_002`、`seqE_001 == seqD_001`（均 bit-identical）：frame1/2 的 L8 结果与"全片仅 L8"完全相同。
- `seqA_001 ≠ seqC_001`、`seqB_001 ≠ seqC_001`、`seqE_001 ≠ seqC_001`（max 47956）：差异正来自该帧的 L8。
- `seqA_000 == seqC_000`、`seqB_000 == seqC_000`、`seqA_002 == seqC_002`、`seqE_002 == seqC_002`：有 L2 的帧与参考一致。
- `seqE_000 == mike`：f0 的 TID28 L2 与单帧 `mike` 行为一致。
- `lima == mike`、`november == suppT49`：同为"TID28/TID49 anchor"的 lift=0.4。

## 5. 补充判别用例（`supp*`，为本报告结论提供直接证据）

原 `lima`/`mike`/`november` 的预期（"TID28 不影响 target1 → 中性"）与实际不符，且 `lima` 的 L2/L8 数值相同无法区分。为此新增以下用例（仅写入工作目录；XML 与运行均在 `xml/`、`out/`、`logs/`）。全部 rc=0、日志 `CM 2.9`、无 ERROR/FAIL。

| case | XML 内容 | 输出 | 与参考比较 | 结论 | 标签 |
|---|---|---|---|---|---|
| `suppRef02` | L2 TID1 **lift=0.2**，无 L8 | `out/suppRef00.tif`（见 §7 命名） | ≠alpha(36195)，≠bravo(36759) | lift=0.2 参考基准 | [官方实测] |
| `suppX` | L2 TID28 **0.4** + L8 TID1 **0.2** | `out/suppX.tif` | =bravo；≠suppRef02(36759) | **L2（TID28）胜出，L8(TID1 0.2) 被忽略**；若按 per-target L8 fallback 应得 lift=0.2。 | [官方实测] |
| `suppY` | L2 TID28 **neutral** + L8 TID1 **0.4** | `out/suppY.tif` | =alpha | **即使 L2 是 neutral、且属于其他 TID，也禁用 L8**。 | [官方实测] |
| `suppZ` | L2 TID1 **neutral** + L8 TID28 **0.4** | `out/suppZ.tif` | =alpha | L2 存在（neutral）→ L8(TID28) 被忽略。 | [官方实测] |
| `suppT49` | 无 L2 + L8 **TID49** 0.4 | `out/suppT00.tif` | =bravo | 无 TID1/TID28 时，**L8 TID49 也作用于 target1**。 | [官方实测] |
| `suppL2T49` | 仅 L2 **TID49** 0.4 | `out/suppL2T00.tif` | =bravo | 无 TID1/TID28 时，**L2 TID49 也作用于 target1**。 | [官方实测] |
| `suppFone` | L2 TID49 neutral + L2 TID28 **0.4**（无 TID1） | `out/suppFone.tif` | =bravo | 无 TID1 时 **TID28 优先于 TID49**（与出现顺序无关）。 | [官方实测] |
| `suppFtwo` | L2 TID49 **0.4** + L2 TID28 neutral（无 TID1） | `out/suppFtwo.tif` | =alpha | 同上，TID28 的 neutral 胜出。 | [官方实测] |
| `suppG` | shot L2 TID1 neutral + frame L2 TID1 0.4 | `out/suppG.tif` | =bravo | **frame 级覆盖 shot 级**。 | [官方实测] |
| `suppH` | shot L2 TID1 0.4 + frame L2 TID1 neutral | `out/suppH.tif` | =alpha | frame 级覆盖 shot 级。 | [官方实测] |
| `suppI` | **shot L2** TID1 0.4 + **frame L8** TID1 0.2 | `out/suppI.tif` | =bravo；≠suppRef02(36759) | **shot 级 L2 计入该帧的"有 L2"**，frame 级 L8 被忽略。 | [官方实测] |
| `papa_noval` | `papa.xml`，flags 去掉 `--disable-validation` | `out/papa_noval.tif` | =papa(=alpha) | 开启 validation 后仅报 `level 9/11 is not supported`，**未报重复 L2**；输出不变。 | [官方实测]（validator 本身不认识 L9/L11，属附带证据） |

## 6. 关键结论

### 6.1 TID 选择与回退（本实验最重要的新发现，纠正了用例设计中的预期）

对 target 1（100-nit, TID1）渲染时，trim 按 **TID 优先级**选择，而不是"只认 TID1，其余忽略"。以下 1–4 在 **L2** 上直接实测（L8 的对应优先级见 6.3）：

1. **TID1 精确匹配优先**：`sierra`（TID1=0.4, TID28/49=neutral）→ lift；`oscar`（TID1=0.4, TID28=0.4）→ 0.4。**[官方实测]**
2. **无 TID1 时回退到 TID28**：`mike`（仅 L2 TID28 0.4）→ 0.4；`november`（仅 L8 TID28 0.4）→ 0.4；`suppFone`/`suppFtwo` 证明 TID28 优先于 TID49 且与出现顺序无关。**[官方实测]**
3. **无 TID1/TID28 时使用 TID49**：`suppL2T49`、`suppT49` → 0.4。**[官方实测]**
4. 同 TID 重复时取**最后一个**块（`papa`/`quebec`）。**[官方实测]**

即 target1 的 trim 来源优先级为 **TID1 > TID28 > TID49**（观测到的全部 TID）；一般化规则（是否等价于"最近可用 target display"、其他 TID 组合）**[尚未确认]**。

**影响**：`lima`/`mike`/`november` 的预期"应为中性"不成立；三者实际均为 lift=0.4（=bravo）。`lima` 因 L2(TID28)=0.4 与 L8(TID1)=0.4 数值相同，**本身不能区分 L2/L8**；`suppX`/`suppY` 才是决定性证据。

### 6.2 "任意 L2 全局禁用 L8"——作用域是"该帧生效元数据"，不是整部影片

- **同一帧内**：只要该帧生效的 trim 集合（shot 级 + 该帧 frame 级合并）中存在**任何 L2 块**（任何 TID、任何值、包括 neutral、包括非 target1 的 TID），target1 的 L8 fallback **完全不参与**。证据：`suppX`（L2 TID28 0.4 + L8 TID1 0.2 → 0.4，非 0.2）、`suppY`（L2 TID28 neutral + L8 TID1 0.4 → neutral）、`suppZ`（L2 TID1 neutral + L8 TID28 0.4 → neutral）、`suppI`（shot L2 + frame L8 → L2 胜出）、`oscar`（L2 TID1 0.4 + L8 TID1 0.2 → 0.4）、P0-1a 的 `delta`/`echo`。**[官方实测]**
- **跨帧**：不是整部影片级。`seqA`/`seqB`/`seqE` 中 frame0 有 L2，但 frame1/2 只有 L8 时 L8 **仍然生效**（=bravo，且 =seqD 对应帧，≠alpha；且 `seqA_001 ≠ seqC_001`）。**[官方实测]**
- **shot 级 L2 的作用域**：shot 级 L2 会进入该 shot 每一帧的生效集合（`suppG`/`suppH` 证明 frame 级按 TID 覆盖 shot 级；`suppI` 证明 shot 级 L2 会禁用 frame 级 L8）。因此若 L2 写在 shot 级，该 shot 的所有帧都不会使用 L8。本实验的 `seq*` 用例 L2/L8 均写在 frame 级（shot 级无 L2/L8）。**[官方实测]**
- **与既有逆向报告 B6 的关系**：B6 的"全局"是**目标维度**（该帧存在任何 L2 → 其他 target 也不用 L8），与本实验一致；本实验进一步表明该"全局"**不跨帧**。**[官方实测]**

### 6.3 per-target L8 fallback

- 仅当该帧生效元数据中**完全没有 L2** 时才进入 L8 fallback。
- L8 的 TID 回退：TID1（`foxtrot`）、TID28（`november`）、TID49（`suppT49`）**各自单独出现时都作用于 target1**。多个 TID 并存时的 L8 优先级（是否与 L2 同为 TID1 > TID28 > TID49）**未直接测**，**[尚未确认]**。**[官方实测]**（单 TID 部分）
- L8Trim[0:6] 等价于 L2 pos3–8、mid/clip/vectors 在 CM2.9 fallback 不参与输出（P0-1a，L8Trim=0 条件下）——本实验未重做；**L8Trim 非零时 mid/clip/vectors 是否仍忽略（原未确认项②）仍 [尚未确认]**。

### 6.4 "无 100-nit L2 / 无 L8 TID1"的官方行为

- **不报错，也不中性**：`mike`（仅 L2 TID28）→ 0.4；`suppL2T49`（仅 L2 TID49）→ 0.4；`november`（仅 L8 TID28）→ 0.4；`suppT49`（仅 L8 TID49）→ 0.4。官方按 TID 回退使用其他 target 的 trim 继续渲染 target1。**[官方实测]**
- 无 L2 且无 L8（`kilo`，P0-1a）→ 中性、不报错。**[官方实测]**
- 仅 `tango` 这类 schema 不支持的 L8 会硬失败（解析错误），其余缺失 L2/L8 的情况都不失败。**[官方实测]**

### 6.5 重复 L2

- 重复同一 TID（TID1）：**不报错，后出现者生效**。`papa`（0.4→neutral）=alpha；`quebec`（neutral→0.4）=bravo。**[官方实测]**
- 开启 validation（`papa_noval`）后仍只报 `level 9 is not supported` / `level 11 is not supported`，未报重复 L2；输出与 F1 运行 bit-identical。**[官方实测]**（注意：该 validator 不认识 L9/L11，对重复 L2 的静默只能算附带证据）
- 与 P0-1a 及既有逆向报告 D6 一致（"no validation error; last TID1 block wins"）。

### 6.6 仅 frame 级 vs shot+frame 两级

- **frame 级覆盖 shot 级**（同 TID）：`suppG`/`suppH`。**[官方实测]**
- **仅 frame 级**的 L2/L8（`seq*`）与"shot+frame 两级同值"的单帧用例输出一致：`seqC_000 == bravo`、`seqD_000 == bravo`、`seqA_001 == foxtrot`。未观察到"仅 frame 级"与"两级"的行为差异。**[官方实测]**（原未确认项③，就"是否有差异"而言已覆盖；若指"两级值不同时谁优先"，由 `suppG`/`suppH` 回答）

### 6.7 v2.0.5 与 L8

- `romeo`（v2.0.5，无 L8）→ 正常解析渲染，=alpha。`sierra`（v2.0.5，L2 TID1 0.4，无 L8）→ =bravo。v2.0.5 **可以承载 L2**（TID1/28/49），但 XML 中只有 shot 级、无 `<Frame>` 级条目；单帧仍正常。**[官方实测]**
- `tango`（v2.0.5 + `<DolbyEDR level="8">`）→ **解析失败，rc=1，未产生输出**。关键错误原文：
  ```
  FAIL metadata/xml: unknown level 8 in DolbyEDR at line 150
  FAIL xml/parser: unable to parse XML tag 'DolbyEDR' in 'PluginNode' at line 150
  ...
  cm_offline: aborted: unable to parse metadata file: work/v1_2/p0_1_l2l8/xml/v205_l8_ref.xml
  ```
  日志共 16 条 `FAIL`/`aborted` 行（`logs/tango.log`）。**[官方实测]**
- 含义：**v2.0.5 schema 不支持 L8**；L8 fallback 只能通过 v5.1.0（+ `<Level254>` `CMVersion 2 2`）承载。多帧 v2.0.5（无 Frame 级）未测，**[尚未确认]**。

### 6.8 日志

- 所有成功用例：`Content Mapping Algorithm: CM 2.9`、`Target: 1 (100-nit, BT.709, BT.1886, Full (HOME))`；`Metadata Validation has been disabled. Verify the output is correct.`；无 `ERROR`/`FAIL`；`Wrote frame` 次数 = 帧数（单帧 1 次，`seq*` 3 次）。日志另有 `DynamicDolbyVision: Apply Content Mapping 2.2`（与 CM 2.9 并存，P0-1a 已记录，非本实验新增问题）。

## 7. 与方案 A / DVTrim 1.1.0 规则的差异

方案 A（用户已确认）："有任何 L2（全局）则 L8 不参与；只有整部影片完全没有 L2 时才用 L8 fallback；无 L2 且无 L8 时报错。"

| # | 规则点 | 官方 cm_offline 实测 | 方案 A / 1.1.0 | 差异与影响 |
|---|---|---|---|---|
| D1 | L8 禁用范围 | **按帧生效元数据**（shot+frame 合并）判断；跨帧不全局 | 方案 A 写"整部影片完全没有 L2"（全片级） | **若按字面全片级实现**：对"部分帧有 L2、部分帧只有 L8"的混合元数据，官方在无 L2 的帧用 L8（`seqA` f1/f2、`seqB` f1/f2、`seqE` f1 均非中性），方案 A 会忽略这些 L8 → 输出中性，**与官方不一致**。若方案 A 的"全局"实指"该帧/该 shot 生效元数据"，则与官方一致。**需 lead 决策** |
| D2 | 无 100-nit L2 | 不报错；按 TID1>TID28>TID49 回退，用其他 target 的 trim 渲染（`mike`=bravo 等） | 方案 A："无 100-nit L2 → 报错" | 方案 A 更严格：会拒绝官方可正常渲染且输出**非中性**的元数据（`mike`/`november`/`suppT49`/`suppL2T49`） |
| D3 | 无 L8 TID1 | 不报错；TID28/TID49 的 L8 仍作用于 target1（`november`/`suppT49`=bravo） | 方案 A："无 L8 TID1 → 报错" | 同上，方案 A 更严格 |
| D4 | 无 L2 且无 L8 | 不报错，输出与 L2 neutral 相同（`kilo`=alpha） | 方案 A："报错" | 方案 A 更严格（P0-1a 已指出） |
| D5 | 重复 100-nit L2 | 不报错；**后者生效**（`papa`/`quebec`；`papa_noval` 亦无重复报错） | DVTrim 1.1.0：重复 100-nit L2 **报错** | **行为不一致**：官方静默取后者；1.1.0 会报错 |
| D6 | 其他 target 的 L2/L8 是否影响 target1 | **会**（TID28/TID49 可作 target1 的 anchor，`mike`/`november`/`suppT49`/`suppL2T49`） | 方案 A/常见假设：只认 100-nit（TID1） | 若 DVTrim 校验只检查 TID1 是否存在，会与官方渲染结果不一致（官方会应用 TID28/49 的 trim） |
| D7 | v2.0.5 + L8 | 解析失败（rc=1） | — | 若 1.2.0 计划在 v2.0.5 元数据中写 L8，官方 cm_offline 无法解析；L8 只能走 v5.1.0 路径 |

**给 lead 的建议性提示（非结论）**：D1–D3、D6 的根源是"target1 的 trim 选择按 TID 回退到 TID28/TID49"。如果产品规则要"无 100-nit L2/L8 就报错"，应明确这是**产品保守策略**（有意比官方严格），并在文档中说明官方实际会用 TID28/TID49 anchor；否则若目标是"与官方 cm_offline 渲染一致"，则不应报错，且 L8 的禁用范围需改为按帧生效元数据。

## 8. 未确认 / 异常项

1. **原未确认项②**：L8Trim 非零时 mid/clip/vectors 是否仍被忽略——本实验未做（P0-1a 仅在 L8Trim=0 下测）；**[尚未确认]**。
2. **TID 回退的一般化规则**：仅观测到 target1 下的 TID1 > TID28 > TID49；"最近可用 target"假设、其他 target（如 target 28/49 渲染）的回退行为、L8 的 TID28 vs TID49 直接排序（本实验只有各自单独出现的用例）**[尚未确认]**。target 28/49 的渲染未测。
3. **v2.0.5 多帧**（无 `<Frame>` 级条目、仅 shot 级）未测；v2.0.5 下 L2 是否也按 TID 回退、shot 级作用域是否相同 **[尚未确认]**。
4. **跨 shot 的 L8 禁用范围**：本实验只测单 shot 多帧；多 shot 且某 shot 有 L2、另一 shot 只有 L8 的组合未测（按"按帧生效元数据"推断应各自独立，但**[尚未确认]**）。
5. **输出路径数字替换异常**：cm_offline 会把输出路径中的数字串当作帧号模板替换——`out/suppRef02.tif` 实际写成 `out/suppRef00.tif`、`out/suppT49.tif` → `out/suppT00.tif`、`out/suppL2T49.tif` → `out/suppL2T00.tif`（日志里仍显示模板名）。这是**工具行为**，不是本实验错误；主用例（`lima`–`tango`、`seq*` 用 `###`）未受影响。已保留规范名副本（`suppRef02.tif` 等为实际文件的 byte copy）。**DVTrim 若用 cm_offline 且输出名含尾部数字，需注意此行为。**
6. **`lima` 原用例非判别性**：因 L2(TID28)=L8(TID1)=0.4，`lima` 单独无法区分"L8 被忽略"与"L8 fallback 生效"；结论依赖 `suppX`/`suppY`。任务描述中"lima vs alpha 验证 L8 被忽略"的预期不成立（实际 =bravo）。
7. **`mike`/`november` 预期偏差**：任务描述的预期（=alpha）不成立，实际 =bravo（TID28 anchor）；这不是"L8 fallback 是否 per-target"的证据，而是 TID 回退的证据。
8. **`papa_noval` 的 flags** 与 F1 不同（去掉 `--disable-validation`），已单独记录；其结果仅作 1.1.0 重复 L2 规则的附带对比。
9. **P0-1a 的参考 `foxtrot`/`echo` 与 `bravo` 同 sha**，符合预期（L8 fallback 等价于 L2）；本实验复用了这些参考，未重跑。

## 9. 可复现材料清单

脚本（均在工作目录）：
- `run_boundary.py`：运行 14 个主用例（`lima`–`tango`、`seqA`–`seqE`）→ `results_boundary_raw.json`。
- `run_supp.py`：运行 6 个判别用例 + `papa_noval` → `results_supp_raw.json`。
- `build_supp.py`、`build_supp2.py`：生成 `supp*` XML（从 `lima`/`bravo`/`foxtrot`/`oscar` 派生）。
- `run_supp2`/`run_supp3`/`run_supp4` 步骤（内联在会话中执行）：`suppFone`/`suppFtwo`、`suppG`/`suppH`、`suppI`；原始结果 `results_supp2_raw.json`、`results_supp3_raw.json`、`results_supp4_raw.json`。
- `compare_boundary.py`：主用例与 P0-1a 参考的逐样本比较（中间产物）。
- `consolidate_boundary.py`：合并全部运行与比较 → **`results_boundary.json`**（机器可读：每条命令、退出码、输出 sha256、帧比较、tango 错误原文）。
- `check_xml.py` → `xml_check.json`：XML 关键字段核对。
- `scripts/tiffio.py`：16-bit RGB TIFF 读取（复用 P0-1a）。

XML：
- 主用例：`xml/lima.xml`、`mike.xml`、`november.xml`、`oscar.xml`、`papa.xml`、`quebec.xml`、`romeo.xml`、`sierra.xml`、`v205_l8_ref.xml`（tango）、`seqA.xml`–`seqE.xml`。sha256 见 `results_boundary.json` 的 `runs[].xml_sha256` 与 `xml_check.json`。
- 补充：`xml/suppRef02.xml`、`suppX.xml`、`suppY.xml`、`suppZ.xml`、`suppT49.xml`、`suppL2T49.xml`、`suppFone.xml`、`suppFtwo.xml`、`suppG.xml`、`suppH.xml`、`suppI.xml`。

输入：
- `input/small.tif`、`input/seq/frame_000.tif`–`frame_002.tif`（sha256 `5d252c9c…8afd`，四者相同）。

输出：
- 单帧：`out/lima.tif`、`mike.tif`、`november.tif`、`oscar.tif`、`papa.tif`、`quebec.tif`、`romeo.tif`、`sierra.tif`；`tango` 无输出。
- 多帧：`out/seqA_000/001/002.tif`、`seqB_*`、`seqC_*`、`seqD_*`、`seqE_*`。
- 补充：`out/suppRef02.tif`、`suppX.tif`、`suppY.tif`、`suppZ.tif`、`suppT49.tif`、`suppL2T49.tif`、`suppFone.tif`、`suppFtwo.tif`、`suppG.tif`、`suppH.tif`、`suppI.tif`、`papa_noval.tif`；以及 cm_offline 实际写出的 `suppRef00.tif`、`suppT00.tif`、`suppL2T00.tif`。
- 参考：`out/alpha.tif`、`bravo.tif`、`foxtrot.tif`、`echo.tif`（P0-1a 遗留）。
- 全部 sha256 见 `results_boundary.json`。

日志：`logs/lima.log` … `logs/tango.log`、`logs/seqA.log` … `logs/seqE.log`、`logs/supp*.log`、`logs/papa_noval.log`（每个文件首行为完整命令）。

复现要点：
- 单帧 9 例 + `seqA`–`seqE`：`python3 run_boundary.py`（约 2 分钟，4 并发）。
- 补充用例：`python3 build_supp.py && python3 run_supp.py`；`suppFone`/`suppFtwo`/`suppG`/`suppH`/`suppI` 由本报告 §5 描述的方式生成（`build_supp2.py` 生成 F1/F2 后改名）。
- 合并结果：`python3 consolidate_boundary.py`。
- 注意：输出名避免尾部数字（或使用 `###`），否则会触发 §8.5 的帧号替换。
