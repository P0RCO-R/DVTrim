#!/usr/bin/env python3
import json
tc=open('data/table_cases.md').read()
tf=open('data/table_fallback.md').read()
vp=json.load(open('data/verify_pre.json'))
ta=json.load(open('data/trace_analysis.json'))
md=json.load(open('data/model_decomp.json'))
e2e=json.load(open('data/e2e.json'))
pb=json.load(open('data/probe_b_analysis.json'))

R = r'''# P0-3b 输入 stage 边界闭合 —— 独立复核报告

**项目**：`/mnt/data/DV/DVTrim`（git 分支 `v1.2.0`；本次复核未修改源码、未修改 git、未 commit/push）
**复核对象**：`/mnt/data/DV/work/v1_2/p0_3b_input/` 的 P0-3b 结论与材料（仅作为待验证声明）
**复核日期**：2026-12-23
**复核目录**：`/mnt/data/DV/work/v1_2/p0_3b_review/`

---

## 0. 一句话结论

P0-3b 的**数值结论整体成立**：`input_exact_v2` 在本复核的 64 个**全新** RGB16 case 上与 GDB 捕获的 kernel-A pre-tone IPT **逐位一致（0.0；0/192 bit-diff）**；旧模型出现 max|Δ|=8.68e-6、21/64 case；回退条件 `frac(u)<=1e-4 OR >=0.9999` 对 L/M/S 全部成立（0/192 掩码不一致）；端到端 neutral 与 L2 均 0 LSB；通道归属 scalar=M、2-lane=[L,S] 成立。

**但 P0-3b 对 fast_ln 根因的叙述需要修正**：kernel-A 的 t^8 系数确实是 `-0.117939234`，旧模型的 `+0.117939234` 确实是 0.063 误差的来源；但**实测 kernel-B 的 even 链有效 t^8 系数也是 `-0.117939234`**（256/256 样本与 kernel-A 多项式一致，旧模型 + 号只匹配 60/256）。因此：
- 「kernel-B 的 fast_ln 有效 t^8 系数为 +0.117939234（与 kernel-A 相反）」——**refuted**：B 的有效 t^8 也是 `-0.117939234`；
- 「旧模型使用了 kernel-B 的 fast_ln（含 t^8 +0.117939234）」——**仅常量块数值对应成立，有效符号不成立**；旧模型的正号是 P0-3a 推导自身的错误，不是 kernel-B 的性质。

此外，旧模型还有两处非主因的求值顺序差异（odd 链 FMA 顺序、最终 ln 加法/FMA 顺序），v2 也一并修正；它们不是 0.063 误差的原因，但在 192 个通道中有 15 个造成 1-ulp 级 u 差异。

---

## 1. 复核范围、环境、命令与哈希

### 1.1 范围
- 独立生成 64 个新 RGB16 case（32 常规 + 32 边界），不复用 P0-3b 的捕获数据作为结论。
- 独立 GDB 捕获 kernel-A 输出（pre-tone IPT）、fast_ln 中间量、u/frac、回退掩码、最终 z。
- 独立检查 kernel-A/B 的 live 常量池与反汇编，并对 kernel-B 的 even/odd 链做 live 探针。
- 独立运行 cm_offline 生成 neutral/L2 参考输出，做端到端比较。
- 未使用 DEE / dee_dv_renderer / dvcmrenderer；只用 cm_offline 与 GDB。

### 1.2 环境与工具哈希
| 项 | 值 |
|---|---|
| cm_offline | `/mnt/data/DV/extracted/cm_offline`，sha256 `9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437` |
| XML neutral | `/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml`，sha256 `e342c23bd576d7dd17deb9e70b5e7e64874eb3d0c0a3eaebe89cd949e834ac32` |
| XML L2 | `/mnt/data/DV/work/cmtest/t_lift_gamma.xml`，sha256 `f6573e3b094de073ee41856920e1e5ed08dd9f0952537a47df3229001affba49` |
| GDB / Python / numpy | GDB 18.1-1.fc44；Python 3.14.10；numpy 2.5.5 |
| 新输入 TIFF | `inputs/review_cases.tif`，sha256 `1b2d55331967e8ad5203165b084d78f8f944649f969d429ad55b5c2448ac3a8b` |
| 参考 neutral 输出 | `out/refNeutral.tif`，sha256 `ebefe380ee598600f4fc08c65a4edd4ab42cbf3e0596ba253be74a6aec711f8e` |
| 参考 L2 输出 | `out/refLift.tif`，sha256 `11775cc2fe5ed69e10ab93805c3ef4ba3aae114c250a834a19206805884a6604` |

### 1.3 cm_offline 命令（flags）
```
cm_offline -m /mnt/data/DV/work/cmtest/<neutral_cm29_v205.xml|t_lift_gamma.xml> \
  inputs/review_cases.tif out/<refNeutral|refLift>.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
  --targ 1 --disable-gpu --disable-validation
```
- 输出名用纯字母（`refNeutral`/`refLift`），避免末段数字被替换为帧号。
- 两份日志均确认 `Content Mapping Algorithm: CM 2.9`、`Target: 1`、`Wrote frame 0`；全部日志无 `ERROR`/`FAIL`（`logs/cm_refNeutral.log`、`logs/cm_refLift.log`）。

### 1.4 GDB 方法（独立脚本）
- 程序 `starti` 后对 JIT 代码首地址 `0x7ffff7787000` 下硬件 watchpoint；命中后（JIT 写入完成）删除 watchpoint，在 A 入口 `0x7ffff7787000` 用 `%rdx` 读取参数结构（`+0x40` width、`+0x50` pstride、`qword[6]` aout、`qword[7]` ain、`qword[0..2]` LUT 指针、`qword[3..5]` 矩阵指针）。
- B 入口经反汇编确认为 `0x7ffff7788270`（A 的 `ret` 在 0x8261，B 的 prologue 在 0x8270）。在 B 入口读取 A 输出三平面（`aout + k*pstride*4`，pstride=4096）。
- 像素定位：trace 断点处读 `[rsp+0x58]`，`pix = (ptr - ain - 4)/6`；只记录 `pix<64`（=行 0）。全部 15 个断点均记录 64 个唯一 pix（0..63）。
- 脚本：`gdb/capture_a.gdb`、`gdb/trace.gdb`、`gdb/probe_b.gdb`、`gdb/probe_calls.gdb`；日志：`logs/gdb_*.log`。

---

## 2. 新 case 集

- 64 个 RGB16（32 常规 + 32 边界），写入 64×64 TIFF 的第 0 行各列；sha256 见 §1.2。
- 常规：中性 ramp 9、近黑 4、原色/二次色 6、高饱和 6、结构化 4（含 P0-3b 的 x=38 `(45000,12000,30000)` 作为锚点）、随机 3。
- 边界：黑（c=0）1、纯蓝 2（L 很小但 c>0）、中性 4（2 个高侧回退 + 1 个高侧阈值外 + `(2531)` 近整数阈值外）、R/G/B 单通道扫掠阈值内外/精确整数 16、L-only/M-only/S-only 单通道回退 9（随机搜索 18,505 次得到）。
- 与 P0-3b `new64` 仅 14/64 重合（黑、原色、`(1098)`、`(2531)`、x=38 等锚点），其余 50 个为新值。
- 输入 TIFF 与 case 清单：`inputs/review_cases.tif`、`inputs/review_cases.json`；生成脚本 `scripts/gen_cases.py`（seed 20261225/20261226）。
- 说明：`boundary_pureblue_Lsmall` 的 L 实际为 c>0（纯蓝 L 系数为正）；单通道 c=0 在 RGB16 域只出现在**纯红 S**（x=13，`(65535,0,0)`，S=0）以及黑（三通道）；已在 §5 使用。

---

## 3. pre-tone IPT 复核（kernel-A 输出 / B 输入）

**结论：`input_exact_v2` 在 64 个新 case 上与 GDB 捕获逐位一致。**

| 模型 | max\|Δ\| (IPT) | 非零 case | bit-diff |
|---|---|---|---|
| **`input_exact_v2`** | **0.0** | **0/64** | **0/192** |
| 旧 `input_exact.py`（P0-3a） | **8.68365e-06** | **21/64** | **60/192** |

- 旧模型非零 case **全部在边界组（x≥32）**；常规组 x=0..31 全部 0 残差，支持 P0-3b「常规域仍 0 残差、边界才暴露」的说法。
- 旧模型最大残差在 x=35 `(1098,1098,1098)`：`max|Δ|=8.68365e-06`（= 最终 z 差 0.00808/930.909）。该 case 旧模型 u 与 JIT **逐位相同**，残差来自旧模型错误地用 `idx<0/idx>=1024` 而非 frac 回退（见 §6）。
- 独立核对 live LUT/矩阵：LUT0/LUT1/LUT2 前缀与模型数据**全等**（932/944/1025）；`rgb2xyz`、`xyz2lms`、`ipt` 精确 float32 **全等**；IPT 预乘常量 `0x5000=0.00107421877` 与模型 `S_IPT` 一致。
- 说明：本复核未重跑 P0-3b 的 5 个旧集合（不复用其捕获数据），但新 64 case 独立覆盖了 0.0 结论；旧模型在新 case 上的 21/64 非零即为有效负对照。

### 3.1 新 case 表（捕获 I/P/T 与两模型残差）
（I/P/T 为 GDB 捕获的 A 输出三平面；v2 与捕获逐位相同；`max|Δ|` 为该 case 三通道最大绝对差。完整 9 位数值见 `results_p0_3b_review.json`。）

''' + tc + r'''

---

## 4. fast_ln 根因复核

### 4.1 kernel-A 的 fast_ln（live 反汇编 + 常量池）

- live 常量池（`data/cap_a/constpool_live.bin`，基址 `0x7ffff7785000`）：
  - A 块：`0x5034=0.149719939`、`0x5038=0.0511197634`、`0x503c=0.117939234`、`0x5040=-0.16862005`、`0x5044=0.199806675`、`0x5048=ln2`、`0x504c=83.4796219`、`0x505c=0.9999`、`0x5060=1e-4`、`0x5180=-0.249912113`、`0x5184=0.333334357`、`0x5188=-0.500001073`、`0x518c=1.0`。
  - B 块：`0x5080=-1.0`、`0x5084=0.0511197634`、`0x5088=0.149719939`、`0x508c=0.199806675`、`0x5090=0.333334357`、`0x5094=0.117939234`、`0x5098=-0.16862005`、`0x509c=-0.249912113`、`0x50a0=-0.500001073`、`0x50a4=ln2`、`0x50a8=-inf`、`0x50ac=1.44269502`。
- A 的 even 链（反汇编 `0x77b0`）：`vsubps xmm11, xmm7, xmm16`，其中 `xmm7=-0.16862005`（`[rsp+0x90]`←`0x5040`），`xmm16` lane0=`0.117939234*t2`（`xmm6`←`0x503c`，`vinsertps` 后与 broadcast `t2` 相乘）。**有效 t^8 系数 = -0.117939234**。
- odd 链：`0x5044=0.199806675` 经 `vbroadcastss`（`0x73aa`）广播，`xmm8` 参与 `vaddps xmm10, xmm16, xmm8`（lane1 = `P*t2 + 0.199806675`）；随后 `vfmadd213ps` 乘 `t2` 加 `0.333334357`/`1.0`，最后乘 `t`。`0x5044` 确实是广播而非只写 lane0。
- 最终：`ln = fma(E, ln2, even) + odd`（`0x77da` + `0x77e9`），`u = ln * 83.4796219`（`0x77f3`）。
- 结论：**`input_exact_v2.fast_ln` 与 live A 逐指令一致**；64 case × 3 通道的全部捕获中间量（x/t/t2/E/even/odd/ln/u，2-lane 的 x/t/t2/P/evenprod/E/evenE/odd/u）**0 不一致**（`scripts/analyze_trace.py`）。

### 4.2 代表例：x=38 M（`(45000,12000,30000)`，本复核 x=25）

| 步骤 | JIT 捕获 | input_exact_v2 | 旧模型 |
|---|---|---|---|
| x | 761.519714 | 761.519714 | 同 |
| t | 0.487343192 | 0.487343192 | 同 |
| t2 | 0.237503380 | 0.237503380 | 同 |
| E | 9 | 9 | 同 |
| odd | 0.532474637 | 0.532474637 | 0.532474637（本 case 恰好同） |
| **even** | **-0.135483220** | **-0.135483220** | **-0.134732693** |
| ln | 6.635315895 | 6.635315895 | 6.636066437 |
| **u** | **553.913635** | **553.913635** | **553.976318** |

- `2 * 0.117939234 * t^8 = 7.50529e-4`；实测 even 差 `-7.50527e-4`，完全吻合。旧模型 u 差 **+0.06268311**（本复核 192 通道最大差；18/192 >0.01，72/192 >0）。
- 旧模型在该 case 的 L/S u 与 JIT 逐位相同，只有 M 差 0.06268311；与 P0-3b 的 x=38 M 数字一致。

### 4.3 kernel-B 的有效符号（本次新增的独立探针）

在 B 函数 `0x8c33`（`vfmadd231ps ymm6, ymm4, ymm10`，即 `ln = (E*ln2 + even) + odd` 之前）捕获 32 次 × 8 lane = 256 个样本（`gdb/probe_b.gdb`、`data/probe_b.json`）：
- B 的 `poly_even` 与 **A 多项式 / B 解码多项式**（t^8 = -0.117939234）**256/256 一致**；与旧模型 + 号多项式仅 **60/256** 一致（仅小 t 时巧合）。
- B 的 `poly_odd` 与旧/A 多项式均 256/256 一致（两者数学同式）。
- B 的反汇编：`0x8b8e vfmsub213ps`（`0.117939234*t2 - (-0.16862005)`）、`0x8bb2 vfnmadd213ps`（取负）、`0x8bd1 vfmadd213ps`，有效 t^8 为负。

**修正**：旧模型的 `+0.117939234` 不是 kernel-B 的有效系数；kernel-A 与 kernel-B 的 t^8 符号**相同**（均为负）。旧模型的正号是 P0-3a 自身推导错误。

### 4.4 旧模型差异的分解

| 组合 | 与旧模型一致 | 与 JIT 一致 |
|---|---|---|
| sign=+1, combo=old（旧模型） | **192/192** | 120/192 |
| sign=-1, combo=A（v2） | 120/192 | **192/192** |
| sign=-1, combo=old（仅改符号） | 129/192 | 177/192 |
| sign=+1, combo=A（仅改顺序） | 130/192 | 130/192 |

- 在 250,000 点网格上：旧 vs A 的 even 差异 176,322 次、odd 差异 12 次（max 5.96e-8，1 ulp）、ln 差异 106,629 次。
- 本 192 通道上 odd 链顺序恰好 0 差异；但最终 `ln` 加法/FMA 顺序在「仅改符号」后仍有 15/192 u 差异（177/192 一致）。因此 P0-3b 的「odd 部分与 range reduction 两者相同」只在**数值多项式/range reduction** 层面成立；旧模型的 odd FMA 顺序与最终加法顺序并不相同，v2 一并修正。**0.063 大误差的唯一主因仍是 t^8 符号**，这一点 confirmed。

---

## 5. 回退条件与掩码验证

**结论：JIT 回退条件就是 `frac(u) <= 1e-4 OR frac(u) >= 0.9999`，对 L/M/S 全部成立。**

- 掩码指令（反汇编）：
  - S（2-lane lane1）：`0x7d06 vcmpleps k0,xmm19,[rsp+0xc0]`（≤1e-4）+ `0x7cfd vucomiss xmm21,xmm25` / `setae`（≥0.9999）+ `0x7d0f kshiftrb` + `0x7d19 or` + `0x7d54/0x7d58 vmovss{k1}=z0`。
  - L（2-lane lane0）：`0x7d06 k0` lane0 + `0x7d72 vucomiss xmm19,xmm25`/`setae` + `0x7d7f or` + `0x7dbf/0x7dcc vmovss{k2}=z0`。
  - M（scalar）：`0x7dc3 vcmpleps(frac,1e-4)` + `0x7dd2 vcmpleps(0.9999,frac)` + `0x7e1e korw` + `0x7e22 vmovss{k3}=z0`。
  - 阈值常量：`0x5060=1e-4`（float32 `0x38d1b717`=9.9999997e-5）、`0x505c=0.9999`（`0x3f7ff972`=0.99989998）。
- 捕获：`data/trace.json` 的 `0xd54`（S）、`0xdbf`（L）、`0xe22`（M）；掩码取寄存器低 bit。**192 个通道 0 不一致**（掩码 vs 由 JIT u 重构的 frac 规则；v2 预测 vs JIT 掩码也 0 不一致）。
- 本集 29/192 通道回退：L-only 6、M-only 9、S-only 5、LMS 全回退 3；与模型预测模式完全一致。
- 回退通道的最终 z 与 z0 **0 不一致**（`fallback_z0_mismatches=0`）。
- **阈值内外（低侧）**：x=42 M frac=9.15527e-5（回退）vs x=43 M frac=1.2207e-4（不回退）；x=47 L frac=6.10e-5（回退）vs x=48 L frac=1.83e-4（不回退）；x=52 M frac=3.05e-5（回退）vs x=53 M frac=1.53e-4（不回退）。
- **阈值内外（高侧）**：x=39 M frac=0.99993896（回退）vs x=40 M frac=0.99984741（不回退）；x=50 M frac=0.99990845（回退）vs x=51 M frac=0.99981689（不回退）；x=37 中性 frac=0.99987793（不回退）vs x=35/36 中性 frac=0.99992299/0.99993896（回退）。
- **c=0**：x=32 `(0,0,0)` 三通道 u=0、frac=0、全回退；x=13 `(65535,0,0)` S 通道 c=0、u=0、frac=0、仅 S 回退（单通道 c=0 的真实例）。
- **c>0 精确整数 u**：x=44 L u=799.0（frac=0）、x=45 M u=733.0、x=46 L u=452.0，均回退。
- `(2531,2531,2531)` x=38：frac=0.999397（JIT），不回退（mask 0,0,0）；`(42785)` frac=0.999878 也不回退；反证阈值是字面 1e-4/0.9999，而非任意近整数。
- **旧模型回退规则**是 `idx<0 or idx>=1024`：本集与 JIT 在 **25/192** 通道不一致，只在 4 个 c=0 通道（黑 3 + 纯红 S 1）上一致。即旧模型对所有 c>0 的 frac 回退都不触发。
- 最终 z：v2 与 JIT **0/192** 不一致；旧模型 **25/192** 不一致；分解见 §6.3。

### 5.1 关键回退 case 表
（`c` 为 LMS nits；`u`/`frac` 为 JIT 捕获/重构；`mask` 为 `0xdbf/0xe22/0xd54` 低 bit；`z0 vs z` 只列回退通道。）

''' + tf + r'''

---

## 6. 通道归属与旧模型 z 差异

### 6.1 通道归属（confirmed）
- `x@0x736 == x_M`：**64/64**；`x@0x968 == [x_L, x_S]`：**64/64**。
- `u@0x7f9 == u_M`：64/64；`u@0xac8` lane0 == u_L、lane1 == u_S：64/64。
- 最终 `0x11e3`：`xmm0=S`、`xmm1=L`、`xmm2=M`（各自 64/64；交叉匹配仅 17–19/64，为数值巧合）。
- 因此 P0-3b 的修正（scalar=M，2-lane=[L,S]）**confirmed**；P0-3a review 把 scalar 记作 S 不准确。P0-3a review 的 S 掩码结论实际用的是 2-lane lane1（确实是 S），其 fast_ln/u 结论用的是 M 例（x=38 M），故**不影响其数值结论**。

### 6.2 旧模型 u 差异
- 旧 u vs JIT u：max **0.06268311**（x=25 M），18/192 >0.01，72/192 >0；v2 u：max 0，0/192。
- 旧模型在 x=13（纯红 S）等 c=0 case 上 u 仍逐位一致；x=35/36 中性近整数 case 上旧 u 也逐位一致——这些 case 的旧 z 差异来自回退规则。

### 6.3 旧模型最终 z 差异分解（25/192）
| 模型 | z 与 JIT 不一致 |
|---|---|
| 旧模型（旧 fast_ln + idx 回退） | **25/192** |
| 旧 fast_ln + 正确 frac 回退 | 19/192 |
| v2 fast_ln + 旧 idx 回退 | 25/192 |
| **v2（v2 fast_ln + frac 回退）** | **0/192** |

- 旧模型 25 个 z 差异全部落在边界 case（x≥32）；常规组 0/32。
- 25 个差异中：**12 个**在「旧 fast_ln + 正确 frac 回退」下仍然存在（两缺陷重叠或 u 误差直接改变 z）；**13 个**在「旧 fast_ln + frac 回退」下会匹配 JIT，主要由旧 idx 回退规则造成（其中 x=35/36/44/46/47/50/52/59/61 的旧 u 与 JIT 逐位相同或仅 1 ulp，纯属回退规则错误）。
- 反向也有 **7 个巧合通道**（x=37 三通道、x=38 三通道、x=40 M）：旧 fast_ln 的 u 误差使 frac 从阈值外跨到 ≥0.9999，若用正确 frac 规则会误回退；旧 idx 规则恰好不回退，反而与 JIT 一致（如 x=37 L：旧 frac=0.999939 vs JIT 0.999878，JIT 不回退）。
- 因此两缺陷有重叠且存在相互作用，**不能简单拆成 19+6**；但「两者都修正后 0/192」与「旧模型 25/192」是确定的。P0-3b 的端到端「旧模型负对照」同时包含两个缺陷；本复核的 fast_ln 根因结论以 u 误差为隔离指标，是合适的。

---

## 7. 端到端结果

使用 `input_exact_v2`（或 GDB 捕获 A）+ 已验证的 `work/reverse_lut/cm_offline_lut.py: post_tone_pt/sample_rgb_u16` + `work/reverse_tone/cm_offline_tone.py: tone_map`（**未使用** tone 模块自带的 `lut_sample`），与 cm_offline RGB16 输出比较：

| 测试 | XML | v2 model | GDB 捕获 A | 旧模型 |
|---|---|---|---|---|
| 新 64 | neutral | **0 LSB / 0/64** | **0 LSB / 0/64** | 3 LSB / 8/64 |
| 新 64 | L2 lift=0.4, gain=0, gamma=0.4 | **0 LSB / 0/64** | **0 LSB / 0/64** | 4 LSB / 6/64 |

- 旧模型最大差异例：neutral x=59 `(24225,55882,59496)` R 差 3 LSB；L2 x=59 R 差 4 LSB；其余 1–3 LSB。旧模型差异 case 均为边界/单通道回退 case。
- L2 参数按 P0-2 规则由 `<Trim>0,0,0,0.4,0,0.4,0,0,0</Trim>`（lift=0.4, gain=0, gamma=0.4）构造：`slope=0.8`、`offset=0.2`、`power=1/1.2`、`chroma_weight=0`、`edge_weight=1.0`（与 P0-3b 一致，且由 P0-2 的 lift/gamma 反解公式核对）。
- 参考输出 sha256 见 §1.2；端到端脚本 `scripts/e2e.py`；结果 `data/e2e.json`。

---

## 8. 对 P0-3b 6 条结论的判定

| # | P0-3b 结论 | 判定 | 本复核依据 |
|---|---|---|---|
| 1 | fast_ln 根因：旧模型用 kernel-B 常量块系数（t^8 +0.117939234）；kernel-A t^8 为 -0.117939234；v2 u 逐位一致；旧 u max 0.0626831 | **数值根因 confirmed；kernel-B 符号叙述 refuted** | v2 u 0/192；旧 u max 0.06268311、18/192 >0.01、72/192 >0；even 差 = -2·0.117939234·t^8；旧模型 = sign+1 组合 192/192；**kernel-B live even 链也是 -0.117939234（256/256 vs 旧 60/256）** |
| 2 | 回退条件 `frac(u)<=1e-4 OR >=0.9999`，L/M/S 均成立；c=0 与 c>0 近整数均回退；`(2531)` 不回退 | **confirmed** | 0/192 掩码不一致；29 回退通道（L-only 6/M-only 9/S-only 5/全 3）；阈值内外成对例；c=0（黑、纯红 S）与 c>0 精确整数 u（799/733/452）回退；`(2531)` frac=0.999397 不回退 |
| 3 | `input_exact_v2` pre-tone 在 5 个集合 320 case + 新 64 上 0.0 残差 | **confirmed（本复核新 64 case）** | 0.0；0/64；0/192 bit-diff；LUT/矩阵全等。P0-3b 的 5 个旧集合未重跑（不复用其捕获） |
| 4 | 端到端 neutral 与 L2 均 0 LSB；旧模型 frac64+L2 2/64 1 LSB、新 64 最多 3 LSB | **confirmed（本复核新 64 case）** | neutral/L2 的 v2 与 capA 均 0/64；旧模型 neutral max 3 LSB（8/64）、L2 max 4 LSB（6/64）。P0-3b 的 frac64 数字未重跑 |
| 5 | 通道归属 scalar=M、2-lane=[L,S]；P0-3a review 把 scalar 记作 S 不准确，数值结论不变 | **confirmed** | x@0x736=M 64/64；x@0x968=[L,S] 64/64；u/z 归属 64/64；P0-3a review 的 S 掩码实际是 2-lane lane1，fast_ln 例用 M，数值结论不受影响 |
| 6 | v2 保留 LUT0 932 / LUT1 944 / LUT2 1025、精确 float32 矩阵、M 不融合、IPT 预乘 s=1/930.909、LUT2 反演 z | **confirmed** | 模型 LUT 形状 932/944/1025；live LUT 前缀全等；矩阵全等；`0x5000=0.00107421877`；M 非融合代码路径；v2 逐位一致 |

---

## 9. 未确认 / 异常项

### 9.1 未确认（保持标注）
1. `[尚未确认]` kernel-B fast_ln 的**完整 range reduction / FMA 顺序**未逐指令解码；本次只确认其 even/odd 有效多项式（even 与 A 同号同式，256/256；odd 数值同式，256/256）以及常量块内容。
2. `[尚未确认]` `idx==1024`、`den==0` 的非回退分支未触发：本集 max u=942.47、max idx=930（<1024）；`den==0` 仅 c=0，且被 frac 回退覆盖。P0-3b 的「本域不可达」成立。
3. `[尚未确认]` 仅测 target 1、neutral 与一个非中性 L2（lift=0.4, gain=0, gamma=0.4）；其他 target、L1、其他 L2 未测。
4. `[尚未确认]` A 每帧执行两遍的原因未追查；本次确认 A 被调用 128 次（2×64 行）、B 2 次（rsi=0），与「每行执行两遍」一致。
5. `[尚未确认]` 旧模型 `input_exact.py` 中 odd 链 FMA 顺序/最终加法顺序与 JIT 的差异未在 P0-3b 中单独列出；本次量化其为 1-ulp 级、非 0.063 主因。

### 9.2 异常 / 与 P0-3b 不一致处
1. **kernel-B t^8 符号**：P0-3b 把旧模型的 `+0.117939234` 归因于 kernel-B 常量块（0x5094）；live 探针显示 B 的有效 t^8 也是 `-0.117939234`（0x8b8e vfmsub + 0x8bb2 vfnmadd），旧模型的 `+0.117939234` 是其自身错误。**这是本次复核与 P0-3b 叙述的主要不一致**；不影响 v2 数值结论。
2. **「odd 部分相同」表述不精确**：range reduction 相同；odd 多项式数值相同；但旧模型 odd 的 FMA 顺序在 250k 网格上有 12 次 1-ulp 差异，最终 ln 加法/FMA 顺序在 192 通道上有 15 次 u 差异。v2 已修正。
3. **旧模型回退规则**：P0-3b 主要把旧模型当作 fast_ln 负对照；实测旧模型还使用 `idx<0/idx>=1024`，在本集 25/192 通道与 JIT 不一致，且旧模型 25 个 z 差异全部落在边界 case。
4. **单通道 c=0**：P0-3b 的 `(0,0,0)` 覆盖三通道 c=0；本次额外确认纯红 `(65535,0,0)` 的 S 通道 c=0（u=0、frac=0、仅 S 回退）。纯蓝的 L 并非 c=0（c>0，只是很小）。

---

## 10. 可复现材料

| 路径 | 说明 |
|---|---|
| `REPORT_p0_3b_review.md` | 本报告 |
| `results_p0_3b_review.json` | 机器可读汇总（含 64 case 明细、判定、分解） |
| `inputs/review_cases.tif` / `.json` | 新 64 case（sha256 见 §1.2） |
| `scripts/gen_cases.py` | 生成新 case（固定 seed） |
| `scripts/verify_pre.py` | v2/旧 pre-tone 与 GDB 捕获比较 |
| `scripts/analyze_trace.py` | 通道归属、fast_ln 中间量、u/frac/掩码/z 比较 |
| `scripts/model_decomp.py` | t^8 符号/odd 顺序/最终加法/回退规则分解 |
| `scripts/analyze_probe_b.py` | kernel-B even/odd 有效多项式判定 |
| `scripts/constpool.py` | live 常量池 A/B 块解码 |
| `scripts/e2e.py` | 端到端 neutral/L2 |
| `scripts/summary.py`、`scripts/make_tables.py`、`scripts/make_results.py`、`scripts/make_report.py` | 汇总/表格/结果/报告生成 |
| `gdb/capture_a.gdb` | A/B 入口捕获、LUT/矩阵/常量池/代码 dump |
| `gdb/trace.gdb` | 15 个断点的 fast_ln/u/掩码/z 捕获 |
| `gdb/probe_b.gdb` | kernel-B fast_ln 探针（32×8 样本） |
| `gdb/probe_calls.gdb` | A/B 调用次数计数 |
| `data/cap_a/` | A 输出三平面、LUT、矩阵、常量池、JIT 代码、maps |
| `data/trace.json`、`data/trace_analysis.json` | 逐像素捕获与比较结果 |
| `data/probe_b.json`、`data/probe_b_analysis.json` | kernel-B 探针原始/分析 |
| `data/verify_pre.json`、`data/model_decomp.json`、`data/e2e.json`、`data/constpool_review.json` | 机器可读中间结果 |
| `data/jit_review.intel.dis` | 本复核 dump 的 JIT 反汇编（objdump，基址 0x7ffff7787000） |
| `out/refNeutral.tif`、`out/refLift.tif` | cm_offline 参考输出 |
| `logs/` | cm_offline、GDB 日志 |
| `SHA256SUMS` | 全部文件哈希 |

### 复现顺序（在 `p0_3b_review/` 下）
```
python3 scripts/gen_cases.py
gdb -batch -x gdb/capture_a.gdb  --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/trace.gdb      --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/probe_b.gdb    --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/probe_calls.gdb --args /mnt/data/DV/extracted/cm_offline
cm_offline -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml inputs/review_cases.tif out/refNeutral.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
cm_offline -m /mnt/data/DV/work/cmtest/t_lift_gamma.xml inputs/review_cases.tif out/refLift.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
python3 scripts/verify_pre.py
python3 scripts/analyze_trace.py
python3 scripts/model_decomp.py
python3 scripts/analyze_probe_b.py
python3 scripts/constpool.py
python3 scripts/e2e.py
python3 scripts/summary.py
python3 scripts/make_tables.py
python3 scripts/make_results.py
python3 scripts/make_report.py
```
（`analyze_trace.py` 需先有 `data/trace.json`；`model_decomp.py` 需先有 `data/trace_analysis.json`；`e2e.py` 需先有 `out/ref*.tif` 与 `data/cap_a/a_full_planes.npy`。）

---

## 11. 复核结论摘要（给 lead）

- **P0-3b 数值结论成立**：v2 pre-tone 0.0（0/192 bit-diff）；回退条件 confirmed；端到端 neutral/L2 0 LSB；通道归属 confirmed；v2 保留项 confirmed。
- **需要修正的叙述**：kernel-B 有效 t^8 也是 `-0.117939234`，与 kernel-A 同号；旧模型 `+0.117939234` 是 P0-3a 自身错误，不是 kernel-B 的性质。「kernel-A/B 符号相反」应改为「旧模型符号与 A/B 均相反」。
- **旧模型负对照包含两个缺陷**（fast_ln t^8 符号 + idx 回退规则）；本集旧模型 pre-tone 21/64 非零、z 25/192 不一致、端到端 3–4 LSB。
- **未确认项**：kernel-B 完整 range reduction/FMA 顺序、`idx==1024`/`den==0` 非回退分支、其他 target/L1/L2、A 两遍执行原因。
'''
open('REPORT_p0_3b_review.md','w').write(R)
print('wrote REPORT_p0_3b_review.md', len(R), 'chars')
