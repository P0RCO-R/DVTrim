> **仓库记录说明**：本报告来自另一研究会话的独立交叉复核（`work/cm_lut_inverse_fallback/`）。用 64×64 混色探针（192 通道）与 1024×64 全中性扫描（65536 码 ×3 通道）验证 kernel A 的 LUT1→LUT2 回退语义；**P0-3b v2 0 反例**（192/192、196608/196608）；并指出阈值必须按 f32 常量理解、两端闭区间。仅 kernel A，不声称端到端。材料已提交在 `experiments/v1_2/p0_3b_cross_review/`；大 TIFF/大 npy 留在工作目录。
>
> 结论标签：`[官方实测]` = cm_offline/GDB 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# 独立子问题报告：CM2.9 target1 CPU kernel A — LUT1→LUT2 反演的 frac 回退语义

日期：2026-12-23　｜　目录：`/mnt/data/DV/work/cm_lut_inverse_fallback/`
范围：**仅 RGB16 输入核 kernel A** 的 LUT1→LUT2 反演回退分支。**不主张端到端达成**；不涉及 tone map / 65³ LUT / YUV420 的结论。不得把本报告当作“L2、YUV420 端到端官方 bit-exact”完成的证据。
标签：`[官方实测]` = cm_offline 6.0.0-alpha1 实际运行 / GDB 捕获；`[源码推导]` = JIT 反汇编 + 常量池；`[实验假设]`；`[尚未确认]`。

## 0. 结论摘要（回答原问题）

| # | 问题 | 结论 | 标签 |
|---|---|---|---|
| 1 | "frac(u)≤1e-4 或 ≥0.9999 就回退 z0" 是否精确？ | **作为行为规则成立，但“字面数值”需要两处修正**：(a) 比较常量是 **float32**：`0x38d1b717 = 9.999999747378752e-05`、`0x3f7ff972 = 0.9998999834060669`，不是十进制 1e-4 / 0.9999 的无限精度值；(b) u 必须是 **JIT 自己算出的 float32 u**（`fast_ln(1+8c)*83.4796219` 的 JIT 序列），不是数学上的精确 ln。用 JIT 的 u 与这两个 f32 常量，该规则在本文所有捕获上 **0 反例** | `[官方实测]`+`[源码推导]` |
| 2 | 对 L/M/S 一致吗？ | **一致**。三通道用同一对比较常量与同一 `<=`/`>=` 语义（反汇编不同通道各有独立比较，常量池同一份）。在 65536 个中性码×3 通道逐通道 z 级验证：**0 mismatch**；三通道各自的回退码数都是 15（8 low + 7 high）。注意：三通道的 u 可以**微小地不同**（中性下 5321/65536 码的三通道 frac 不完全相等，最大差 1.8e-4），所以“规则一致”指同一判据，不是“u 一定逐位相等” | `[官方实测]`+`[源码推导]` |
| 3 | 边界等号怎么算？ | **两端都是闭区间（include）**：`vcmpleps k0,xmm19,[rsp+0xc0]` 是 `<=`；`vucomiss xmm21,xmm25` + `setae` 是 `>=`。另用“把阈值常量改成与某码 frac 完全相同”的 GDB patch 实验直接确认：阈值 == frac 时回退（z=z0），把阈值向严格方向改 1 ULP 就不回退 | `[源码推导]`+`[官方实测]` |
| 4 | 浮点误差呢？ | 阈值本身是明确的 f32 常量；比较是严格 f32 比较，没有 epsilon。u 是 f32 算术，**u 与真 ln 的差最大 4.23e-4（u 单位）**，平均 |误差| 1.87e-5（q99 7.83e-5，196608 个中性通道）。这个误差够大到会把 3/65536 个中性码的“是否回退”相对数学真值翻面 | `[官方实测]` |
| 5 | 用旧模型 `fast_ln` 的 u 算规则行吗？ | **不行（不够精确）**。audit_model/input_exact 的 `fast_ln` 与 JIT 的 u 最大差 0.0769；用它的 frac 判回退在 65536 个中性码里有 7 个翻面（每通道）。所以规则要在 JIT 的 u 上复现，必须先用逐位一致的 u 计算 | `[官方实测]` |
| 6 | “idx<0 才回退”这条旧规则？ | 作为字面规则**错误**：在 65536 个中性码上 `idx<0` 只触发 1 个，而 frac 规则触发 15 个（L 通道）。两者只在 c=0 附近等价（和之前的审计一致） | `[官方实测]` |
| 7 | 回退语义对 bit-exact 的影响 | 一旦判回退就取 z0（LUT1 插值值）。在 15 个中性回退码上，把它换成 LUT2 反演值最多差 |Δz|=0.008083（code 1098），按 IPT 矩阵估 |ΔI|≈3.47e-6。即你采用错规则时输出可差到这个量级（此前审计的 4/64 非零、max|ΔI| 8.68e-6 同阶） | `[官方实测]`+`[源码推导]` |

**一句话**：`frac(u)` 回退规则在**JIT 的 float32 u** 上、以 **f32 常量为准、闭区间**时，对 L/M/S 完全一致且可复现全部观察；但“1e-4/0.9999 是数学精确阈值 + u 用近似 ln 就行”的表述**不精确**——阈值是 f32 舍入值，u 自身误差可达 4e-4 并造成 3/65536 个翻面，且旧模型的 fast_ln 与 JIT 并不逐位一致。本子问题不触及端到端。

## 1. 范围与不做的事

- 只研究 **kernel A（RGB16→source-PQ IPT）**，CM 2.9, target 1, CPU JIT (`--disable-gpu` + `CUDA_VISIBLE_DEVICES=""`)。
- 不修改 `DVTrim/` 任何正式源码/报告；不修改输入材料（`work/cm_input_kernel_audit/` 只读取、只拷贝到自己的 data/）。
- 未 commit、未 push、未再委派。
- **不宣称 L2、YUV420、端到端官方 bit-exact 达成**。本报告对“模型/Max/Bypass”不声明任何未经核验的结论；`ANTHROPIC_MODEL` 等环境变量存在，但这不能证明调用端实际模型身份或 Max 生效，均不声称。

## 2. 环境与落实

- 二进制 `/mnt/data/DV/extracted/cm_offline`，sha256 `9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437`，`cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da) built Dec 11 2026 06:22:09`。
- 每次 cm_offline 运行/GDB 运行都在 shell 里 `CUDA_VISIBLE_DEVICES=""`（GDB 内 `set environment CUDA_VISIBLE_DEVICES ""`），并核验日志行 `GPU: none, cmd_line: disable-gpu=true, use CPU for Content Mapping pipeline.`；没有仅用 `--disable-gpu` 的记录。所有含 cm_offline 的日志都有 `GPU: none`（见 logs/，无 `GPU: cuda`）。
- GDB GNU 18.1-1.fc44，Python 3.14.10 / numpy 2.5.5。
- GDB 捕获本次 JIT base = `0x7ffff7815000`（与旧快照的 `0x7ffff7787000` 不同；所有断点用 base+offset 动态定位）。
- **地址偏移注意**：disasm 里 `0x7ffff7787d30` 对应旧 base 的偏移 **0xd30**；在本次 base 下用 `base+0xd30/0xd58/0x11e3` 命中（第一次写成 base+0x7d30 时 0 命中，已纠正）。

## 3. 实验设计（独立形成）

1. **边界中性码**：对 0..65535 全部中性 RGB16 码，用 `decode_pq→XYZ→LMS` 管线（不含 fast_ln）求 c，再在实数上求 `u=ln(1+8c)*83.4796219`；挑出 frac 最靠近 1e-4 / 0.9999 的码。
   - 发现：用“实数 ln”的最好候选与用 audit_model `fast_ln` 的候选**不是同一批**（模型 fast_ln 误差会把人推到错的格子）。这提示必须用 JIT 自己的 u（GDB 的 frac）。
2. **64×64 探针**（`data/fallback_probe.tif`，64 列）：中性边界邻域（每码取 code-1, code, code+1）、三通道混合（一个通道在边界）、控制码。GDB 在 `d30` 捕获 xmm19/xmm15 的 frac 三通道、在 `11e3` 捕获最终 z 三通道（L=xmm1, M=xmm2, S=xmm0）、在 `d58` 捕获 masked move 后值。
3. **全量中性扫描**：`1024×64` 图像 = 65536 个中性码各一次（`data/scanAll.tif`），GDB `d30`/`11e3` 捕获 65536×3 通道的 frac 与 z；用 `data/probe_lut1.npy`/`probe_lut2.npy` 做 z 级判定。
4. **等号实验**：不改业务代码，用 GDB 把 JIT 常量池的 f32 阈值临时 patch 成等于某码 frac 的 bit（再对比 1 ULP 更严的 bit），直接看是否回退。
5. **u 误差测量**：`u_JIT = j0 + frac`（j0 由 `round(u_true - frac)` 恢复，整数部分无歧义）与 `math.log(1+8c)*83.4796219` 比较；与 audit_model `fast_ln` 比。

## 4. 反汇编层面：回退判据（`[源码推导]`）

以本次捕获的 frac 值对应：`xmm19[0]=frac_L`、`xmm15[0]=frac_M`、`xmm19[1]=frac_S`（混色探针 x=32/35/38 证实），`xmm21 = vmovshdup xmm19`。

S 通道（0xd30 一带）：
- `7ffff7787cfd: vucomiss xmm21,xmm25` / `7ffff7787d03: setae cl` → `xmm21 >= xmm25`（xmm25 由常量池 `0x505c` 载入 = f32(0.9999)=0x3f7ff972）。
- `7ffff7787d06: vcmpleps k0,xmm19,[rsp+0xc0]` → 对 xmm19 的 2 个 lane 逐 lane 做 `<=`，`[rsp+0xc0]` = broadcast f32(1e-4)（常量 `0x5060`=0x38d1b717）。
- `7ffff7787d0f: kshiftrb k1,k0,1` + `7ffff7787d15: kmovd edi,k1` → 取 lane1（S）的 k0 位；`7ffff7787d19: or dil,cl`；`7ffff7787d54: kmovd k1,edi`；`7ffff7787d58: vmovss xmm1{k1},xmm1,xmm22` → mask 为真时用 xmm22（z0）覆盖反演值。
- L 路径类似出现在 0xd72 之后（`vucomiss xmm19,xmm25` + `setae`），M 路径在 0xe??（同一常量池）。三通道用的都是同一对 f32 常量。
- 因此**字面语义为**：`fallback = (frac(u_ch) <= f32(1e-4)) || (frac(u_ch) >= f32(0.9999))`，两端闭区间；u_ch 是 JIT 的 f32 u 的**小数部分**（u−trunc(u) 的 f32 结果）。

## 5. 64×64 探针结果（`[官方实测]`）

- 64 列 × 3 通道 = **192 通道**；用捕获的 frac 计算规则与“最终 z == z0（LUT1 插值）”逐通道比对：**192/192 一致，0 mismatch**（`data/probe_analysis.json`；`logs/analyze_probe.log`）。
- 回退通道 23 个：L 7、M 7、S 9；含混色中**单通道**回退（x=43 仅 S、x=46 仅 S），说明各通道独立按自己的 u 判，不是整像素一起回退。
- 该探针中实际达到的最接近边界：L 通道 frac=9.1552734375e-05（码 15290，≤1e-4 侧，距阈值 8.45e-6）；0.999908447（码 19214，≥0.9999 侧，距阈值 8.46e-6）。
- **没有自然命中等号**：全扫描 65536 码×3 通道中没有任何 frac 恰好等于 f32 阈值（0 个 equality）。原因是 u 的 f32 网格（u≈293 时 ULP=3.05e-5）比阈值粒度粗，1e-4 与 0.9999 无法落在 u 的小数网格上（除 u 极小的 n=0 理论点）。

## 6. 65536 中性码全扫描（`[官方实测]`）

- 每个中性码：先看 z 是否 bit 等于 z0，否则是否为 LUT2 反演。为避免“z0 巧合==反演值”污染，剔除 z0==zinv 的巧合（每通道 252~262 个），**未歧义样本**：
  - L: 65274/65274 agree，0 mismatch；
  - S: 65281/65281 agree，0 mismatch；
  - M: 65284/65284 agree，0 mismatch。
- 每通道回退码都是 15 个（8 个 ≤1e-4，7 个 ≥0.9999）。
- 用“idx<0 才回退”在 65536 中性码上只触发 1 个（≈c=0），而 frac 规则 15 个 → 再次否定 idx<0 字面规则。
- 三通道一致性：无任何码出现“某通道回退、另一通道不回退”的决策分歧；但 5321/65536 码三通道 u 的 frac 不逐位相等（最大差 1.8e-4）——同一判据，u 值本身可以微差。

## 7. 等号边界：GDB 阈值 patch 实验（`[官方实测]`）

为直接验证闭区间语义（自然输入达不到精确等号）：
- 低端：把常量池 1e-4 槽（pool off 0x60，本次 base−0x2000+0x60=0x7ffff7813060）patch 成 **0x39000000 = 1.220703125e-4 = 码 31412 的 frac 恰好值** → 该码 zL=446.20080566 = z0（回退）；patch 成 1 ULP 以下 0x38ffffff → zL=446.19995117（非回退，等于自然反演值）。`logs/patch_threshold_0x39000000.log` / `..._0x38ffffff.log`。
- 高端：把 0.9999 槽（0x7ffff781305c）patch 成 **0x3f7ff800 = 0.9998779296875 = 码 42785 的 frac 恰好值** → zL=607.75170898 = z0（回退）；1 ULP 以上 0x3f7ff801 → 607.75073242（非回退，等于自然值）。
- 结论：**==阈值也回退（`<=`/`>=` 闭区间）**。
- 说明：这是运行时改常量池的受控实验（不是改源代码，也不改变自然输入行为），只用于判定比较语义。

## 8. 阈值常数与 u 的数值误差（`[官方实测]`）

| 量 | 值 |
|---|---|
| f32(1e-4) | 0x38d1b717 = 9.999999747378752e-05（十进制 1e-4 差 −2.53e-12） |
| f32(0.9999) | 0x3f7ff972 = 0.9998999834060669（十进制 0.9999 差 −1.66e-8） |
| JIT u − 真 ln·83.4796219（65536×3 中性通道） | max |Δ| 4.23e-4；mean |Δ| 1.87e-5；q99 7.83e-5（u 单位） |
| 相对真值的分类翻面 | 3 / 65536 中性码（19214, 31412, 57626；用精确 double log 的 frac 参考时为 3/3/3（每通道），用 f32(log)*f32(83.48) 参考时为 L2/M1/S1） |
| audit_model `fast_ln` u − JIT u | max 0.0769 |
| 用 audit_model `fast_ln` frac 判回退的翻面 | 7 / 65536 中性码（每通道；L/M/S 各 7） |
| 阈值是否为精确的数学常数 | 否：是 f32 舍入值；必须用 bit 0x38d1b717/0x3f7ff972 比 |

**解读**：u 的 f32 计算误差本身量级（~2e-5 平均，4e-4 最大）比阈值大 1~2 个数量级；因此“用数学精确的 ln 得到 u 再套 1e-4/0.9999”会错判 3 个码。反过来，凡是声称“模型精确”的 u 与 JIT 不逐位一致，判回退就可能错。

## 9. 回退判定的数值影响（`[官方实测]`）

- 15 个中性回退码上，z0 与“若走 LUT2 反演”的 z 最大差 0.008083（码 1098，z0=15.6049109，zinv=15.5968275）；按 IPT `s*0.4` 粗估 |ΔI|≈3.47e-6（与 P0-3a 旧审计 4/64 非零 max|ΔI|=8.68e-6 同量级）。
- 反过来，3 个“真 ln 分类翻面”码的 z 差：19214 −3.97e-4、31412 8.54e-4、57626 1.16e-3（对应 ΔI≈4e-7..1.2e-6）。这些差值非 0，bit-exact 会被破坏。
- 探针中把捕获的 z 三通道经 IPT 矩阵重算，和 A 输出 planes bit 完全一致（max|Δ|=0）→ 说明 z 捕获/通道映射可信。

## 10. 尚未确认 / 界限

1. 只测了 CM 2.9 target 1、CPU JIT 的 kernel A；其他 target/TID、CM 其他版本、GPU 路径未测。
2. 只覆盖中性码全量 + 64 列混色探针；“全 RGB16 空间”未穷举（仅 65536 个中性码 = 全中性域）。
3. 等号由 disasm（`<=` / `>=`）与 patch 阈值实验给出；自然输入未命中精确等号（u 的 f32 网格达不到），这是数值可及性限制不是未确认的语义。
4. 没有 Dolby 外部参考材料；唯一标准仍是 cm_offline 自身输出。**本报告不宣称端到端（L2、YUV420）达成。**
5. 未核验调用端模型/Max/Bypass；仅记录环境变量存在，不构成证据。
6. 反汇编里 L/M 的 mask 指令未逐条做完整数据流重放（沿用了已有审计的结论 + 本次 z 级 0 mismatch 证据）；L/M 判定行为在 65536×3 与 64 列探针上均 0 反例，但“字面指令逐条”仍有残留不确定。

## 11. 产物与哈希

- 主报告：本文件。
- 复现：`REPRODUCE.md`；脚本在 `scripts/`；原始日志在 `logs/`；数据在 `data/`。
- 关键哈希：见 `SHA256SUMS`（整目录）与 `data/summary_findings.json`。
- 主要产物：
  - `data/fallback_probe.tif`（64×64，sha256 `d996fe53…`）
  - `data/scanAll.tif`（1024×64 全中性 65536 码，sha256 `703a4cef…`）
  - `data/probe_state.json`（64 列 d30/d58/11e3 捕获）、`data/scan_frac.npy`、`data/scan_z.npy`
  - `data/probe_analysis.json`、`data/scan_full_analysis.json`、`data/scan_rule_agreement.json`
  - `logs/analyze_probe.log`、`logs/analyze_scan_full.log`、`logs/scan_rule_agreement.log`、`logs/patch_threshold_*.log`
- 本目录外只读引用的材料：`work/cm_input_kernel_audit/REPORT_cm_input_kernel_audit.md`、`scripts/*`、`snapshot_p0_3a_final/data/jit64.intel.dis`、`DVTrim/docs/v1_2/experiments/P0_3a_review.md`。未修改它们。

## 12. 交叉复核 P0-3b `input_exact_v2.py`（2026-12-23，lead 会话线索；不扩大原任务）

（本条为同一 agent 收到 `CROSS_SESSION_REVIEW.md` 后追加的独立复核；不改变上面 §0 的结论。）

- 依据：`work/session-6d7b7e0c-coordination.md` 说 v2 已修 `fast_ln` 系数并按 frac 规则回退；lead 最新还纠正“kernel-B 符号叙述不成立”，我**不引用**旧因果叙述。
- 方法和结果（`scripts/verify_v2.py` → `data/verify_v2.json`；`scripts/verify_v2_frac.py` → `data/verify_v2_frac.json`）：
  1. 在**本目录 64×64 fallback_probe**（192 通道）上：`input_exact_v2.rgb16_to_ipt` 对捕获 A 平面 max|Δ|= **0.0**（0/64 非零）；`debug['L/M/S']['fallback_frac']` 与观测“z==z0” **192/192 一致（0 mismatch）**。
  2. 在**65536 中性码全扫描**上：v2 `nonlinearity` 对捕获 z 三通道 **0/196608 mismatch**；v2 `fast_ln` 对应的 `frac(u)` 对捕获的 JIT frac **0/196608 mismatch，max 0.0**（即 v2 的 u 与 JIT 逐位一致，证明此前“模型 fast_ln 差 0.077”是旧模型问题且在 v2 修正）。
  3. v2 的阈值常量与本文 §8 的 f32 值一致（`F32(1e-4)`/`F32(0.9999)`）；等号 `<=`/`>=` 语义同 §7。
  4. 关键边界值（JIT 捕获 frac）：2531=0.999397（**不**回退，证明不是更宽的 0.001）；1098=0.99992299（回退）；19214=0.99990845（回退）；15290=9.155e-5（回退）；31412=1.22e-4（不回退）；57626=6.10e-5（回退）。
- 判定：**与 v2 完全一致（0 反例）**。与 v2 的不一致仅有表述层面：v2 文档中的 `frac(u)<=1e-4` 仍要理解为 **f32 常量**（0x38d1b717/0x3f7ff972），且阈值比较不精确到十进制数学常数；本文 §8 给出该 f32 定量。
- 未复核 v2 的其他结论（tone/LUT 阶段、端到端），不在本子问题范围。
