> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_2_review/REPORT_p0_2_review.md`。独立复核用 10 个新 case、35 次 cm_offline 运行、29 次 GDB 捕获完成；脚本、XML、RPU、JSON、结果、日志、GDB 日志已提交在 `experiments/v1_2/p0_2_review/`。输入/输出 TIFF 与 `refsrc/`（dovi_tool 源码快照）留在工作目录，未提交。
>
> 结论标签：`[官方实测]` = cm_offline 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-2 独立复核报告（DVTrim 1.2.0 阶段 0）

**日期**：2026-12-23 · **复核对象**：P0-2「RPU → cm_offline 参考 XML 与 RPU → CM29Params 映射验证」的 7 条结论  
**范围**：target 1 / TID1 / CM 2.9；L1、L2、source endpoints、CM29Params 布局  
**约束**：未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建文件或 git；所有产物仅在 `work/v1_2/p0_2_review/`；未使用 DEE / dee_dv_renderer / dvcmrenderer；只使用 cm_offline、dovi_tool、GDB。  
**独立性**：本复核使用**全新的 XML、RPU、cm_offline 运行与 GDB 捕获**，未复用 P0-2 的 XML/RPU/输出/params；P0-2 的材料只作为待验证声明与 XML/GDB 方法参考。新 case 含 P0-2 未测过的非中性 L1 三元组、非中性 L2 trim、以及 MD 变化。

---

## 0. 结论摘要

> 编号按任务清单的 7 条；P0-2 报告 §1 的编号略有不同（布局修正是其第 6 条，sourceMid 未确认是其第 8 条，版本等价是其第 5 条并已并入本表第 4 条）。

| # | P0-2 结论 | 本次复核 |
|---|---|---|
| 1 | L1 顺序/全精度/6 位小数 ≤1 LSB | **confirmed**（全精度必要；6 位小数实测 0–1 LSB） |
| 2 | L2 直接公式逐字段 0 差 | **confirmed**（新 trim 全部 0.0） |
| 3 | L2 反解 XML 与直接公式 0 差 | **confirmed**（新 trim 全部 0.0） |
| 4 | source endpoints 与版本等价 | **confirmed**（4/4 版本 bit-identical） |
| 5 | CM29Params 布局修正（idx5–7 vs idx8–10） | **主结论 confirmed；一般化表述部分 refuted**：idx8–10=raw L1、base 用 idx5–7 均成立；但只有 **idx6** 会被调整，idx5/idx7 恒等于 raw min/max；「非中性 L1 时 idx6≠raw avg」被 revL1A/revL1E 反例否定（avg 在 25–75% 带内时 idx6==raw avg） |
| 6 | 原始 XML vs RPU 重建 XML 差异来自 12-bit 量化 | **confirmed 仅限 P0-2 的 6 个 case；作为一般性解释 refuted/incomplete**：dovi_tool 2.3.4 会夹取 L1（revL1A/B 差 6962/4746 LSB，见 §6），且非中性 L1 下 source endpoint 量化可放大到 86 LSB；验收口径建议仍成立 |
| 7 | 非中性 L1 的 sourceMid 调整公式尚未确认 | **本次已闭合**：`sourceMid = clamp(avg, min+0.25·range, min+0.75·range)`（9/9 有效直接探针 + 6 个非中性 L1 RPU case） |

**核心结论**：P0-2 的映射主线（L1/L2/source/布局/base curve）正确，可直接用于 1.2.0 验收；但需补两条修正：  
1. **dovi_tool 2.3.4 的 L1 clamp**（v5.1.0 XML 按 CM 4.0 解析）：`min_pq = min(round(x·4095), 12)`、`avg_pq = max(round(x·4095), 1229)`、`max_pq = max(round(x·4095), 2081)`；v2.0.5 XML（CM 2.9）的 avg 下限是 **819**。P0-2 的 6 个 case 恰好都在 clamp 范围内，所以没有暴露。新非中性 L1（min=0.1/0.05）被夹到 12，导致原始 XML vs 重建 XML 输出差 **6962 / 4746 LSB**，不是 12-bit 量化。  
2. **量化影响不是固定上限**：L1 12-bit 量化在非中性 L1 下可达 23–34 LSB（revL1E/revL1F），source endpoint 量化可达 **86 LSB**（revL1D，经 base-curve 求解放大）。P0-2 的「L1 ≤1 LSB / source ≤12 LSB」只对 P0-2 的 6 个 case 成立；其它非中性 L1 配置可显著更大。

---

## 1. 环境、命令、flags、输入/参考 sha256

| 项 | 值 |
|---|---|
| cm_offline | 6.0.0-alpha1，build `3f9c4cea89ff043b8f4385ea7031c6bf645bc8da`；`sha256 9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437` |
| dovi_tool | 2.3.4（`/home/shad/.local/bin/dovi_tool`） |
| GDB | GNU gdb 18.1-1.fc44 |
| Python / numpy | 3.14.10 / 2.5.5 |
| 输入 | `work/reverse_meta/meta/assets/small.tif`，64×64 RGB16 PQ/BT.2020 TIFF；`sha256 5d252c9cd3894d937941626bca95db0c81a1267c53fb457d138991ef69ab8afd` |
| 源/目标格式 | `rgb bt2020 pq u16 full 64x64 24fps` → `rgb bt709 gamma_bt1886 u16 full 64x64 24fps`；`--targ 1` |
| flags | 全部 `--disable-gpu`；v5.1.0 XML 加 `--disable-validation`；v2.0.5 XML（tag `old`）不加。共 35 次运行（含 6 个 refmd 隔离运行），全部 rc=0，日志均含 `Content Mapping Algorithm: CM 2.9`、`Target: 1`、`Wrote frame 0`，无 `ERROR`/`FAIL`。 |

```bash
# 原始 XML -> RPU -> JSON
dovi_tool generate -x xml/orig/<case>.xml -o rpu/<case>.rpu
dovi_tool export -d all=json/<case>.json rpu/<case>.rpu

# cm_offline（输出 basename 全部纯字母：orig / full / lsix / tsix / old / md）
extracted/cm_offline -m work/v1_2/p0_2_review/xml/.../x.xml \
  work/reverse_meta/meta/assets/small.tif work/v1_2/p0_2_review/out/<case>/<tag>.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
  --targ 1 --disable-gpu [--disable-validation]

# CM29Params（32×float32）：watchpoint 在 100-nit LUT + JIT 入口断点，内存扫描 PQ(0.005)+PQ(100)
gdb -batch -x logs/gdb/<name>.gdb extracted/cm_offline
```

> **输出命名**：cm_offline 会把输出路径最后一个数字串替换成帧号；因此 `v510full` 会变成 `v000full`、`l1six` 会变成 `l0six`。本次全部输出 basename 改为纯字母（`full/lsix/tsix/old/md/orig`），XML 文件名仍可含数字。P0-2 报告中的 `reffull/refsix/...` 输出名虽为字母，但若曾用含数字 tag 需注意此坑。

---

## 2. 新 case 与 RPU 码

10 个 case：中性基线、6 个新非中性 L1（含上下夹取边界）、2 个新 L2 trim（正/负字段）、1 个 MD 变化。`orig` = 原始 v5.1.0+L254 2 2 XML；`full` = RPU 重建 v5.1.0+L254 2 2（全精度）；`lsix`/`tsix` = L1/L2 用 6 位小数；`old` = RPU 重建 v2.0.5；`md` = 重建 L1/L2 但保留原始 MD nits（隔离 source endpoint 量化）。

| case | authored L1 (min,avg,max) | authored L2 pos3–8 | MD nits | RPU L1 codes | RPU L2 codes (s,o,p,c,sat,ms) | source codes |
|---|---|---|---|---|---|---|
| revNeutral | 0,0.300122,0.751893 | 0,0,0,0,0,0 | 0.0001/1000 | 0,1229,3079 | 2048,2048,2048,2048,2048,2048 | 7,3079 |
| revL1A | 0.1,0.4,0.7 | 0,0,0,0,0,0 | 0.0001/1000 | **12**,1638,2867 | 中性 | 7,3079 |
| revL1B | 0.05,0.6,0.65 | 0,0,0,0,0,0 | 0.0001/1000 | **12**,2457,2662 | 中性 | 7,3079 |
| revL1C | 0.00293,0.55,0.6 | 0,0,0,0,0,0 | 0.0001/1000 | 12,2252,2457 | 中性 | 7,3079 |
| revL1D | 0.00293,0.7,0.8 | 0,0,0,0,0,0 | 0.0001/1000 | 12,2867,3276 | 中性 | 7,3079 |
| revL1E | 0.00293,0.51,0.7 | 0,0,0,0,0,0 | 0.0001/1000 | 12,2088,2867 | 中性 | 7,3079 |
| revL1F | 0.00293,0.53,0.7 | 0,0,0,0,0,0 | 0.0001/1000 | 12,2170,2867 | 中性 | 7,3079 |
| revL2 | 0,0.300122,0.751893 | 0.2,0.1,0.4,0.3,0.2,0.1 | 0.0001/1000 | 0,1229,3079 | 1823,2478,1365,2662,2458,2253 | 7,3079 |
| revL2B | 0,0.300122,0.751893 | -0.15,0.25,-0.2,0.3,-0.1,0.05 | 0.0001/1000 | 0,1229,3079 | 2906,1702,2503,2662,1843,2150 | 7,3079 |
| revMD | 0,0.300122,0.751893 | 0,0,0,0,0,0 | 0.001/4000 | 0,1229,3079 | 中性 | 26,3696 |

- revL1A/revL1B 的 `min` 被 dovi_tool 从 0.1/0.05 夹到 **12**（=0.0029304），见 §6.1。  
- 参考 XML 的 L1 全精度值：`min/4095`、`avg/4095`、`max/4095`（如 3079 → 0.751892551893）；MD nits = `PQ_EOTF(code/4095)`：7/3079 → 0.000104340545 / 1000.60064；26/3696 → 0.00101330164871 / 3999.69218。  
- 原始 XML 顺序为 `min,avg,max`；RPU JSON 键序为 `min_pq,max_pq,avg_pq`（按 key 取值即无歧义）。`[官方实测]`

---

## 3. CM29Params 捕获与布局验证

**捕获情况**：矩阵 29 次 GDB 捕获全部成功（每个 XML 的 target-1 struct 通过 idx3/idx4 = PQ(0.005)/PQ(100) 且 idx5/idx7 = 预期 L1 min/max 选出；P0-2 观察到的第二个 CM40 相关 struct 被丢弃）。直接 L1 探针 11 次中 9 次成功（2 次 LUT watchpoint 未命中，见 §7）。

### 3.1 布局与 L1（重点）

**全部 29 次捕获**：
- `idx8–10`（+0x20/+0x24/+0x28）= `float32(code/4095)`，**最大误差 0.0**（orig 为 authored 值，ref 为 code/4095）。`[官方实测]`
- `idx5` = raw L1 min，`idx7` = raw L1 max，**最大误差 0.0**；`idx5–7` 与 `idx8–10` 的差异只在 `idx6`。`[官方实测]`
- `idx6`（sourceMid）= `clamp(L1 avg, L1min + 0.25·range, L1min + 0.75·range)`，**最大残差 3.0e-8**（float32 舍入）。`[官方实测]`

| case（full 重建） | L1 (min,avg,max) | idx5–7 | idx8–10 | idx6 是否被夹 | frac |
|---|---|---|---|---|---|
| revNeutral | 0, 0.300122, 0.751893 | 0, 0.300122, 0.751893 | 同 idx5–7 | 否 | 0.399 |
| revL1A | 0.0029304, 0.400000, 0.700122 | 0.0029304, 0.400000, 0.700122 | 同 idx5–7 | 否（0.4 在 [0.177, 0.526] 内） | 0.570 |
| revL1B | 0.0029304, 0.600000, 0.650061 | 0.0029304, **0.488278**, 0.650061 | 0.0029304, **0.600000**, 0.650061 | **是**（上限 0.4883） | 0.750 |
| revL1C | 0.0029304, 0.549939, 0.600000 | 0.0029304, **0.450733**, 0.600000 | 0.0029304, **0.549939**, 0.600000 | **是**（上限 0.4507） | 0.750 |
| revL1D | 0.0029304, 0.700122, 0.800000 | 0.0029304, **0.600733**, 0.800000 | 0.0029304, **0.700122**, 0.800000 | **是**（上限 0.6007） | 0.750 |
| revL1E | 0.0029304, 0.509890, 0.700122 | 0.0029304, 0.509890, 0.700122 | 同 idx5–7 | 否（0.5099 在 [0.177, 0.526] 内） | 0.727 |
| revL1F | 0.0029304, 0.529915, 0.700122 | 0.0029304, **0.525824**, 0.700122 | 0.0029304, **0.529915**, 0.700122 | **是**（上限 0.5258） | 0.750 |

**base curve 验证**（用 idx5–7 作为 S，idx6 作为 sourceMid；`spq` 取 source codes/4095 或 MD nits，`tpq` = PQ(0.005)/PQ(100)）：

| 误差项（全部 case） | 用 idx5–7 | 用 idx8–10 |
|---|---|---|
| targetMin/Mid/Max | ≤ 2.6e-8 | 0.05–1.54（被夹 case 明显不符） |
| sor | ≤ 9.0e-8 | — |
| c1 | ≤ 1.5e-11 | — |
| c2 | ≤ 7.2e-8 | — |
| c3 | **≤ 1.33e-6** | 0.05–1.54 |

- 对 revL1B/C/D/F（idx6 被夹），用 idx8–10 直接代入 base curve 会使 target/c3 误差达到 0.05–1.54；用 idx5–7 则复现到 ≤1.33e-6。**base curve 使用 idx5–7**：**confirmed**。`[官方实测]`
- **c3 残差说明**：3×3 线性方程条件数 260–1120，c3 对输入 1e-7 扰动敏感约 1–3e-6；用 double 计算 target 点时 c3 残差 ≤1.33e-6，用捕获的 float32 target 点时可达 ~3e-6（P0-2 的 other case 用捕获 target 点复算也有 2.8–5.5e-6）。P0-2 的「≤2.2e-7」对非中性 L1 偏乐观，但映射公式本身无误。`[官方实测]` + `[源码推导]`
- **对 P0-2 第 5 条的细化**：P0-2 写「非中性 L1 时 idx6 不等于原始 L1 avg」；本次 revL1A（非中性，avg=0.4，在 25–75% 带内）与 revL1E（avg=0.51，带内）都满足 `idx6 == raw avg`。正确表述是：**只有 avg 落在 [min+25%·range, min+75%·range] 之外时 idx6 才被夹取**；idx5/idx7 从不调整。`[官方实测]`

### 3.2 L2（新 trim）

- **直接公式**（revL2/revL2B，full 重建）：`slope/offset/power/chroma/edge/ms` 六个字段与公式 **全部 0.0 误差**。`[官方实测]`
- **反解公式**：参考 XML 由 `S=s/2048−1, O=o/2048−1, P=p/2048−1`、`gain=S+O`、`lift=2O/(S+2+O)`、`gamma=2(2/(P+2)−1)`、chroma/sat/ms=(code−2048)/2048 生成；其 CM29Params 与直接公式 **0.0**。`[官方实测]`
- 6 位小数（`tsix`）使 L2 字段偏差 ≤4.17e-7，输出 max 1 LSB（revL2 160 px、revL2B 192 px）。`[官方实测]`
- 原始 XML（十进制 authored 值）的 L2 参数与 code 公式差 ≤5.3e-8（来自 12-bit 量化），属预期。

| case | tag | slope | offset | power | chroma | edge | ms |
|---|---|---|---|---|---|---|---|
| revL2 | orig | 0.94499999 | 0.10500000 | 0.83333331 | 0.15000001 | 1.10000002 | 0.10000000 |
| revL2 | full | 0.94506836 | 0.10498047 | 0.83325195 | 0.14990234 | 1.10009766 | 0.10009766 |
| revL2 | tsix | 0.94506878 | 0.10498022 | 0.83325207 | 0.14990249 | 1.10009754 | 0.10009800 |
| revL2B | orig | 1.20937502 | -0.08437500 | 1.11111116 | 0.15000001 | 0.94999999 | 0.05000000 |
| revL2B | full | 1.20947266 | -0.08447266 | 1.11108398 | 0.14990234 | 0.94995117 | 0.04980469 |
| revL2B | tsix | 1.20947289 | -0.08447287 | 1.11108398 | 0.14990249 | 0.94995099 | 0.04980500 |

### 3.3 Source endpoints 与版本

- **source range**：revNeutral/revMD 的 ref XML 用 `nits=PQ_EOTF(code/4095)`；cm_offline 的 `sor/c1/c2/c3/targetMid` 与直接用 `code/4095` 的公式一致（base 误差 ≤1.12e-7）。原始 XML 则与 `PQ(MD nits)` 公式一致（≤8.97e-8）。`[官方实测]`
- **版本等价**：`full`（v5.1.0+L254 2 2）与 `old`（v2.0.5）在 revNeutral / revL1A / revL2 / revMD 上 **4/4 bit-identical**（max 0）。`[官方实测]`
- 原始 MD nits 不可从 RPU 精确恢复：MD 量化单独造成 revNeutral 6 LSB、revMD 4 LSB；非中性 L1 下可放大（§6.2）。

---

## 4. 输出比较（16-bit RGB，65535 满量程）

`orig`=原始 XML，`full`=RPU 重建，`md`=重建 L1/L2 + 原始 MD，`old`=v2.0.5 重建，`lsix`/`tsix`=6 位小数。表中为 max / mean / ndiff。

| case | orig vs full | orig vs md | md vs full | full vs old | full vs lsix | full vs tsix |
|---|---|---|---|---|---|---|
| revNeutral | 6 / 0.376 / 4080 | — | — | **0（IDENTICAL）** | 1 / 0.001 / 16 | — |
| revL1A | **6962** / 324.93 / 7712 | 6963 / 324.99 / 7680 | 23 / 0.884 / 5408 | **0（IDENTICAL）** | 0（IDENTICAL） | — |
| revL1B | **4746** / 224.05 / 7360 | — | — | — | 1 / 0.003 / 32 | — |
| revL1C | 13 / 1.124 / 5536 | 1 / 0.001 / 16 | 13 / 1.122 / 5536 | — | — | — |
| revL1D | 86 / 4.389 / 7648 | **0（IDENTICAL）** | 86 / 4.389 / 7648 | — | — | — |
| revL1E | 35 / 1.439 / 3248 | 23 / 2.305 / 6496 | 17 / 1.908 / 6496 | — | — | — |
| revL1F | 74 / 3.393 / 6768 | 34 / 1.652 / 4784 | 49 / 2.204 / 6672 | — | — | — |
| revL2 | 9 / 1.238 / 4720 | 10 / 1.464 / 4736 | 6 / 0.382 / 3536 | **0（IDENTICAL）** | — | 1 / 0.013 / 160 |
| revL2B | 75 / 6.169 / 7408 | — | — | — | — | 1 / 0.016 / 192 |
| revMD | 4 / 0.130 / 1520 | — | — | **0（IDENTICAL）** | — | — |

- `full vs old` 全部 IDENTICAL（4/4）；`revNeutral` 的 orig/full sha256 与 P0-2 完全一致（`0aa7f6dd1874` / `bb67eb501828`），`revMD` 与 P0-2 的 wide 一致（`12fcfbed6cd6` / `328dc53ec219`），说明环境与 P0-2 可比。`[官方实测]`
- `revL2`：L2 量化（orig vs md）10 LSB、MD 量化（md vs full）6 LSB，合计 9 LSB。`[官方实测]`
- `revL2B`（负 trim）：orig vs full 75 LSB，与 P0-2 的 asym/full 量级一致，主要来自 L2 量化。`[官方实测]`
- `revL1A/revL1B` 的数千 LSB 来自 dovi_tool L1 clamp，不是量化（§6.1）。`[官方实测]`
- `revL1D`：orig vs md **IDENTICAL**（L1 量化 0 影响），md vs full 86 LSB（纯 source endpoint 量化）；`revL1E/revL1F` 的 orig vs md 23/34 LSB 则是 L1 avg 量化经 sourceMid 传递。`[官方实测]`

---

## 5. sourceMid 调整规则（P0-2 唯一未闭合项，本次闭合）

**规则**（`[官方实测]`）：

```
range = L1max - L1min
sourceMid(idx6) = clamp(L1avg, L1min + 0.25*range, L1min + 0.75*range)
```

**证据 A：RPU case**（`full` 重建，frac=(idx6−idx5)/(idx7−idx5)）：
- revL1B/C/D/F：frac = 0.750000（上限），且 idx6 ≠ raw avg；
- revL1A：frac = 0.569527 = raw avg 位置（0.400000），无夹取；
- revL1E：frac = 0.727145 = raw avg 位置（0.509890），无夹取；
- revL1F：raw avg 0.529915 > 上限 0.525824 → 夹到 0.525824。
- 预测残差 ≤3.0e-8。

**证据 B：直接 cm_offline L1 探针**（不经过 dovi_tool，v5.1.0+L254 2 2 minimal XML，仅改 L1）：

| probe | L1 (min,avg,max) | idx5–7 | frac | clamp 预测 |
|---|---|---|---|---|
| dNoClamp | 0.1, 0.4, 0.7 | 0.1, 0.4, 0.7 | 0.50000 | 0.400000 |
| dUpper | 0.1, 0.6, 0.7 | 0.1, 0.55, 0.7 | 0.75000 | 0.550000 |
| dLower | 0.2, 0.25, 1.0 | 0.2, 0.4, 1.0 | 0.25000 | 0.400000 |
| dLower2 | 0.2, 0.35, 1.0 | 0.2, 0.4, 1.0 | 0.25000 | 0.400000 |
| dLowerNo | 0.2, 0.5, 1.0 | 0.2, 0.5, 1.0 | 0.37500 | 0.500000 |
| dMid | 0.5, 0.55, 0.6 | 0.5, 0.55, 0.6 | 0.50000 | 0.550000 |
| dRange | 0, 0.9, 1.0 | 0, 0.75, 1.0 | 0.75000 | 0.750000 |
| dRange3 | 0.3, 0.4, 1.0 | 0.3, 0.475, 1.0 | 0.25000 | 0.475000 |
| dNeutral | 0, 0.300122, 0.751893 | 0, 0.300122, 0.751893 | 0.39916 | 0.300122 |

- 上下限均被触发（dLower/dLower2/dRange3 为下限；dUpper/dRange 为上限）；夹取在 **PQ code 空间线性**（dRange 的 0.75 而非 nits 空间的 75%）。`[官方实测]`
- 2 个探针（0.2/0.9/1.0 与 0.3/0.9/1.0）因 GDB LUT watchpoint 未命中未取到参数（见 §7），不影响规则判定。
- **回代 P0-2 的 other case**：L1=(0.00293, 0.45899, 0.520394) → 上限 0.00293+0.75×(0.520394−0.00293)=**0.391028**，与其 GDB 实测 idx6=0.391028 一致（frac=0.74999994）；因此 P0-2 的 other case 也符合本规则，无需再假设额外机制。`[官方实测]`

**含义**：P0-2 的「尚未确认」项已可闭合。DVTrim 的 CM29Params builder 应实现该夹取；否则在非中性 L1 且 avg 超出 25–75% 带时，targetMin/Mid/Max 与 c1/c2/c3 会与 cm_offline 不一致（revL1B/C/D/F 的 base 误差会从 ≤1.4e-6 恶化到 0.05–1.54）。`[官方实测]` + `[源码推导]`

---

## 6. 新发现与对 P0-2 的修正

### 6.1 dovi_tool 2.3.4 会夹取 L1（P0-2 未覆盖）

dovi_tool 源码（`dolby_vision/src/rpu/extension_metadata/blocks/level1.rs`，`clamp_values_int`；`refsrc/` 为 main 分支快照，2.3.4 二进制行为与下列常量一致，见探针）：

```
min_pq = clamp(min_pq, 0, 12)
max_pq = clamp(max_pq, 2081, 4095)
avg_pq = clamp(avg_pq, avg_min, max_pq - 1)      # avg_min = 819 (V29) / 1229 (V40)
```

`dolby_vision/src/xml/parser.rs` 的 `is_cmv4()` 为 `xml_version >= 0x402`；**v5.1.0 XML 的 version=0x510，因此被 dovi_tool 当作 CM 4.0**（即使写了 `<L254><CMVersion>2 2</CMVersion>`），avg 下限取 **1229**；v2.0.5 XML（0x205）取 **819**。`[官方实测]` + `[源码推导]`

**探针（18 组 L1 × 2 版本 + 4 组 ms，`probe/clamp_probe.json`）**：

| XML L1 (min,avg,max) | v5.1.0 导出 codes | v2.0.5 导出 codes |
|---|---|---|
| 0.0005,0.4,0.7 | 2,1638,2867 | 2,1638,2867 |
| 0.001,0.4,0.7 | 4,1638,2867 | 4,1638,2867 |
| 0.002,0.4,0.7 | 8,1638,2867 | 8,1638,2867 |
| 0.0029,0.4,0.7 | 12,1638,2867 | 12,1638,2867 |
| 0.003,0.4,0.7 | 12,1638,2867 | 12,1638,2867 |
| 0.01,0.4,0.7 | **12**,1638,2867 | **12**,1638,2867 |
| 0.1,0.4,0.7 | **12**,1638,2867 | **12**,1638,2867 |
| 0.1,0.15,0.7 | 12,**1229**,2867 | 12,**819**,2867 |
| 0.1,0.2,0.7 | 12,**1229**,2867 | 12,**819**,2867 |
| 0.1,0.25,0.7 | 12,**1229**,2867 | 12,1024,2867 |
| 0.1,0.29,0.7 | 12,**1229**,2867 | 12,1188,2867 |
| 0.1,0.3,0.7 | 12,1229,2867 | 12,1229,2867 |
| 0.1,0.31,0.7 | 12,1269,2867 | 12,1269,2867 |
| 0.1,0.5,0.7 | 12,2048,2867 | 12,2048,2867 |
| 0,0.3,0.15 | 0,1229,**2081** | 0,1229,**2081** |
| 0,0.3,0.5 | 0,1229,**2081** | 0,1229,**2081** |
| 0,0.3,0.51 | 0,1229,2088 | 0,1229,2088 |
| 0,0.3,0.6 | 0,1229,2457 | 0,1229,2457 |

- 结论：`min = clamp(round(x·4095), 0, 12)`、`max = clamp(round(x·4095), 2081, 4095)`、`avg = clamp(round(x·4095), 1229 或 819, max_pq−1)`。`[官方实测]` + `[源码推导]`
- P0-2 的 6 个 case 的 L1（neutral 0/1229/3079、other 12/1880/2131、wide 同 neutral）都在 clamp 范围内，所以其「orig vs reffull 只差量化」在这些 case 上成立；但**不能外推**到任意 L1。revL1A/revL1B 就是反例（输出差 6962/4746 LSB）。  
- 影响：若 1.2.0 需要「从 RPU 忠实复现」，clamp 发生在生成端、RPU 里已是夹取后的值，重建端无法恢复原始 XML 的 L1；因此 P0-2 的验收口径（比较 DVTrim vs cm_offline(RPU 重建 XML)）仍然正确，但若产品要求「与原始 XML 的 cm_offline 输出一致」，在 L1 越界时不可能做到。`[官方实测]` + `[实验假设]`

### 6.2 量化影响不是固定上限

- **L1 12-bit 量化**：当 sourceMid 不随 avg 量化而变时 ≤1 LSB（revNeutral 1 LSB；revL1C 1 LSB；revL1D 因 sourceMid 被夹到 75% 而与 avg 无关，orig vs md 为 0）；但 avg 在 25–75% 带内时，L1 avg 的 1e-4 级量化会经 sourceMid→delta→target 点放大：revL1E orig vs md **23 LSB**、revL1F **34 LSB**。`[官方实测]`
- **Source endpoint 量化**：L1 中性时 4–6 LSB（revMD/revNeutral）；非中性 L1 下可放大到 **86 LSB**（revL1D md vs full），revL1F 49 LSB、revL1A 23 LSB、revL1E 17 LSB、revL1C 13 LSB。原因是 MD 的 12-bit 量化改变 `r/sor/delta`，经 ill-conditioned 的 base-curve 求解放大到 c2/c3 与 targetMid。`[官方实测]`
- **L2 12-bit 量化**：取决于 trim 幅度；revL2（小 trim）10 LSB，revL2B（负 trim）75 LSB，与 P0-2 的 59–107 LSB 一致。`[官方实测]`
- 因此 P0-2 第 6 条应表述为：**原始 XML vs 重建 XML 的差异 = L1/L2/source 的 12-bit 量化 + dovi_tool 的 L1 clamp（若越界）**；在 P0-2 的 6 个 case 中 clamp 未触发，故表现为纯量化。`[官方实测]`

### 6.3 base curve 容差

- 3×3 求解条件数 260–1120；c3 残差最大 1.33e-6（double target 点）/ ~3e-6（captured target 点）；target 点与 sor ≤2.6e-8/9.0e-8。P0-2 的「≤2.2e-7」对 L1 中性 case 成立，对非中性 L1 应放宽到 ~1.4e-6（c3）。`[官方实测]` + `[源码推导]`
- 这不影响「base curve 使用 idx5–7」的判定：idx8–10 的误差是 0.05–1.54，量级完全不同。

### 6.4 ms_weight

- dovi_tool 2.3.4：XML `-0.2 → 1638`、`-1.0 → 0`、`1.5 → 4095`、`2.0 → 4095`，即夹在 **[0, 4095]**（12-bit unsigned）。P0-2 的观察复现。`[官方实测]`
- RPU 规范层面的位宽/符号性仍 `[尚未确认]`；本次未在 cm_offline 侧验证 ms_weight 的实际作用（target 1 / SDR 路径下 ms 影响很小或无效）。

---

## 7. 未确认 / 异常项

1. **GDB 捕获的 2 个探针失败**：dUpper2 (0.2,0.9,1.0) 与 dRange2 (0.3,0.9,1.0) 未命中 LUT watchpoint（`/proc` 扫描无 struct），程序正常退出；属**插桩限制**（被监视的 LUT 条目在这些 L1 配置下未被读取），不是映射失败。sourceMid 规则已由 9 个探针（含上下限）与 6 个非中性 L1 RPU case 充分覆盖。
2. **L1 missing（defaults）路径**未重测（P0-2 也未测）。
3. **L2 TID28/49** 的 trim 语义未测；本轮只写 TID1。
4. **DVTrim 内部实现**未执行；本复核只验证 cm_offline 参考端与直接公式。P0-2 关于「DVTrim 内部应使用 float32(code/4095)」的建议，本次只验证了参考端：6 位小数会偏离直接公式（≤4.17e-7）并可能造成 0–1 LSB 输出差，故全精度是正确选择。
5. **dovi_tool L1 clamp 的规范依据**：源码确认是工具实现；是否为 Dolby 规范要求未评估。v5.1.0 被 dovi_tool 当 CM 4.0 解析这一点，与 cm_offline 选择 CM 2.9 不矛盾（两者独立）。
6. **c3 残差**：≤1.33e-6 是 double 求解的残差；cm_offline 内部求解精度/顺序未完全逆向，故不把「≤2.2e-7」作为硬验收阈值。
7. **revL1A/revL1B 的 orig vs ref 差异**（6962/4746）不应被解读为 P0-2 映射错误；它是 dovi_tool clamp 导致「原始 XML 的 L1 不可表示」。
8. **revL1D 的 86 LSB** 是 source endpoint 量化放大；若 1.2.0 需要控制该差异，应在参考 XML 中使用 `PQ_EOTF(code/4095)`（已做），或考虑从 source codes 直接构造 source range 而不经 MD nits 往返。

---

## 8. 可复现材料清单

目录：`/mnt/data/DV/work/v1_2/p0_2_review/`

- 报告：`REPORT_p0_2_review.md`（本文件）；机器可读：`results_p0_2_review.json`（环境、命令、cases、RPU codes、ref 值、输出 sha/rc、GDB params、检查结果、探针、判定、开放项）。
- 中间结果：`results_gen.json`、`results_cm.json`、`results_gdb.json`、`results_compare.json`、`analysis.json`、`ref_meta.json`、`results_probe_l1.json`、`probe/clamp_probe.json`、`tables.md`。
- 脚本：`scripts/xmlbuild.py`（v5.1.0/v2.0.5 模板）、`build_orig.py`、`gen_rpu.py`、`build_ref.py`、`run_cm.py`、`gdb_dump.gdb` / `gdb_capture.py` / `gdb_batch.py`、`probe_l1.py`、`probe_clamp.py`、`compare.py`、`analyze.py`、`aggregate.py`、`tables.py`、`tiffio.py`。
- XML：`xml/orig/<case>.xml`（10 个）、`xml/ref/<case>_{full,lsix,tsix,old,md}.xml`（25 个）。
- RPU/JSON：`rpu/<case>.rpu`、`json/<case>.json`。
- 输出：`out/<case>/<tag>.tif`（35 个）；GDB 日志：`logs/gdb/`；cm_offline 日志：`logs/cm_<case>_<tag>.log`。
- 探针：`probe_l1/*.xml`、`probe/c*.xml|rpu|json`、`probe/clamp_probe.json`。
- 参考源码：`refsrc/dovi_tool-main/`（dovi_tool main 分支快照，tarball sha256 `eea9920f3baac690250706d9efc38d55c841a416408eba2c102c307882882761`）；关键文件 `dolby_vision/src/rpu/extension_metadata/blocks/level1.rs`、`dolby_vision/src/xml/parser.rs`。
- sha256：`SHA256SUMS`（410 个文件，不含 `refsrc/` 与自身）。

**复现顺序**：

```bash
cd /mnt/data/DV
python3 work/v1_2/p0_2_review/scripts/build_orig.py
python3 work/v1_2/p0_2_review/scripts/gen_rpu.py
python3 work/v1_2/p0_2_review/scripts/build_ref.py
python3 work/v1_2/p0_2_review/scripts/run_cm.py            # 全部 cm_offline
python3 work/v1_2/p0_2_review/scripts/gdb_batch.py         # 全部 GDB 捕获
python3 work/v1_2/p0_2_review/scripts/probe_l1.py          # 直接 L1 探针
python3 work/v1_2/p0_2_review/scripts/probe_clamp.py       # dovi_tool clamp/ms 探针
python3 work/v1_2/p0_2_review/scripts/compare.py
python3 work/v1_2/p0_2_review/scripts/analyze.py
python3 work/v1_2/p0_2_review/scripts/aggregate.py
python3 work/v1_2/p0_2_review/scripts/tables.py
```

> 注：`run_cm.py` 对已存在的 `results_cm.json` 做合并；若重跑全部 tag 会重新生成所有输出（约 3 分钟）。GDB 捕获约 13 s/次，4 并发。
