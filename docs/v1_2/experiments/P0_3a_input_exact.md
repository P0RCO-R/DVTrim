> **独立复核结果（2026-12-23）**：常规域 6/6 结论 **confirmed**；端到端 0 LSB（neutral 与 L2 均 64/64）；LUT2 角色/LUT1 944 项/残差根因均确认。复核新增修正：JIT 回退条件不是 `idx<0`，而是 `frac(u) <= 1e-4 OR frac(u) >= 0.9999`；`input_exact.py` 的 `fast_ln` 非 JIT 精确（u 最大差 0.063），在 64 个近整数 u 边界 case 上 11/64 不位精确（max 8.7e-6 I）。全局位精确需 P0-3b 修正。详见 [P0_3a_review.md](P0_3a_review.md)。
>
> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_3a_input/REPORT_p0_3a.md`。精确模型 `input_exact.py`、捕获数据、LUT/矩阵数据、GDB 日志、脚本、输入/输出已提交在 `experiments/v1_2/p0_3a/`。
>
> 结论标签：`[官方实测]` = cm_offline/GDB 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-3a：cm_offline kernel A（pre-tone IPT）精确复现与 LUT2 角色

日期：2026-12-23　｜　分支：DVTrim v1.2.0 阶段 0　｜　范围：仅 kernel A（RGB16 → pre-tone IPT）
结论标签：`[官方实测]`＝GDB/官方二进制实测；`[源码推导]`＝JIT 反汇编/常量推导；`[实验假设]`＝未完全证实的假设；`[尚未确认]`＝证据不足。

## 0. 结论摘要

| 项目 | 结论 | 标签 |
|---|---|---|
| kernel A 的 RGB16 → pre-tone IPT | 64 个 case × 3 平面 **float32 位精确**：max\|Δ\| = **0.0** | `[官方实测]` |
| 最终 IPT 的 z 来源 | **LUT2 反演**（PQ EOTF 表），不是 LUT1 的直接结果 | `[官方实测]` |
| LUT2 角色（tone 报告称“辅助/细化、最终用 LUT1”） | **refuted**：LUT2 参与并决定最终 z；LUT1 仅用于选区间索引 j 与边界回退 | `[官方实测]` |
| LUT1 有效项数（tone 报告称 943） | **refuted**：实际 **944** 项（0..943）；LUT1[943]=931.5302 与公式一致，LUT1[944] 为垃圾 | `[官方实测]` |
| pre-tone 残差根因（tone 报告猜测 LUT1 索引偏低） | **refuted/修正**：主因是旧模型直接用 LUT1 的 z0（近黑处误差可达 1.6e-3 in I）；次因是矩阵常数取了 6 位小数（高饱和 P 误差 ~9e-6） | `[官方实测]`+`[源码推导]` |
| 端到端 RGB16（input_exact + 已验证 LUT/P/T 阶段） | 64/64 case **0 LSB** | `[官方实测]` |
| 旧 tone 模块的 LUT1 clamp=1022 | bug：表只有 944 项，高码值会越界；应 clamp 到 942（i+1≤943） | `[官方实测]` |

**一句话**：kernel A 已完全闭合。真正的公式是“LUT1 给整数区间 j，LUT2（PQ EOTF）反演得到精确 z”；把 LUT2 当辅助、直接用 LUT1 的 z0，正是前一个 tone 模型残差的来源。

## 1. 环境、工具与复现命令

- 二进制：`/mnt/data/DV/extracted/cm_offline`，`cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)`，CPU 路径 `--disable-gpu`。
- GDB：`GNU gdb (Fedora Linux) 18.1-1.fc44`；Python 3 / numpy 2.5.5。
- 输入：64×64 RGB16 TIFF `inputs/cases.tif`（每行相同，列 x = case x；64 个 case：11 中性 ramp、11 近黑、16 彩色/高饱和、8 极值、18 随机），sha256 `a728e88256b8263aad1228928103bb8e36b1638d56ea9665b5ce2ef3a8123471`。
- XML：`work/cmtest/neutral_cm29_v205.xml`（CM 2.9，L1 0/1229/3079，L2 全 0，target 1）。
- 命令：

```bash
cm_offline -m work/cmtest/neutral_cm29_v205.xml inputs/cases.tif out/cases_out.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
  --targ 1 --disable-gpu
```

全部复现：`bash scripts/run_all.sh`。

## 2. GDB 捕获方法

JIT 模块基址 `0x7ffff7787000`（A 入口），B 入口 `0x7ffff7788270`（64×64 与 1920×1080 的入口地址相同）。已 dump 64×64 JIT 到 `data/jit64.bin` 并反汇编 `data/jit64.intel.dis`：A 的循环体（`0x7500` 起）与旧 1920 版 `funcA.intel.dis` 逐字节一致，仅入口处按宽度特化的偏移计算不同（64 版无 `imul r9,0x780`）；本文所有 `0x7xxx` 断点地址均以 64×64 的 `jit64.intel.dis` 为准。堆/输入 buffer 地址每次运行会变（ASLR），因此在 A 入口当次运行内读取 `%rdx` 参数结构取输入/输出指针，不写死堆地址。

- **A 输出（pre-tone IPT）**：`gdb/capture_a.gdb`。在 A 入口（`rsi=0`）读 `%rdx` 取 `+0x30` 输出指针、`+0x50` 平面步长、`+0x40` 宽度；在 B 入口（`rsi=0`）从 A 的输出指针读 3 个平面第 0 行（64 个 float）。实测 `A +0x30 == B +0x10`、`B +0x58/+0x5c = 4096/8192 = n,2n`（64×64 下 A 的平面步长也是 4096），B 读到的平面与 A 写出的完全一致 → 确认读到的是 **A 的 pre-tone IPT**，不是 B 的 post-tone 输出。日志 `logs/capture_a.log`，数据 `data/a_row0_planes.npy`。
- **LUT2/非线性追踪**：`gdb/trace_corr.gdb`（断点 `0x7ffff7787d30`、`0x7ffff7787d99`、`0x7ffff77881e3`）、`gdb/trace_m.gdb`（`0x7ffff7788199`、`0x7ffff77881e3`）、`gdb/trace_nl.gdb`（`0x7ffff77876e0`、`0x7ffff77881e3`）。在循环内 rdi 会被临时改写（`movabs rdi,0x7ffff7785030`），因此用 `[rsp+0x58]`（循环入口保存的像素指针）过滤 row 0，而不是 `rdi`。
- **矩阵常数**：`gdb/dump_mats.gdb`，在 A 入口读 `%rdx+0x18/+0x20/+0x28` 的 9 个 float32 → `data/mats.json`。
- 断点注意（本次环境）：在 `0x7d29`/`0x7d92`（`vcmpeqss`）处设硬件断点会触发 SIGILL；改在紧随其后的 `0x7d30`/`0x7d99` 观测即可。软件断点在 JIT 代码上未命中（仅硬件断点有效）。

## 3. 捕获 case 表（节选；完整 64 行见 `results_p0_3a.json` 的 `per_case`）

模型值 = `input_exact.py` 输出，与下表捕获值逐位相同（残差全 0，故不另列模型列）。

| # | 类别 | RGB16 | 捕获 I | 捕获 P | 捕获 T |
|---|------|-------|--------|--------|--------|
| 0 | neutral_ramp | (0, 0, 0) | 7.30955946e-07 | -1.4031262e-13 | 4.51369627e-15 |
| 1 | neutral_ramp | (100, 100, 100) | 0.00152590219 | -1.90794158e-10 | -1.00096598e-11 |
| 2 | neutral_ramp | (1000, 1000, 1000) | 0.0152590228 | -7.18672455e-09 | -3.35442785e-11 |
| 3 | neutral_ramp | (6000, 6000, 6000) | 0.0915541425 | -8.35612468e-09 | 3.32457262e-09 |
| 4 | neutral_ramp | (10000, 10000, 10000) | 0.152590215 | -2.71173803e-08 | -2.26566499e-09 |
| 5 | neutral_ramp | (20000, 20000, 20000) | 0.30518043 | -5.42347607e-08 | -4.53132998e-09 |
| 6 | neutral_ramp | (30000, 30000, 30000) | 0.457770675 | -1.96173744e-09 | 8.63822436e-09 |
| 7 | neutral_ramp | (40000, 40000, 40000) | 0.610360861 | -1.08469521e-07 | -9.06265996e-09 |
| 8 | neutral_ramp | (50000, 50000, 50000) | 0.762951076 | -1.35586902e-07 | -1.52454049e-10 |
| 9 | neutral_ramp | (60000, 60000, 60000) | 0.915541351 | -3.92347488e-09 | 1.72764487e-08 |
| 10 | neutral_ramp | (65535, 65535, 65535) | 0.999999523 | -2.44399047e-07 | -8.73674821e-09 |
| 11 | near_black | (1, 1, 1) | 1.52590237e-05 | -4.33316013e-12 | 5.95014923e-13 |
| 12 | near_black | (2, 2, 2) | 3.05180474e-05 | -8.66632027e-12 | 1.19002985e-12 |
| 13 | near_black | (4, 4, 4) | 6.10360948e-05 | -1.73326405e-11 | 2.38005969e-12 |
| 17 | near_black | (64, 64, 64) | 0.000976577518 | -2.77322248e-10 | 3.80809551e-11 |
| 18 | near_black | (128, 128, 128) | 0.00195315504 | -5.54644497e-10 | 7.61619101e-11 |
| 19 | near_black | (256, 256, 256) | 0.00390631007 | -1.10928899e-09 | 1.5232382e-10 |
| 20 | near_black | (512, 512, 512) | 0.00781262014 | -2.21857799e-09 | 3.0464764e-10 |
| 21 | near_black | (1024, 1024, 1024) | 0.0156252403 | -4.43715598e-09 | 6.09295281e-10 |
| 22 | color | (30000, 10000, 5000) | 0.291001976 | 0.266465396 | 0.323897809 |
| 23 | color | (20000, 15000, 25000) | 0.294123948 | 0.0754322633 | -0.12247555 |
| 26 | color | (10000, 10000, 40000) | 0.378918499 | -0.304320604 | -0.352520406 |
| 38 | extreme | (65535, 0, 0) | 0.686989784 | 0.165181637 | 1.02288306 |
| 40 | extreme | (0, 0, 65535) | 0.729108095 | -0.468458444 | -0.41873312 |
| 41 | extreme | (65535, 65535, 0) | 0.916679621 | -0.125297442 | 0.453255326 |
| 47 | random | (24916, 11230, 60505) | 0.657207429 | -0.414305329 | -0.408861101 |
| 63 | random | (64079, 26439, 28767) | 0.757490337 | 0.339926183 | 0.48811385 |

其他关键观测（`[官方实测]`）：
- 中性 code 6000：捕获 I = **0.0915541425**（= 旧 tone 报告值），模型同值；捕获 z = 85.22858，而旧模型 LUT1 直接结果 z0 = 85.2304。tone 报告猜测“LUT1 索引低 ~0.004”——实际是 **LUT1 直接 vs LUT2 反演** 的差别，索引 j=85 本身正确。
- (30000,10000,5000)：捕获 (I,P,T) = (0.291001976, 0.266465396, 0.323897809)；旧报告值 (0.29100198, 0.2664654, 0.32389781) 一致。
- (20000,15000,25000)：捕获 (0.294123948, 0.0754322633, -0.12247555)；旧报告值一致。
- 白色 (65535,65535,65535)：捕获 I = 0.999999523（不是 1.0）；LMS 被 clamp 到 10000，LUT2 区间 [930,931]，z = 930.9086。

## 4. 残差与归因

对 64 个 case 比较 4 个变体（`scripts/attribution.py`，`results_p0_3a.json:residual_attribution`），max\|Δ\|：

| 变体 | max\|ΔI\| | max\|ΔP\| | max\|ΔT\| |
|---|---|---|---|
| LUT1 直接 + 6 位小数矩阵常数（旧 tone 模型思路） | 1.605e-3 | 3.107e-4 | 5.527e-5 |
| LUT1 直接 + 精确常数 | 1.605e-3 | 3.109e-4 | 5.544e-5 |
| LUT2 反演 + 6 位小数常数 | 2.38e-7 | 9.06e-6 | 1.43e-6 |
| **LUT2 反演 + 精确常数（本模型）** | **0** | **0** | **0** |

- **LUT1 直接**是主因：LUT1 在 `ln(1+8c)` 域线性插值，近黑处很粗（如 code 256：z0(LUT1)=2.142 vs JIT z(LUT2 反演)=3.636，差 1.49），导致 I 误差最大 1.6e-3。旧 tone 报告只在 code 6000 和两个彩色 patch 上验证，未覆盖近黑，故没暴露。
- **矩阵常数取整**是次因：旧模块用 `0.028073/0.059302/-0.080806/0.045701` 等 6 位小数；JIT 实际是 float32 `0.028072692/0.059301715/-0.080805585/0.045700774`。在 B≈10000 时仅 `0.059302` 与 `0.059301715` 之差就造成 Y≈0.003 nits，经矩阵/反演放大为 P≈9e-6。
- **M 通道不融合**：JIT 的 `M = fma(Y, M_Y, (X*M_X) + (Z*M_Z))`，两个乘积分别舍入后再相加；旧模型写成 `fma(M_X, X, M_Z*Z)`（融合），会差 1 ULP。这是 0 差所需的最后一个细节。
- `fast_ln`、LUT1 索引、区间选择在 64×3 个通道上均与 JIT 逐位一致（见 §5 验证），不是残差来源。

## 5. LUT2 角色（重点）——`[官方实测]`

**LUT2 的身份**：`data/lut2.npy`（从 A 参数 `+0x10` dump，1025 项有效 0..1024）满足
`LUT2[i] = PQ_EOTF(i*1.1/1024)`（与 ST.2084 最大相对误差 3.2e-7）。LUT0 是同一张表的 932 项版本；LUT1 是 `930.909*PQ_OETF((exp(i/83.4796219)-1)/8)` 的 944 项版本。

**反汇编 + 动态证据**（`funcA` / `data/jit64.intel.dis`）：
- `0x7ffff77878b8`：`mov r8,[rsp]`（LUT2 指针）；`0x78bc/0x78d9` 读 `LUT2[j+1]/LUT2[j]`，索引由 `j = trunc(z0)`（z0=LUT1 插值）并 clamp 到 0..1024。
- `0x78e8/0x793b`：比较 `c <= LUT2[j]`、`c > LUT2[j+1]`，据此选 `idx = j-1 / j / j+1`。
- `0x7d29..0x7d6c`（S）、`0x7d92..0x7e1e`（L）、`0x8199..0x81cd`（M）：`frac = (c - L2[idx]) / (L2[idx+1] - L2[idx])`，`z = float(idx) + frac`，clamp 到 [0,1024]；当区间无效（如 c=0 时 idx=-1）回退 `z = z0`。
- 最终 IPT 矩阵（`0x81e3..0x8233`）使用的是上述 **z**（不是 z0）。

**GDB 实测**（`data/trace_corr.json`、`data/trace_m.json`、`data/trace_nl.json`；验证脚本 `scripts/verify_trace.py`）：
- 在三个修正点读到 `c`、`LUT2` 区间值、整数 idx；在 `0x81e3` 读到最终 z（xmm0=S, xmm1=L, xmm2=M）。
- 对 64×3 = 192 个通道：`max|z_trace - z_model| = 0.0`、`max|bracket_trace - bracket_model| = 0.0`、`max|clamped_c - model| = 0.0`、最终 idx 0 处不一致。
- 三个分支均被覆盖：`idx=j` 179 次、`idx=j-1` 4 次、`idx=j+1` 9 次（`results_p0_3a.json:lut2_bracket_branch_counts`）。
- 例：case 40 (0,0,65535) 的 L 通道：c=238.206894，L2 区间 (237.752182, 240.190216) = (LUT2[556], LUT2[557])，idx=556，z=556.186523；模型同值。

**判定**：
- “A 读取 LUT2” → **confirmed**。
- “LUT2 是辅助/细化路径，最终 IPT 使用 LUT1 结果” → **refuted**；LUT2 是 z 的最终来源，LUT1 只提供整数区间 j（及无效区间回退 z0）。
- “pre-tone 残差来自 LUT1 索引/辅助路径” → **refuted**（见 §4；索引正确，是公式用错）。

## 6. 最佳精确模型（`input_exact.py`）

逐像素（全 float32，`fma(a,b,c)` = 单次舍入的 `a*b+c`）：

```
v = code/65535;  idx = v*930.909058
if v>1.1: idx=1024;  if v<=7.3095589e-7: idx=0
i=trunc(idx);  R,G,B = LUT0[i] + frac*(LUT0[i+1]-LUT0[i])          # nits
Z = fma(1.060985088, B, 0.028072692*G)
X = fma(0.168880969, B, fma(0.636958063, R, 0.144616902*G))
Y = fma(0.059301715, B, fma(0.677998066, G, 0.262700200*R))
L = fma(0.707593143, Y, fma(0.400238216, X, -0.080805585*Z))
M = fma(1.165315628, Y, (X*(-0.226298109)) + (Z*0.045700774))       # 不融合！
S = 0.918224931*Z
c = clamp(LMS, 0, 10000);  x = fma(8,c,1);  u = fast_ln(x)*83.4796219
z0 = LUT1 插值(u)                      # LUT1 944 项，i clamp 0..942
j = trunc(z0);  a=LUT2[j]; b=LUT2[j+1]
c<=a -> idx=j-1, lo=L2[j-1], hi=a
c>b  -> idx=j+1, lo=b, hi=L2[j+2]
else -> idx=j,   lo=a, hi=b
if idx<0 or idx>=1024: z=z0            # 仅 c==0 命中
else: z = idx + (c-lo)/(hi-lo);  z=clamp(z,0,1024)
s = 0.00107421877                      # = 1/930.909
I = fma(0.4s,  zM, fma(0.4s,  zL, (0.2s)*zS))
P = fma(-4.851s,zM, fma(4.455s,zL, (0.396s)*zS))
T = fma(0.3572s,zM, fma(0.8056s,zL, (-1.1628s)*zS))
```

`data/mats.json` 保存了矩阵的精确 float32 位模式；`input_exact.py` 直接读取。`fast_ln` 沿用 tone 报告的多项式（`0x7736..0x7764`），未逐指令重新 dump，但在 64×3 个通道上其产物（LUT1 索引 j、z）与 JIT 逐位一致。

## 7. 端到端（可选，已完成）

用 `input_exact`（A）+ tone 模块的 fast-math tone map 得到 If + `work/reverse_lut/cm_offline_lut.py` 的已验证 LUT/P/T 阶段（`post_tone_pt(i_post=If)` + `sample_rgb_u16`），与 cm_offline 输出 `out/cases_out.tif` 的 64 个 case 比较：

- **64/64 case RGB16 0 LSB**（`scripts/e2e_check2.py`，`results_p0_3a.json:end_to_end`）。
- 高饱和 case 38 (65535,0,0)、59 (57043,31643,3941) 的 P/T 超出 LUT 域，仍为 0 LSB；说明已验证 LUT 模块的域外 P/T 缩放正确。
- 注意：tone 模块自带的 `lut_sample` 对域外 P/T 的缩放（`0.254036/max`）是错的（映射到域中点 16，而非边界 32），用它会在上述 2 个 case 上产生 5k–30k LSB 误差（`scripts/e2e_check_tonemodule_B.py`，62/64 为 0）。端到端必须用 `work/reverse_lut` 的已验证实现。

## 8. 未确认项

1. `c==0` 回退的精确分支条件：实测 c=0 时返回 z0=LUT1[0]=6.8045e-4；模型用 `idx<0 -> z0` 复现。JIT 里也可能是“fast_ln 输入 x<=1”之类的条件（两者在本数据上等价）；未用其他 c≈0 的边界向量区分。`[尚未确认]`
2. LUT1 的 JIT 索引 clamp 是 1023，但表仅 944 项有效；c≤10000 时 u≤942.5 → i≤942，i+1≤943，clamp 不会被触发。模型 clamp 942。`[源码推导]`+`[官方实测]`
3. `fast_ln` 多项式未独立 dump 每个中间寄存器；由最终 j/z 逐位一致间接确认（64×3）。`[官方实测]`（间接）
4. 仅测了 neutral XML / target 1；kernel A 位于 tone map 之前，按设计应与 L2 trim 无关，但未重跑 L2 变体验证。`[实验假设]`
5. 2-lane（L/S）与 scalar（M）的寄存器调度未完全静态解码；模型通过“精确常数 + M 不融合”复现，0 差本身是实测证据。`[官方实测]`
6. 其他 target/其他 JIT 模块变体（tone 报告 §6.6 的 4 个模块）未涉及。`[尚未确认]`

## 9. 可复现材料清单

| 路径 | 说明 |
|---|---|
| `input_exact.py` | 最佳精确模型（RGB16 → pre-tone IPT），`python3 input_exact.py` 自检 64 case 0 差 |
| `results_p0_3a.json` | 机器可读结果（per-case 捕获/模型/残差、归因、LUT2 证据、端到端、判定） |
| `inputs/cases.tif`, `inputs/cases.json` | 64×64 测试图与 case 清单（sha256 见 JSON） |
| `out/cases_out.tif` | cm_offline 对 `cases.tif` 的输出（端到端参考） |
| `gdb/capture_a.gdb` | A 输出捕获（A 入口取指针，B 入口读 A 输出） |
| `gdb/trace_corr.gdb`, `gdb/trace_m.gdb`, `gdb/trace_nl.gdb` | LUT2/非线性/矩阵寄存器追踪 |
| `gdb/dump_mats.gdb`, `gdb/dump_jit64.gdb` | 矩阵常数与 64×64 JIT dump |
| `logs/*.log` | 上述 GDB/运行日志（含地址、指针、值） |
| `data/a_row0_planes.npy` | 捕获的 64 case pre-tone IPT（3×64 float32） |
| `data/a_full_planes.npy`, `data/b_row0_planes.npy` | A 全 buffer / B 视角行 0（布局核对） |
| `data/trace_corr.json`, `data/trace_m.json`, `data/trace_nl.json` | GDB 寄存器追踪原始数据 |
| `data/mats.json`, `data/mats_f32.json` | A 的精确 float32 矩阵（列主序/行主序） |
| `data/lut0.npy`, `data/lut1.npy`, `data/lut2.npy` | 捕获的 932 / 944 / 1025 项表 |
| `data/jit64.bin`, `data/jit64.intel.dis` | 64×64 JIT 代码与反汇编 |
| `scripts/gen_input.py` | 生成测试图 |
| `scripts/verify_trace.py` | 模型 vs GDB trace（c/区间/idx/z）逐位校验 |
| `scripts/attribution.py` | 残差归因（LUT1/LUT2 × 常数取整） |
| `scripts/e2e_check2.py` | 端到端（已验证 LUT 阶段） |
| `scripts/e2e_check_tonemodule_B.py` | 负对照：tone 模块 B 阶段域外 P/T 缩放错误 |
| `scripts/make_results.py` | 生成 `results_p0_3a.json` |
| `scripts/run_all.sh` | 一键复现（捕获 + 校验 + 结果） |

`SHA256SUMS` 列出全部材料哈希（含本报告与 `results_p0_3a.json`）。未修改 `DVTrim/src`、`DVTrim.py`、构建文件，未 commit/push；仅在本目录写入。
