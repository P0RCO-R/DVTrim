> **独立复核结果（2026-12-23）**：主结论 **confirmed**；一般化表述有修正（见 [P0_2_review.md](P0_2_review.md)）：idx5/idx7 恒等于 raw L1 min/max，只有 idx6 按 `clamp(L1avg, L1min+0.25·range, L1min+0.75·range)` 调整；原始 XML vs RPU 重建 XML 的差异在非中性 L1/dovi_tool 夹取下可远超 12-bit 量化。另发现 dovi_tool 2.3.4 会夹取 L1（v5.1.0 按 CM4.0 解析时 avg 下限 1229；v2.0.5 为 819）。
>
> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_2_mapping/REPORT_p0_2.md`。脚本、XML、RPU、JSON、结果、日志、GDB 日志已提交在 `experiments/v1_2/p0_2/`；输入/输出 TIFF 留在工作目录（sha256 见 `SHA256SUMS`）。
>
> 结论标签：`[官方实测]` = cm_offline 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-2：RPU → cm_offline 参考 XML 与 RPU → CM29Params 映射验证

**日期**：2026-12-23 · **范围**：target 1 / TID1 / CM2.9（L1、L2、source endpoints、target displays）  
**约束**：未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建文件，未 commit/push；所有产物在 `work/v1_2/p0_2_mapping/`。未使用 DEE / dee_dv_renderer / dvcmrenderer；只使用 cm_offline、dovi_tool。

## 0. 环境、工具与命令

| 项 | 值 |
|---|---|
| cm_offline | 6.0.0-alpha1，build `3f9c4cea89ff043b8f4385ea7031c6bf645bc8da` |
| dovi_tool | 2.3.4 |
| GDB | GNU gdb 18.1-1.fc44 |
| Python / numpy | 3.14.10 / 2.5.5 |
| 输入 | 64×64 RGB16 PQ/BT.2020 TIFF（`input_small.tif`，来自 `work/reverse_meta/meta/assets/small.tif`） |
| 源/目标格式 | `rgb bt2020 pq u16 full 64x64 24fps` → `rgb bt709 gamma_bt1886 u16 full 64x64 24fps` |

```bash
# 原始 XML → RPU
dovi_tool generate -x xml/orig/<case>.xml -o rpu/<case>.rpu
dovi_tool export -d all=json/<case>.json rpu/<case>.rpu

# cm_offline（v5.1.0 建议 --disable-validation；不加也能继续、输出相同；v2.0.5 不需要）
./extracted/cm_offline -m xml/orig/<case>.xml input_small.tif out/<case>/orig.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
  --targ 1 --disable-gpu --disable-validation

# GDB 捕获 CM29Params（32×float32）：见 scripts/gdb_dump.gdb / gdb_capture.py / gdb_batch.py
gdb -batch -x <generated.gdb> /mnt/data/DV/extracted/cm_offline
```

输出文件名全部使用纯字母 basename（如 `out/<case>/orig.tif`、`reffull.tif`）；未触发 cm_offline 的数字串→帧号替换。XML/RPU 文件名可含数字。v5.1.0 最小参考 XML 不加 `--disable-validation` 也能跑完（报 Level11 missing，继续），输出与加 flag 相同：`out/neutral/reffullnoval.tif` 与 `reffull.tif` sha256 相同。

## 1. 结论摘要

1. **L1**：XML `<ImageCharacter>min,avg,max</ImageCharacter>` ↔ RPU `min_pq,avg_pq,max_pq`（12-bit，`round(x*4095)`）。参考 XML 应写 **`code/4095` 全精度**（≥12 位有效数字），**不要 6 位小数舍入**。DVTrim 内部 L1 也应使用 `float32(code/4095)`，不要模拟 6 位舍入。`[官方实测]`
2. **L2**：直接公式全部验证通过（float32 逐字段 0 差）：
   `slope=(trim_slope/2048+1)/2`、`offset=(trim_offset/2048-1)/2`、`power=(trim_power/2048+1)/2`、`chroma=(trim_chroma_weight-2048)/4096`、`edge=1+(trim_saturation_gain-2048)/4096`、`ms=(ms_weight-2048)/2048`。`[官方实测]`
3. **L2 反解 XML**：用 `S=trim_slope/2048-1, O=trim_offset/2048-1, P=trim_power/2048-1`，`gain=S+O`、`lift=2O/(S+2+O)`、`gamma=2(2/(P+2)-1)`，chroma/sat/ms 用 `(code-2048)/2048`；写全精度。参考 XML 的 CM29Params 与直接 RPU 公式 **逐字段 0 差**。`[官方实测]`
4. **Source endpoints**：`nits = PQ_EOTF(code/4095)` 写入 `<MasteringDisplay>`；cm_offline 得到的 `sor/c1/c2/c3/targetMid` 与“直接用 `code/4095` 作 source range”的公式一致（L1 中性时 ≤1.2e-7，来自 float32 舍入）。`[官方实测]`
5. **版本**：L1/L2-only 参考 XML 推荐 **v2.0.5**（`AlgorithmVersions 2,2`，原生 CM2.9，验证干净）。v5.1.0 + `<Level254><CMVersion>2 2</CMVersion>` 输出与 v2.0.5 **逐像素 bit-identical**（6/6 cases），但 cm_offline 6.0.0-alpha1 对 v5.1.0 XML 的 validation 会失败（L9/L11 不支持；若省略 L11 则报 Level11 missing），需要 `--disable-validation`（或接受 validation warning，输出不变）。`[官方实测]`
6. **关键修正**：CM29Params 的 `+0x14/+0x18/+0x1c`（sourceMin/Mid/Max）**并不总等于 L1**。L1 中性时相等；非中性 L1 时 `sourceMid` 被调整（`other` case：`0.391028` vs 原始 L1 avg `0.45899`）。原始 L1 三元组实际存于 `+0x20/+0x24/+0x28`（我们称 idx8–10），逐位等于 `float32(code/4095)`。之前 META_REPORT A6 的 L1alt 结论来自一次错位 0x0c 的 GDB dump。`[官方实测]`
7. **验收口径**：原始 XML 的十进制值经过 12-bit RPU 量化后不可精确恢复。**原始 XML vs RPU 重建 XML 的输出不相同**（本次最大 107 LSB，`asym`）；这是 RPU 量化误差，不是映射错误。`cm_offline RGB bit-exact` 验收应比较 **DVTrim vs cm_offline(RPU 重建参考 XML)**，不应比较原始 XML 输出。`[官方实测]`
8. **非中性 L1 的 base curve**：`sourceMid`（idx6）的调整公式尚未确认；把实测的 idx6 代入 `delta` 公式后，`targetMin/Mid/Max` 与 `c1/c2/c3` 可复现（≤2.2e-7）。这是 P0-2 唯一未闭合的映射项，属于既有 CM29Params builder 的缺口，不影响 L1/L2 直接映射本身。`[尚未确认]`

## 2. 实验矩阵与闭环结果

6 个 case（均含 target display 1：0.005/100 nits，BT.709/BT.1886/HOME；另含 28/49 条目但只写 TID1 L2）：

| case | L1 (min,avg,max) | L2 `<Trim>` pos3–8 | MD (min,peak) nits |
|---|---|---|---|
| neutral | 0, 0.300122, 0.751893 | 0,0,0,0,0,0 | 0.0001, 1000 |
| lift | 同上 | 0.4,0,0,0,0,0 | 同上 |
| full | 同上 | 0.4,0.2,0.3,0.4,0.5,0.6 | 同上 |
| asym | 同上 | -0.026561,0.045332,0.322435,0,0,0 | 同上 |
| other | 0.00293, 0.45899, 0.520394 | 0,0,0,0,0,0 | 同上 |
| wide | 0, 0.300122, 0.751893 | 0,0,0,0,0,0 | 0.001, 4000 |

### 2.1 RPU 导出与重建值

| case | L1 RPU codes | L1 rebuilt (full) | L2 RPU codes (slope,offset,power,chroma,sat,ms) | L2 rebuilt pos3–8 | source codes | MD rebuilt nits |
|---|---|---|---|---|---|---|
| neutral | 0,1229,3079 | 0, 0.300122100122, 0.751892551893 | 2048,2048,2048,2048,2048,2048 | 0,0,0,0,0,0 | 7,3079 | 0.000104340545, 1000.60064 |
| lift | 0,1229,3079 | 同上 | 1229,2867,2048,2048,2048,2048 | 0.39990234375,0,0,0,0,0 | 7,3079 | 同上 |
| full | 0,1229,3079 | 同上 | 1556,2949,1514,2867,3072,3277 | 0.4,0.19970703125,0.299831555306,0.39990234375,0.5,0.60009765625 | 7,3079 | 同上 |
| asym | 0,1229,3079 | 同上 | 2196,1992,1479,2048,2048,2048 | -0.0267430754537,0.044921875,0.322653813439,0,0,0 | 7,3079 | 同上 |
| other | 12,1880,2131 | 0.0029304029304, 0.459096459096, 0.520390720391 | 2048,2048,2048,2048,2048,2048 | 0,0,0,0,0,0 | 7,3079 | 0.000104340545, 1000.60064 |
| wide | 0,1229,3079 | 0, 0.300122100122, 0.751892551893 | 2048,2048,2048,2048,2048,2048 | 0,0,0,0,0,0 | 26,3696 | 0.00101330164871, 3999.69218 |

> 顺序注意：XML `<ImageCharacter>` 与表中 L1 均按 **min,avg,max** 排列；RPU 导出 JSON 的字段顺序是 `min_pq,max_pq,avg_pq`（`max_pq` 在 `avg_pq` 前），本表已按 min,avg,max 重排。`[官方实测]`

RPU sha256 与 XML sha256 见 `SHA256SUMS`；每个 case 的 RPU 文件在 `rpu/<case>.rpu`，导出 JSON 在 `json/<case>.json`。

### 2.2 输出比较（16-bit RGB，65535 满量程）

`orig` = 原始 v5.1.0 XML；`reffull` = RPU 重建 v5.1.0 参考 XML（L1/L2/MD 全精度）；`refmd` = 同重建值但 MD 用原始 nits（隔离 L1/L2 量化）；`refsix` = L1 6 位小数；`reftwo` = L2 6 位小数；`refold` = v2.0.5 参考 XML。

| case | orig sha256 (前 12) | reffull sha256 (前 12) | orig vs reffull | orig vs refmd | reffull vs refmd | reffull vs refsix | reffull vs reftwo | reffull vs refold |
|---|---|---|---|---|---|---|---|---|
| neutral | `0aa7f6dd1874` | `bb67eb501828` | max 6, mean 0.376, 4080 px | max 1, 32 px | max 7, 4096 px | max 1, 16 px | IDENTICAL | IDENTICAL |
| lift | `23ddfecbc9e1` | `80afc6eb988f` | max 68, mean 3.309, 5504 px | max 59, 5504 px | max 9, 3648 px | IDENTICAL | max 1, 48 px | IDENTICAL |
| full | `fef2c2ffca0f` | `5668a9333a99` | max 73, mean 4.448, 4304 px | max 67, 4304 px | max 6, 2544 px | IDENTICAL | max 1, 32 px | IDENTICAL |
| asym | `6fd3b026c798` | `e45a8e25a7e1` | max 107, mean 8.355, 6320 px | max 101, 6320 px | max 6, 4320 px | IDENTICAL | max 1, 16 px | IDENTICAL |
| other | `8a47118f3d92` | `d45137939852` | max 12, mean 0.777, 4832 px | max 1, 352 px | max 12, 4848 px | max 1, 32 px | IDENTICAL | IDENTICAL |
| wide | `12fcfbed6cd6` | `328dc53ec219` | max 4, mean 0.130, 1520 px | max 1, 96 px | max 4, 1424 px | IDENTICAL | IDENTICAL | IDENTICAL |

- `reffull vs refold` 全部 bit-identical：v2.0.5 与 v5.1.0+L254 2 2 的 cm_offline 输出等价。
- `orig vs refmd` 在 L2 中性的 case（neutral/other/wide）隔离出 **L1 12-bit 量化**：max 1 LSB。
- `reffull vs refmd` 隔离出 **source endpoint 12-bit 量化**：max 4–12 LSB。
- `orig vs refmd` 在非中性 L2 case（lift/full/asym）主要反映 **L2 12-bit 量化**：max 59/67/101 LSB。
- `reffull vs refsix` / `reffull vs reftwo` 显示 6 位小数舍入可造成 1 LSB 差异（≤48 px）；全精度参考 XML 与直接公式一致，故不采用 6 位。

### 2.3 CM29Params 对比

GDB 捕获的 32×float32 布局（本机实测）：

| idx | 字段 | idx | 字段 |
|---|---|---|---|
| 0 | targetMin | 14 | sor |
| 1 | targetMid | 15 | c1 |
| 2 | targetMax | 16 | c2 |
| 3 | targetMinPQ | 17 | c3 |
| 4 | targetMaxPQ | 18 | slope |
| 5 | sourceMin (+0x14) | 19 | offset |
| 6 | sourceMid (+0x18) | 20 | power |
| 7 | sourceMax (+0x1c) | 21 | chromaWeight |
| 8–10 | 原始 L1 三元组（+0x20/+0x24/+0x28） | 22 | edgeWeight |
| 11–13 | slopeMin/Mid/Max（本次全 0） | 23 | 4.0（常量） |
|  |  | 24 | msWeight |
|  |  | 25 | 0.5（常量） |

**直接 RPU 公式 vs 参考 XML 的 CM29Params**（6/6 cases）：

| 检查项 | 结果 |
|---|---|
| L1 原始三元组 idx8–10 = `float32(code/4095)` | **0 差**（6/6） |
| L2 idx18–22,24 = 直接公式 | **0 差**（6/6） |
| targetMinPQ/MaxPQ = PQ(0.005)/PQ(100) | 2.5e-8（float32 舍入） |
| base curve（L1 中性） | ≤1.2e-7（neutral/lift/full/asym/wide） |
| base curve（other，非中性 L1） | 用实测 idx6 后 ≤2.2e-7；用 L1 avg 直接代入则不符（见 §5） |

**原始 XML vs 参考 XML 的 CM29Params 分组最大差**：

| case | L1 raw (8–10) | L2 (18–22,24) | base (0–2,14–17) | sourceAdj (5–7) |
|---|---|---|---|---|
| neutral | 4.17e-7 | 0 | 2.86e-4 | 4.17e-7 |
| lift | 4.17e-7 | 4.88e-5 | 2.86e-4 | 4.17e-7 |
| full | 4.17e-7 | 1.17e-4 | 2.86e-4 | 4.17e-7 |
| asym | 4.17e-7 | 1.15e-4 | 2.86e-4 | 4.17e-7 |
| other | 1.07e-4 | 0 | 1.25e-4 | 3.28e-6 |
| wide | 4.17e-7 | 0 | 5.19e-4 | 4.17e-7 |

（`base` 最大差来自 `c3`；`L2` 差来自 12-bit trim 码量化。）

## 3. L1 精度实验

- 参考 XML 用 `code/4095` 全精度时，cm_offline 的 L1 原始三元组 idx8–10 **精确等于** `float32(code/4095)`；与直接 RPU 公式 0 差。
- 改用 6 位小数（`refsix`）：
  - neutral：`sourceMid` 0.300121993（6 位）vs 0.300122112（全精度）；`sourceMax` 0.751892984 vs 0.751892567；`c2/c3` 差 2.4e-7/7.2e-6；输出 max 1 LSB、16 px。
  - other：`sourceMin` 0.00293 vs 0.002930403；`sourceMid` 0.459096014 vs 0.459096462；`sourceMax` 0.520390987 vs 0.520390749；输出 max 1 LSB、32 px。
  - 其余 case 输出相同。
- **结论**：参考 XML 与 DVTrim 内部都应使用 `float32(code/4095)` 全精度。6 位小数不是 RPU 的语义；它只是原始 XML 的十进制写法，不能保证恢复原值（`other` 的 avg 0.45899 无论全精度还是 6 位都变成 0.459096，因为 12-bit 码 1880 本身已偏离）。若验收目标是“复现原始 XML 的输出”而非“忠实于 RPU”，6 位小数在 neutral 上会更接近原值，但会与直接 RPU 公式不一致，且在 other 上无效；因此不作为参考 XML 规则。`[官方实测]`

## 4. L2 反解实验

- 直接公式（`slope=(trim_slope/2048+1)/2` 等）与参考 XML 的 CM29Params **逐字段 0 差**（6/6）。
- 反解公式（`lift=2O/(S+2+O)`、`gamma=2(2/(P+2)-1)` 等）生成的 XML，其 CM29Params 与直接公式 0 差；证明反解正确。`[官方实测]`
- 6 位小数（`reftwo`）会引入 1–2 ULP：例如 lift `slope` 0.800048828（全）vs 0.800049007（6 位）；full `power` 0.869628906 vs 0.869628727；`ms` 0.600097656 vs 0.600098014。输出 max 1 LSB、16–48 px（lift/full/asym），故不采用 6 位。
- `ms_weight` 边界探针（dovi_tool 2.3.4，L1/L2 其余中性）：
  - XML `ms=-0.2` → RPU `ms_weight=1638` → 直接公式 `-0.2001953125`；原始 XML 的 CM29Params idx24 = `-0.200000003`。`[官方实测]`
  - XML `ms=-1.0` → RPU `0`；XML `ms=1.5` → RPU `4095`。即 dovi_tool 把 `ms_weight` 夹在 **[0,4095]**（12-bit unsigned），未观察到负码。
  - 任务说明中的“13-bit signed”与本次 dovi_tool 2.3.4 实测不一致；RPU 规范层面的位宽/符号性 `[尚未确认]`。

## 5. Source endpoint 实验

- 反量化：`nits = PQ_EOTF(code/4095)`。
  - MD 0.0001/1000 → codes 7/3079 → nits 0.000104340545/1000.60064；`PQ(code/4095)` 相对原 nits 的 PQ 误差 +2.53% / +0.0087%。
  - MD 0.001/4000 → codes 26/3696 → nits 0.00101330164871/3999.69218；误差 +0.743% / -0.0009%。
- cm_offline 从参考 XML 得到的 `sor/c1/c2/c3/targetMid` 与“直接用 `code/4095` 作 source range”的公式一致：

| case（L1 中性） | sor orig → ref | c2 orig → ref | c3 orig → ref | targetMid orig → ref | 公式 vs ref 最大差 |
|---|---|---|---|---|---|
| neutral | 3.28650045 → 3.28661776 | 1.01192904 → 1.01197839 | 5.16267633 → 5.16296196 | 0.26030034 → 0.26029307 | ≤6.7e-8 |
| wide | 3.44421077 → 3.44424725 | 1.11147869 → 1.11155105 | 5.80426264 → 5.80478144 | 0.25263780 → 0.25263935 | ≤1.12e-7 |

  - 即反量化 nits 经 cm_offline 的 PQ 换算后，与 `code/4095` 等价（float32 舍入以内）。`[官方实测]`
- 量化影响：`reffull`（反量化 nits）vs `refmd`（原始 nits）输出 max 7/9/6/6/12/4 LSB（neutral/lift/full/asym/other/wide）。原 MD nits 不可从 RPU 恢复，反量化是最佳表示。`[官方实测]`
- 非中性 L1（`other`）：直接公式的 `delta` 若用原始 L1 avg（0.45899）会得到 `targetMid=0.365671`、`targetMax=0.427075`，与实测（0.323341/0.452707）不符；改用实测的 `sourceMid`（idx6=0.391028）后 `delta=0.067687`，`targetMid/sourceMax` 全部吻合。说明 base curve 使用的是 **调整后的 sourceMid**，而 `sourceMid` 的调整公式尚未推导。`[官方实测]` + `[尚未确认]`

## 6. 最终规则

### 6.1 参考 XML 生成规则（RPU → cm_offline，target 1，L1/L2/source/target only）

1. **版本/命名空间**：
   - 仅 L1/L2/source/target：推荐 **v2.0.5**（`<DolbyLabsMDF version="2.0.5">`，`<AlgorithmVersions>2,2</AlgorithmVersions>`，无 L254）。cm_offline 验证干净。
   - 如未来包含 L8：使用 **v5.1.0**（`xmlns="http://www.dolby.com/schemas/dvmd/5_1_0"`）+ `<Level254><CMVersion>2 2</CMVersion></Level254>`；cm_offline 6.0.0-alpha1 对 v5.1.0 XML 的 validation 会失败（L9/L11 不支持或缺失），需 `--disable-validation`（或容忍 warning，输出不变）。
2. **L1**：`min = min_pq/4095`、`avg = avg_pq/4095`、`max = max_pq/4095`；`<ImageCharacter>min avg max</ImageCharacter>`（v5.1.0 空格）或 `min,avg,max`（v2.0.5 逗号）；**全精度**（≥12 位有效数字，取 float32 最近值）。
3. **L2 TID1**：`<Trim>0 0 0 lift gain gamma chroma sat ms</Trim>`（v2.0.5 用逗号）。反解：
   - `S=trim_slope/2048-1`、`O=trim_offset/2048-1`、`P=trim_power/2048-1`
   - `gain=S+O`、`lift=2*O/(S+2+O)`、`gamma=2*(2/(P+2)-1)`
   - `chroma=(trim_chroma_weight-2048)/2048`、`sat=(trim_saturation_gain-2048)/2048`、`ms=(ms_weight-2048)/2048`
   - 写全精度。TID=1。L2 放在 Shot 级即可；v5.1.0 同时写 Frame 级也等价（本轮 v5.1.0 参考 XML 两级都写，v2.0.5 只写 Shot，输出一致）。若同时保留 TID28/49，只写 TID1 的有效 trim；P0-2 未验证其 trim 语义。
4. **Mastering display**：`min_nits=PQ_EOTF(source_min_pq/4095)`、`peak_nits=PQ_EOTF(source_max_pq/4095)`；写入 `<MasteringDisplay>` 的 `MinimumBrightness/PeakBrightness`。全精度。
   - dovi_tool 兼容性：`<PeakBrightness>` 必须是整数；精确反量化值（1000.60064、3999.69218）会导致 dovi_tool `ParseIntError`。若参考 XML 还要回灌 dovi_tool，需把 peak 取整到能映射回同一 `source_max_pq` 码的整数（本次 1001/4000 验证通过，L1/L2/source 码全部 round-trip）；cm_offline 本身接受浮点 nits。
5. **Target display**：至少 target 1：0.005/100 nits、BT.709、gamma_bt1886、HOME。28/49 可保留作结构，但不影响 target 1。
6. **L8**：不纳入 P0-2；若需要，必须 v5.1.0 + L254 2 2。

### 6.2 DVTrim 直接 RPU → CM29Params 规则（不经过 XML）

1. **L1 原始三元组**（idx8–10，+0x20/+0x24/+0x28）：`l1 = [f32(min_pq/4095), f32(avg_pq/4095), f32(max_pq/4095)]`。与参考 XML 的对应字段 **0 差**。
2. **Source range**：`spq0=source_min_pq/4095`、`spq1=source_max_pq/4095`；`r=sqrt((tpq0+tpq1)/(spq0+spq1))`、`sor=3*sqrt(1/r)`。
3. **Target range**：`tpq0=PQ(0.005)=0.0150764`、`tpq1=PQ(100)=0.5080784`；`targetMinPQ/targetMaxPQ` 即 idx3/4。
4. **Base curve**：
   - `delta = 2*((sourceMid-spq0)/(spq1-spq0))*(1-r)*sourceMid`（L1 中性时 `sourceMid=L1avg`）
   - `targetMin=max(tpq0, L1min-delta)`；`targetMid=clamp(sourceMid-delta, targetMin, targetMax)`；`targetMax=max(tpq0, min(tpq1, L1max-delta))`
   - 解 `(c1+c2*X)/(1+c3*X)=T^3`，`X=S^sor`，`S=sourceMin/Mid/Max`（idx5–7）、`T=targetMin/Mid/Max`。
   - 已对 L1 中性（5 cases）验证到 ≤1.2e-7；`other` 用实测 idx6 后 ≤2.2e-7。**`sourceMid` 的调整公式 `[尚未确认]`**。
5. **L2**：`slope=(trim_slope/2048+1)/2`、`offset=(trim_offset/2048-1)/2`、`power=(trim_power/2048+1)/2`、`chroma=(trim_chroma_weight-2048)/4096`、`edge=1+(trim_saturation_gain-2048)/4096`、`ms=(ms_weight-2048)/2048`。全部 **0 差**。建议用 double 计算，写入 CM29Params 时取 float32（本次即按此验证）。
6. **一致性**：参考 XML 的 CM29Params 与上述直接公式在 L1 原始三元组、L2 上完全一致；base curve 在 L1 中性时一致。DVTrim 若使用同一规则，可与参考 XML 的 cm_offline 输出逐位对齐（在不触发非中性 L1 的 sourceMid 缺口时）。
7. **L1 精度建议**：使用 `float32(code/4095)`；**不要**模拟 6 位小数。若 DVTrim 采用 6 位，则参考 XML 也必须用 6 位才能自洽，但会偏离 RPU 语义并产生 1 LSB 差异，故不推荐。

## 7. 差异来源与量化

| 来源 | 量级 | 证据 |
|---|---|---|
| L2 12-bit 量化 | 原始 XML vs RPU 重建最大 59/67/101 LSB（lift/full/asym） | `orig vs refmd`（同 MD） |
| L1 12-bit 量化 | ≤1 LSB（32–352 px） | `orig vs refmd`（L2 中性：neutral/other/wide） |
| Source endpoint 12-bit 量化 | ≤12 LSB | `reffull vs refmd` |
| L1 6 位小数舍入 | ≤1 LSB（≤32 px） | `reffull vs refsix` |
| L2 6 位小数舍入 | ≤1 LSB（≤48 px） | `reffull vs reftwo` |
| float32 舍入 | 直接公式 vs 参考 XML：L1/L2 0 差；targetPQ 2.5e-8；base ≤1.2e-7 | `params_gdb.json` |
| 版本（v2.0.5 vs v5.1.0+L254 2 2） | 0 | `reffull vs refold` 全部 IDENTICAL |

## 8. 未确认 / 异常项

1. **非中性 L1 的 `sourceMid` 调整公式**：`other` case 实测 `sourceMid=0.391027987`（原始 L1 avg=0.45899）；用该值代入 `delta` 可复现 target/c1/c2/c3，但如何从 L1 算出该值尚未确认。这是既有 CM29Params builder 的缺口；DVTrim 若需在非中性 L1 上逐位对齐，必须先解决。
2. **`ms_weight` 位宽**：dovi_tool 2.3.4 实测为 [0,4095] 夹取（12-bit unsigned），与任务描述的“13-bit signed”不一致；RPU 规范层面待确认。
3. **dovi_tool 的整数 PeakBrightness 限制**：精确反量化 nits 不能回灌 dovi_tool；需要取整到同一 source 码。cm_offline 不受此限。
4. **L1 缺失**：本次 6 个 RPU 均含 L1，未触发缺失路径；META_REPORT 的默认值 `(0,0.2,0.751827)` 未在本轮重测。
5. **L2 TID28/49**：本轮只验证 TID1；XML 中保留了 target 28/49 条目，但未写入其 L2 trim。
6. **原始 XML 与参考 XML 输出不一致**：不是映射错误，是 12-bit 量化。若产品要求 1.2.0 输出与“原 XML 的 cm_offline 输出”一致（而非与 RPU 重建参考一致），则从 RPU 单独无法保证；本轮最大差异 107 LSB（asym）。

## 9. 可复现材料

- 报告：`REPORT_p0_2.md`；机器可读：`results_p0_2.json`（含各 case 的 codes、重建值、直接公式、GDB params、输出 sha/差异）、`results_compare.json`、`params_gdb.json`、`ref_meta.json`。
- 脚本：`scripts/xmlbuild.py`（XML 生成）、`scripts/build_ref.py`（RPU→参考 XML）、`scripts/run_matrix.py`（cm_offline 矩阵）、`scripts/compare_outputs.py`（sha/逐样本差异）、`scripts/gdb_capture.py` / `gdb_batch.py` / `gdb_dump.gdb`（CM29Params 捕获）、`scripts/analyze.py`（汇总）、`scripts/tiffio.py`（TIFF 读取）。
- XML：`xml/orig/<case>.xml`、`xml/ref/<case>_{v510full,v510l1six,v510l2six,v205full}.xml`、`xml/refmd/<case>_v510full.xml`。
- RPU/JSON：`rpu/<case>.rpu`、`json/<case>.json`。
- 输出：`out/<case>/{orig,reffull,refsix,reftwo,refold,refmd}.tif`；GDB 输出/日志在 `out/gdb/`。
- 日志：`logs/<case>_<tag>.log`、`logs/gen_<case>.log`、`logs/exp_<case>.log`、`out/gdb/*.gdb.log`。
- `ms_weight` 边界探针：`xml/msneg.xml`、`rpu/msneg.rpu`、`json/msneg.json`、`probe_ms.json`、`out/gdb/msnegorig.tif.gdb.log`。
- sha256：`SHA256SUMS`（全部产物）。
