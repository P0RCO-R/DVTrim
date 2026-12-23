> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_1b_review/REPORT_review.md`。独立复核用新 XML/新运行/新参考输出完成；脚本、XML、结果、日志已提交在 `experiments/v1_2/p0_1b_review/`；输入/输出 TIFF 留在工作目录（sha256 见 `results_review.json`）。
>
> 结论标签：`[官方实测]` = cm_offline 实际运行；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-1b 关键结论独立复核报告

- 日期：2026-12-23
- 复核者：独立复核子智能体 `p0-1b-review`（当前唯一运行的子智能体）
- 复核对象：P0-1b 报告 `/mnt/data/DV/work/v1_2/p0_1_l2l8/REPORT_boundary.md` 的 6 条关键结论
- 原则：**不复用 P0-1b 的 XML/输出作为结论依据**。本次全部 XML、运行、参考输出均为新建；P0-1b 的输出只在事后用作 sha256 交叉核对。
- 约束遵守：未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建文件；未 commit/push；未使用 DEE/dee_dv_renderer/dvcmrenderer；全部写入仅限 `/mnt/data/DV/work/v1_2/p0_1b_review/`。

## 0. 结论速览

| # | P0-1b 关键结论 | 本复核判定 | 说明 |
|---|---|---|---|
| 1 | target 1 的 trim 按 TID 优先级选择：TID1 > TID28 > TID49（L2） | **confirmed**（范围：L2 与单个 L8 块） | 8 个 L2 用例含正反顺序全部 bit-identical；L8 单块 TID1/28/49 均可用。**但 L8 多块并存时不按 TID 优先级**，见 §5.1；若把该规则外推到 L8 多块则被 refuted |
| 2 | “任意 L2 禁用 L8”的作用域是该帧生效元数据（shot+frame 合并），不是整部影片 | **confirmed** | 3 帧序列 frame0 有 L2、frame1/2 仅有 L8 时 L8 仍生效；shot 级 L2 对 shot 内每帧生效 |
| 3 | 无 100-nit L2 / 无 L8 TID1 不报错，按 TID 回退；无 L2 且无 L8 时中性不报错 | **confirmed** | 4 个“缺失 TID1”用例均 rc=0 且非中性/按 TID 渲染；无 L2 无 L8 输出 = 中性 |
| 4 | 重复 L2 TID1 不报错，后出现者生效 | **confirmed** | 新增 frame 级重复用例，同样后者生效 |
| 5 | v2.0.5 XML 带 `<DolbyEDR level="8">` 解析失败（rc=1） | **confirmed** | rc=1、无输出、`unknown level 8 in DolbyEDR`；v2.0.5 无 L8 对照正常渲染 |
| 6 | 同一帧内任何 L2（即使 neutral、即使属于其他 TID）都禁用该帧 L8 fallback | **confirmed** | L2 的 TID 为 1/28/49、值为 0 或 0.4、shot 或 frame 级均禁用该帧 L8 |

**无 refuted 的已声明结论。** 新增/修正性发现集中在 P0-1b 原本标为“尚未确认”的两项：L8 多块选择规则（§5.1）与 L8Trim 非零时 mid/clip/vectors 行为（§5.2）。两者都不与 P0-1b 已声明结论冲突，但会限制规则外推。

## 1. 环境、命令、flags、输入

- 工具：`/mnt/data/DV/extracted/cm_offline`，版本
  `cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da) built Dec 11 2026 06:22:09`（官方 Dolby 工具）。
- 工作目录：`/mnt/data/DV/work/v1_2/p0_1b_review`（命令中路径相对此目录）。
- flags（F1）：`--targ 1 --disable-gpu --disable-validation`
- 源/输出格式：
  `--source-format "rgb bt2020 pq u16 full 64x64 24fps"`
  `--output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps"`
- 单帧命令模板：
  ```
  cm_offline -m xml/<case>.xml input/small.tif out/<case>.tif \
    --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
    --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
    --targ 1 --disable-gpu --disable-validation
  ```
- 多帧命令模板：输入 `input/seq/frame_###.tif`，输出 `out/<case>_###.tif`（`###` 帧号模板，实际生成 `_000/_001/_002`）。
- 输入（复制到本复核目录；sha256 四者相同）：
  - `input/small.tif`、`input/seq/frame_000.tif`、`frame_001.tif`、`frame_002.tif`
  - sha256 = `5d252c9cd3894d937941626bca95db0c81a1267c53fb457d138991ef69ab8afd`
  - 来源：`/mnt/data/DV/work/reverse_meta/meta/assets/{small.tif,seq/frame_00{0,1,2}.tif}`。
- XML 核对（`xml_manifest.json`，由脚本自动断言）：
  - 49 个 XML；其中 47 个为 v5.1.0：`<Version>5.1.0</Version>`、`<Level254>` 内 `<CMVersion>2 2</CMVersion>`、命名空间 `.../5_1_0`；
  - 2 个为 v2.0.5（`legacyControl`、`legacyLEight`）：根元素 `version="2.0.5"`、`<AlgorithmVersions>2,2</AlgorithmVersions>`、无 `<Frame>` 级条目、无 `<Version>`/`<CMVersion>`；
  - 帧数、L2/L8 块数、TID、Trim、L8Trim 均与用例定义逐一断言一致；**无 XML 字段异常**。
  - 单帧用例按 P0-1b 的结构把同一组 L2/L8 同时写在 shot 与 frame 级；`shot*` 用例按需只写单级；3 帧序列的 L2/L8 只写在 frame 级。

## 2. 本次新生成的参考输出

| 参考 | XML 内容 | sha256 |
|---|---|---|
| `refNeutral` | L2 TID1 neutral，无 L8 | `0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093` |
| `refLiftFour` | L2 TID1 lift=0.4，无 L8 | `23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125` |
| `refLiftTwo` | L2 TID1 lift=0.2，无 L8 | `b89b5b45fdd63531c891d6669455d4e91f1791e7a2e3ec4763572bc950e7d91a` |

参考可区分性（逐样本 uint16，64×64×3=12288 样本）：

| 对比 | max abs diff | 差异样本数 |
|---|---|---|
| `refNeutral` vs `refLiftFour` | 47956 | 8896 / 12288 |
| `refNeutral` vs `refLiftTwo` | 36195 | 8608 / 12288 |
| `refLiftFour` vs `refLiftTwo` | 36759 | 7088 / 12288 |

**事后交叉核对**：以上三个 sha256 分别与 P0-1b 的 `alpha.tif`、`bravo.tif`、`suppRef02.tif` 完全一致，说明本次新参考与 P0-1b 的参考可复现；本报告所有判定均以**本次新参考**为准。

## 3. 复核矩阵

说明：`PASS` = 与预期参考 **bit-identical**（sha256 相同、max abs diff = 0）；`OBSERVED` = 探索性用例（L8 多块选择，记录实际命中的参考）；`T1/T28/T49` 为 TID，数值为 lift；`T1=0` 即 neutral。所有用例的逐帧 sha256、max diff、日志关键行见 `results_review.json`。

| case | claim | XML (target 1 相关) | 输出 | 与自己的参考比较 | 判定 | 标签 |
|---|---|---|---|---|---|---|
| `refNeutral` | reference | shot L2: T1=0; frame L2: T1=0 | `out/refNeutral.tif` | f0: refNeutral | PASS | [官方实测] |
| `refLiftFour` | reference | shot L2: T1=0.4; frame L2: T1=0.4 | `out/refLiftFour.tif` | f0: refLiftFour | PASS | [官方实测] |
| `refLiftTwo` | reference | shot L2: T1=0.2; frame L2: T1=0.2 | `out/refLiftTwo.tif` | f0: refLiftTwo | PASS | [官方实测] |
| `tidTwentyEightLift` | claim1 | shot L2: T28=0.4; frame L2: T28=0.4 | `out/tidTwentyEightLift.tif` | f0: refLiftFour | PASS | [官方实测] |
| `tidFortyNineLift` | claim1 | shot L2: T49=0.4; frame L2: T49=0.4 | `out/tidFortyNineLift.tif` | f0: refLiftFour | PASS | [官方实测] |
| `twentyEightNeutralFortyNineLift` | claim1 | shot L2: T28=0, T49=0.4; frame L2: T28=0, T49=0.4 | `out/twentyEightNeutralFortyNineLift.tif` | f0: refNeutral | PASS | [官方实测] |
| `twentyEightLiftFortyNineNeutral` | claim1 | shot L2: T28=0.4, T49=0; frame L2: T28=0.4, T49=0 | `out/twentyEightLiftFortyNineNeutral.tif` | f0: refLiftFour | PASS | [官方实测] |
| `tidOneLiftTwentyEightNeutral` | claim1 | shot L2: T1=0.4, T28=0; frame L2: T1=0.4, T28=0 | `out/tidOneLiftTwentyEightNeutral.tif` | f0: refLiftFour | PASS | [官方实测] |
| `tidOneNeutralTwentyEightLift` | claim1 | shot L2: T1=0, T28=0.4; frame L2: T1=0, T28=0.4 | `out/tidOneNeutralTwentyEightLift.tif` | f0: refNeutral | PASS | [官方实测] |
| `fortyNineNeutralTwentyEightLift` | claim1 | shot L2: T49=0, T28=0.4; frame L2: T49=0, T28=0.4 | `out/fortyNineNeutralTwentyEightLift.tif` | f0: refLiftFour | PASS | [官方实测] |
| `fortyNineLiftTwentyEightNeutral` | claim1 | shot L2: T49=0.4, T28=0; frame L2: T49=0.4, T28=0 | `out/fortyNineLiftTwentyEightNeutral.tif` | f0: refNeutral | PASS | [官方实测] |
| `lEightTidOne` | claim1 | shot L8: T1=0.4; frame L8: T1=0.4 | `out/lEightTidOne.tif` | f0: refLiftFour | PASS | [官方实测] |
| `lEightTidTwentyEight` | claim1 | shot L8: T28=0.4; frame L8: T28=0.4 | `out/lEightTidTwentyEight.tif` | f0: refLiftFour | PASS | [官方实测] |
| `lEightTidFortyNine` | claim1 | shot L8: T49=0.4; frame L8: T49=0.4 | `out/lEightTidFortyNine.tif` | f0: refLiftFour | PASS | [官方实测] |
| `twentyEightLiftLEightOneTwo` | claim6 | shot L2: T28=0.4; shot L8: T1=0.2; frame L2: T28=0.4; frame L8: T1=0.2 | `out/twentyEightLiftLEightOneTwo.tif` | f0: refLiftFour | PASS | [官方实测] |
| `twentyEightNeutralLEightOneFour` | claim6 | shot L2: T28=0; shot L8: T1=0.4; frame L2: T28=0; frame L8: T1=0.4 | `out/twentyEightNeutralLEightOneFour.tif` | f0: refNeutral | PASS | [官方实测] |
| `tidOneNeutralLEightTwentyEight` | claim6 | shot L2: T1=0; shot L8: T28=0.4; frame L2: T1=0; frame L8: T28=0.4 | `out/tidOneNeutralLEightTwentyEight.tif` | f0: refNeutral | PASS | [官方实测] |
| `fortyNineNeutralLEightOneFour` | claim6 | shot L2: T49=0; shot L8: T1=0.4; frame L2: T49=0; frame L8: T1=0.4 | `out/fortyNineNeutralLEightOneFour.tif` | f0: refNeutral | PASS | [官方实测] |
| `fortyNineLiftLEightOneTwo` | claim6 | shot L2: T49=0.4; shot L8: T1=0.2; frame L2: T49=0.4; frame L8: T1=0.2 | `out/fortyNineLiftLEightOneTwo.tif` | f0: refLiftFour | PASS | [官方实测] |
| `shotLTwoFrameLEight` | claim2 | shot L2: T1=0.4; frame L8: T1=0.2 | `out/shotLTwoFrameLEight.tif` | f0: refLiftFour | PASS | [官方实测] |
| `shotNeutralFrameLift` | claim2 | shot L2: T1=0; frame L2: T1=0.4 | `out/shotNeutralFrameLift.tif` | f0: refLiftFour | PASS | [官方实测] |
| `shotLiftFrameNeutral` | claim2 | shot L2: T1=0.4; frame L2: T1=0 | `out/shotLiftFrameNeutral.tif` | f0: refNeutral | PASS | [官方实测] |
| `seqMixOne` | claim2 | f0: L2 T1=0.4<br>f1: L8 T1=0.4<br>f2: none | `out/seqMixOne_000.tif`, `out/seqMixOne_001.tif`, `out/seqMixOne_002.tif` | f0: refLiftFour<br>f1: refLiftFour<br>f2: refNeutral | PASS | [官方实测] |
| `seqMixTwo` | claim2 | f0: L2 T28=0.4<br>f1: L8 T1=0.4<br>f2: none | `out/seqMixTwo_000.tif`, `out/seqMixTwo_001.tif`, `out/seqMixTwo_002.tif` | f0: refLiftFour<br>f1: refLiftFour<br>f2: refNeutral | PASS | [官方实测] |
| `seqMixThree` | claim2 | f0: L2 T1=0.4<br>f1: L8 T1=0.4<br>f2: L8 T1=0.4 | `out/seqMixThree_000.tif`, `out/seqMixThree_001.tif`, `out/seqMixThree_002.tif` | f0: refLiftFour<br>f1: refLiftFour<br>f2: refLiftFour | PASS | [官方实测] |
| `seqShotLTwo` | claim2 | shot L2: T1=0.4; f0: none<br>f1: L8 T1=0.2<br>f2: none | `out/seqShotLTwo_000.tif`, `out/seqShotLTwo_001.tif`, `out/seqShotLTwo_002.tif` | f0: refLiftFour<br>f1: refLiftFour<br>f2: refLiftFour | PASS | [官方实测] |
| `dupLiftNeutralShot` | claim4 | shot L2: T1=0.4, T1=0 | `out/dupLiftNeutralShot.tif` | f0: refNeutral | PASS | [官方实测] |
| `dupNeutralLiftShot` | claim4 | shot L2: T1=0, T1=0.4 | `out/dupNeutralLiftShot.tif` | f0: refLiftFour | PASS | [官方实测] |
| `dupLiftNeutralFrame` | claim4 | frame L2: T1=0.4, T1=0 | `out/dupLiftNeutralFrame.tif` | f0: refNeutral | PASS | [官方实测] |
| `dupNeutralLiftFrame` | claim4 | frame L2: T1=0, T1=0.4 | `out/dupNeutralLiftFrame.tif` | f0: refLiftFour | PASS | [官方实测] |
| `noLTwoNoLEight` | claim3 | no L2/L8 | `out/noLTwoNoLEight.tif` | f0: refNeutral | PASS | [官方实测] |
| `legacyControl` | claim5 | v2.0.5; shot L2: T1=0 | `out/legacyControl.tif` | f0: refNeutral | PASS | [官方实测] |
| `legacyLEight` | claim5 | v2.0.5; shot L8: T1=0.4 | — | rc=1, 无输出; `unknown level 8 in DolbyEDR` | PASS | [官方实测] |
| `lEightExtras` | extra-l8extras | shot L8: T1=0.4[mid=0.07,clip=0.08,sat=0.5,hue=0.5]; frame L8: T1=0.4[mid=0.07,clip=0.08,sat=0.5,hue=0.5] | `out/lEightExtras.tif` | f0: refLiftFour | PASS | [官方实测] |
| `lEightExtrasZero` | extra-l8extras | shot L8: T1=0[mid=0.07,clip=0.08,sat=0.5,hue=0.5]; frame L8: T1=0[mid=0.07,clip=0.08,sat=0.5,hue=0.5] | `out/lEightExtrasZero.tif` | f0: refNeutral | PASS | [官方实测] |
| `lEightOneTwoTwentyEightFour` | extra-l8prio | shot L8: T1=0.2, T28=0.4; frame L8: T1=0.2, T28=0.4 | `out/lEightOneTwoTwentyEightFour.tif` | f0: refLiftTwo | OBSERVED | [官方实测] |
| `lEightTwentyEightTwoFortyNineFour` | extra-l8prio | shot L8: T28=0.2, T49=0.4; frame L8: T28=0.2, T49=0.4 | `out/lEightTwentyEightTwoFortyNineFour.tif` | f0: refLiftTwo | OBSERVED | [官方实测] |
| `lEightTwentyEightFourOneTwo` | extra-l8prio | shot L8: T28=0.4, T1=0.2; frame L8: T28=0.4, T1=0.2 | `out/lEightTwentyEightFourOneTwo.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightFortyNineFourTwentyEightTwo` | extra-l8prio | shot L8: T49=0.4, T28=0.2; frame L8: T49=0.4, T28=0.2 | `out/lEightFortyNineFourTwentyEightTwo.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightFrameOrderA` | extra-l8prio | frame L8: T1=0.2, T28=0.4 | `out/lEightFrameOrderA.tif` | f0: refLiftTwo | OBSERVED | [官方实测] |
| `lEightFrameOrderB` | extra-l8prio | frame L8: T28=0.4, T1=0.2 | `out/lEightFrameOrderB.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightShotOrderA` | extra-l8prio | shot L8: T1=0.2, T28=0.4 | `out/lEightShotOrderA.tif` | f0: refLiftTwo | OBSERVED | [官方实测] |
| `lEightShotOrderB` | extra-l8prio | shot L8: T28=0.4, T1=0.2 | `out/lEightShotOrderB.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightShotOneFrameTwentyEight` | extra-l8prio | shot L8: T1=0.2; frame L8: T28=0.4 | `out/lEightShotOneFrameTwentyEight.tif` | f0: refLiftTwo | OBSERVED | [官方实测] |
| `lEightShotTwentyEightFrameOne` | extra-l8prio | shot L8: T28=0.4; frame L8: T1=0.2 | `out/lEightShotTwentyEightFrameOne.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightDupFrame` | extra-l8prio | frame L8: T1=0.2, T1=0.4 | `out/lEightDupFrame.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightDupShot` | extra-l8prio | shot L8: T1=0.2, T1=0.4 | `out/lEightDupShot.tif` | f0: refLiftFour | OBSERVED | [官方实测] |
| `lEightShotFrameSameHigh` | extra-l8prio | shot L8: T28=0.4; frame L8: T28=0.2 | `out/lEightShotFrameSameHigh.tif` | f0: refLiftTwo | OBSERVED | [官方实测] |
| `lEightShotFrameSameLow` | extra-l8prio | shot L8: T1=0.2; frame L8: T1=0.4 | `out/lEightShotFrameSameLow.tif` | f0: refLiftFour | OBSERVED | [官方实测] |

日志核对结果：48 个非 `legacyLEight` 用例全部 `rc=0`，日志均含 `Content Mapping Algorithm: CM 2.9` 与 `Target: 1 (100-nit, BT.709, BT.1886, Full (HOME))`，无 `ERROR`/`FAIL`，`Wrote frame` 次数 = 帧数，无异常输出文件；`legacyLEight` 为预期解析失败（rc=1，无输出）。所有日志另有一条与输入 TIFF 相关的无害告警 `TIFFFetchNormalTag: Warning, ASCII value for tag "Software" does not end in null byte.`。

## 4. 逐条判定与证据

### 4.1 Claim 1（L2 TID 回退 TID1 > TID28 > TID49）— **confirmed**（范围：L2）

均为本次新 XML、新运行、与本次参考逐样本比较：

- 仅 L2 TID28 0.4：`tidTwentyEightLift` → `refLiftFour`（max diff 0）。
- 仅 L2 TID49 0.4：`tidFortyNineLift` → `refLiftFour`。
- TID1 精确匹配优先，且**与出现顺序无关**：
  - `tidOneLiftTwentyEightNeutral`（T1=0.4 先、T28=0 后）→ `refLiftFour`；
  - `tidOneNeutralTwentyEightLift`（T1=0 先、T28=0.4 后）→ `refNeutral`（若“后者生效”会得 0.4，故排除 last-wins）；
  - `twentyEightNeutralFortyNineLift`（T28=0 先、T49=0.4 后）→ `refNeutral`；
  - `twentyEightLiftFortyNineNeutral`（T28=0.4 先、T49=0 后）→ `refLiftFour`；
  - `fortyNineNeutralTwentyEightLift`（T49=0 先、T28=0.4 后）→ `refLiftFour`；
  - `fortyNineLiftTwentyEightNeutral`（T49=0.4 先、T28=0 后）→ `refNeutral`。
  - 结论：TID 优先级独立于块顺序，**不是**先出现/后出现规则。
- L8 单块回退：`lEightTidOne`、`lEightTidTwentyEight`、`lEightTidFortyNine` 均 → `refLiftFour`；L8 单块时 TID1/28/49 都可作为 target 1 的 anchor。
- **边界**：多个 L8 块并存时**不适用** TID 优先级，见 §5.1。若 1.2.0 规则把“TID1 > TID28 > TID49”写成对 L8 也成立，则被官方实测反驳。

### 4.2 Claim 2（作用域 = 该帧生效元数据，不是整部影片）— **confirmed**

- shot L2 TID1 0.4 + frame L8 TID1 0.2：`shotLTwoFrameLEight` → `refLiftFour`（shot 级 L2 进入该帧生效集合并禁用 frame 级 L8；若 L8 生效会得 0.2）。
- frame 覆盖 shot（同 TID）：`shotNeutralFrameLift`（shot 0 / frame 0.4）→ `refLiftFour`；`shotLiftFrameNeutral`（shot 0.4 / frame 0）→ `refNeutral`。
- 3 帧序列（shot 级无 L2/L8，仅 frame 级）：
  - `seqMixOne`（f0 L2 T1=0.4；f1 L8 T1=0.4；f2 无）→ f0 `refLiftFour`、f1 `refLiftFour`、f2 `refNeutral`。frame0 有 L2 不影响 frame1 的 L8。
  - `seqMixTwo`（f0 L2 T28=0.4；f1 L8 T1=0.4；f2 无）→ 同样 f0/f1 `refLiftFour`、f2 `refNeutral`。
  - `seqMixThree`（f0 L2 T1=0.4；f1/f2 均 L8 T1=0.4）→ **f1、f2 都 `refLiftFour`**，直接验证“frame1/2 只有 L8 时 L8 仍生效”。
  - `seqShotLTwo`（shot L2 T1=0.4；f1 L8 T1=0.2；其余帧无）→ **三帧全部 `refLiftFour`**：shot 级 L2 对 shot 内每一帧生效，并禁用 f1 的 L8（否则 f1 应为 `refLiftTwo`）。
- 结论：禁用 L8 的“任意 L2”按**该帧生效元数据（shot + frame 合并）**判断，跨帧不全局；若 L2 写在 shot 级，则该 shot 内所有帧都不用 L8。

### 4.3 Claim 3（缺失 TID1 不报错、按 TID 回退；无 L2 且无 L8 时中性）— **confirmed**

- `tidTwentyEightLift`、`tidFortyNineLift`（无 TID1 L2）→ `refLiftFour`，rc=0，无 ERROR/FAIL。
- `lEightTidTwentyEight`、`lEightTidFortyNine`（无 TID1 L8）→ `refLiftFour`，rc=0，无 ERROR/FAIL。
- `noLTwoNoLEight`（无 L2 且无 L8）→ `refNeutral`，rc=0，无 ERROR/FAIL。
- 补充：`legacyLEight` 是唯一 rc≠0 的用例，原因仅 v2.0.5 不支持 L8（Claim 5），与“缺失 TID1”无关。

### 4.4 Claim 4（重复 L2 TID1：不报错、后者生效）— **confirmed**

- shot 级重复：`dupLiftNeutralShot`（0.4→0）→ `refNeutral`；`dupNeutralLiftShot`（0→0.4）→ `refLiftFour`。
- **新增 frame 级重复**（shot 级无 L2）：`dupLiftNeutralFrame`（0.4→0）→ `refNeutral`；`dupNeutralLiftFrame`（0→0.4）→ `refLiftFour`。
- 两种层级均 rc=0、无 ERROR/FAIL。注：本次未重跑“开启 validation”的变体（P0-1b 已做）；“不报错”指 F1 flags 下 rc=0 且日志无 ERROR/FAIL。

### 4.5 Claim 5（v2.0.5 + `<DolbyEDR level="8">` 解析失败）— **confirmed**

- `legacyLEight`：v2.0.5 XML，shot 级 `<DolbyEDR level="8">`（L8 TID1 0.4，无 L2）→ **rc=1，无输出文件**。关键错误：
  - `FAIL metadata/xml: unknown level 8 in DolbyEDR at line 138`
  - `FAIL xml/parser: unable to parse XML tag 'DolbyEDR' in 'PluginNode' at line 138`
  - `cm_offline: aborted: unable to parse metadata file: xml/legacyLEight.xml`
- 对照 `legacyControl`（v2.0.5，L2 TID1 neutral，无 L8）→ rc=0、输出 == `refNeutral`。因此失败由 L8 引起，不是 v2.0.5 本身不可解析。
- 结论：v2.0.5 schema 不支持 L8；L8 fallback 只能走 v5.1.0（+ `<Level254>` `CMVersion 2 2`）路径。

### 4.6 Claim 6（同帧任意 L2 禁用 L8）— **confirmed**

- L2 TID28 0.4 + L8 TID1 0.2：`twentyEightLiftLEightOneTwo` → `refLiftFour`（不是 0.2）。
- L2 TID28 neutral + L8 TID1 0.4：`twentyEightNeutralLEightOneFour` → `refNeutral`。
- L2 TID1 neutral + L8 TID28 0.4：`tidOneNeutralLEightTwentyEight` → `refNeutral`。
- L2 TID49 neutral + L8 TID1 0.4：`fortyNineNeutralLEightOneFour` → `refNeutral`。
- L2 TID49 0.4 + L8 TID1 0.2：`fortyNineLiftLEightOneTwo` → `refLiftFour`。
- shot L2 TID1 0.4 + frame L8 TID1 0.2：`shotLTwoFrameLEight` → `refLiftFour`。
- 结论：只要该帧生效元数据中存在**任何** L2 块（任何 TID、neutral 或非 neutral、shot 或 frame 级），该帧 L8 fallback 完全不参与。

## 5. 额外发现（超出 6 条声明，供 1.2.0 规则参考）

### 5.1 L8 多块选择：不是 TID 优先级，而是“第一个 L8 块的 TID 锁定 + 同 TID 后者生效”（[官方实测] + [实验假设]）

这是 P0-1b 明确标为“尚未确认”的项（6.3）。本次 14 个探索用例（`extra-l8prio`）结果如下，全部与本次参考 bit-identical：

| 用例 | L8 块（文档顺序：shot → frame） | 输出 |
|---|---|---|
| `lEightFrameOrderA` | frame: T1=0.2, T28=0.4 | `refLiftTwo` |
| `lEightFrameOrderB` | frame: T28=0.4, T1=0.2 | `refLiftFour` |
| `lEightShotOrderA` | shot: T1=0.2, T28=0.4 | `refLiftTwo` |
| `lEightShotOrderB` | shot: T28=0.4, T1=0.2 | `refLiftFour` |
| `lEightShotOneFrameTwentyEight` | shot T1=0.2；frame T28=0.4 | `refLiftTwo` |
| `lEightShotTwentyEightFrameOne` | shot T28=0.4；frame T1=0.2 | `refLiftFour` |
| `lEightOneTwoTwentyEightFour` | shot+frame 均 [T1=0.2, T28=0.4] | `refLiftTwo` |
| `lEightTwentyEightTwoFortyNineFour` | shot+frame 均 [T28=0.2, T49=0.4] | `refLiftTwo` |
| `lEightTwentyEightFourOneTwo` | shot+frame 均 [T28=0.4, T1=0.2] | `refLiftFour` |
| `lEightFortyNineFourTwentyEightTwo` | shot+frame 均 [T49=0.4, T28=0.2] | `refLiftFour` |
| `lEightDupFrame` | frame: T1=0.2, T1=0.4 | `refLiftFour` |
| `lEightDupShot` | shot: T1=0.2, T1=0.4 | `refLiftFour` |
| `lEightShotFrameSameHigh` | shot T28=0.4；frame T28=0.2 | `refLiftTwo` |
| `lEightShotFrameSameLow` | shot T1=0.2；frame T1=0.4 | `refLiftFour` |

可稳定复现的观察：

1. **不同 TID 并存**：结果由文档顺序中**第一个 L8 块的 TID** 决定，后续其他 TID 的块被忽略；与 TID 数值优先级无关，也不是“后出现者生效”。例：`lEightFrameOrderB`（T28=0.4 先、T1=0.2 后）输出 0.4，说明 TID1 并不优先。
2. **同一 TID 重复**：后者生效；shot+frame 合并后 frame 覆盖 shot（`lEightDupFrame`、`lEightDupShot`、`lEightShotFrameSameHigh/Low`）。
3. 因此可操作描述为：**L8 fallback 取“第一个 L8 块的 TID”，再取该 TID 下最后一个块的值**（shot 先于 frame 扫描）。该机制描述为 **[实验假设]**（未反编译二进制，仅由 14 个观测归纳；存在等价表述），观测本身为 **[官方实测]**。

影响与建议：

- 不要把 L2 的 TID 优先级外推到 L8。若 1.2.0 规则写“L8 也按 TID1 > TID28 > TID49 回退”，与官方不符。
- 若 DVTrim 会生成多个 L8 块，块的顺序会影响官方渲染结果；建议每个目标只写一个 L8 块，或至少保证文档顺序与预期 anchor 一致。
- 单 L8 块的 TID1/28/49 都作用于 target 1（Claim 1/3 已确认），因此“L8 TID 回退”在单块情形下成立；问题只在多块并存。

### 5.2 L8Trim 非零时 mid/clip/vectors 仍被忽略（原 P0-1a 未确认项②）— [官方实测]（限定测试值）

- `lEightExtras`：无 L2；L8 TID1，`L8Trim=0.4`，`MidContrastBias=0.07`、`HighlightClipping=0.08`、`SaturationVectorField=0.5×6`、`HueVectorField=0.5×6` → 输出与 `refLiftFour` **bit-identical（max diff 0）**。
- 对照 `lEightExtrasZero`：无 L2；L8 TID1，`L8Trim=0`，同样 mid/clip/vectors 非零 → 输出 == `refNeutral`（bit-identical）。
- 结论：在 CM 2.9 的 L8 fallback 路径中，**这些 mid/clip/vectors 取值对输出没有影响**，无论 `L8Trim` 是否为 0。即原未确认项②在“这些非零取值”下得到回答：仍被忽略。
- 限定：只测了上述取值（官方接受，rc=0），未穷举合法范围/极端值；也未测这些字段在 L2 存在或 v2.0.5 路径下的行为。

### 5.3 输出路径数字替换规则（工具行为，DVTrim 需注意）

`probe_digit.json` 的直接证据：

| 请求的输出路径 | 实际生成 | 说明 |
|---|---|---|
| `out/probeAlpha.tif` | `out/probeAlpha.tif` | 纯字母，不变 |
| `out/probe08.tif` | `out/probe00.tif` | 数字串被替换为帧号 |
| `out/probe08tail.tif` | `out/probe00tail.tif` | **非尾部**数字串也被替换 |

结合首次运行（输出名含数字）观察：`l8TidTwentyEight`→`l0TidTwentyEight`、`noL2NoL8`→`noL2NoL0`、`shotL2FrameL8`→`shotL2FrameL0`、`twentyEightLiftL8OneTwo`→`twentyEightLiftL0OneTwo`。规则为：**输出路径中最后一个连续数字串被当作帧号占位符替换**（单帧替换为等宽的 0；多帧为帧号）。因此不仅“尾部多位数”危险，**任何数字串**（只要是最后一个）都会触发；纯字母名或 `###` 模板才安全。本复核所有正式用例均使用纯字母输出名，未受该行为影响。

### 5.4 其他附带确认

- v2.0.5 无 L8 对照（`legacyControl`）正常渲染且等于中性参考。
- 本复核的 L2 优先级在正反两种块顺序下都成立（§4.1），比 P0-1b 的用例覆盖更完整。

## 6. 未确认 / 异常项

未发现异常或与 P0-1b 冲突的结果。以下仍为 **[尚未确认]**（本次未测，或只测了有限取值）：

1. `--targ 28` / `--targ 49` 等其他 target 的渲染与 TID 回退规则（本复核只测 `--targ 1`）。
2. TID 回退的一般化：只观测了 TID {1, 28, 49}；“最近可用 target display”假设、其他 TID 组合未测。
3. L8 块 TID 不属于 {1,28,49} 时的行为（未知 TID）未测。
4. L8 多块“第一个 TID 锁定”机制是归纳推断；3 个以上 TID、混合层级更复杂组合未穷举，仍属 [实验假设]。
5. 多 shot 场景（某 shot 有 L2、另一 shot 只有 L8）未测；本次均为单 shot。
6. v2.0.5 多帧（无 `<Frame>` 级）未测。
7. 重复 L2 在**开启 validation** 下的报错行为未重跑（P0-1b 已做；本次只确认 F1 下静默）。
8. mid/clip/vectors 的合法范围与极端取值未穷举（§5.2 只覆盖所测非零值）。

## 7. 可复现材料清单（均在 `/mnt/data/DV/work/v1_2/p0_1b_review/`）

- 脚本：
  - `scripts/cases_review.py`：49 个用例定义（TID/Trim/L8Trim/帧结构/预期）。
  - `scripts/build_xml.py`：生成全部 XML 并断言关键字段 → `xml_manifest.json`。
  - `scripts/run_review.py`：调用 cm_offline 运行全部用例（支持按用例名筛选、合并结果）→ `results_run_raw.json`。
  - `scripts/compare_review.py`：用本次新参考逐帧比较并生成判定 → `results_review.json`。
  - `scripts/tiffread_review.py`：本复核自写的 16-bit RGB TIFF 读取器（未复用 P0-1a/P0-1b 的 TIFF 工具）。
  - `scripts/make_tables.py`：从结果生成矩阵表。
- XML：`xml/*.xml`（49 个），核对结果 `xml_manifest.json`。
- 输入：`input/small.tif`、`input/seq/frame_000..002.tif`。
- 输出：`out/*.tif`（含 3 个参考、各用例输出、3 个数字替换探针输出）。
- 日志：`logs/*.log`（每个用例/探针一份，首行为完整命令）。
- 机器可读结果：
  - `results_run_raw.json`（命令、cwd、rc、耗时、输出 sha256、日志关键行）；
  - `results_review.json`（工具版本、flags、输入/参考 sha256、逐帧比较、逐用例判定、逐 claim 判定与证据）；
  - `probe_digit.json`（数字替换探针）。
- 复现命令（约 3–4 分钟，4 并发）：
  ```
  cd /mnt/data/DV/work/v1_2/p0_1b_review
  python3 scripts/build_xml.py
  python3 scripts/run_review.py
  python3 scripts/compare_review.py
  ```
- 备注：`run_review.py` 会在运行前删除同名旧输出；若输出名含数字会断言失败（防止再次触发数字替换）。

## 8. 与 P0-1b 报告的关系

- 6 条声明全部 **confirmed**，本复核未发现与 P0-1b 的结论性矛盾。
- 新增边界：
  - Claim 1 的 TID 优先级只适用于 L2 与单 L8 块；L8 多块按“第一个 L8 块的 TID + 同 TID 后者生效”，不按 TID 优先级（§5.1）。这解决了 P0-1b 6.3 的“L8 多 TID 优先级未测”，并给出与“TID 优先级”外推相反的答案。
  - P0-1a 未确认项②（L8Trim 非零时 mid/clip/vectors）在本次非零取值下确认“仍被忽略”（§5.2）。
  - P0-1b 8.5 的数字替换现象被进一步刻画为“最后一个数字串（可非尾部、可单字符）被替换”（§5.3）。
