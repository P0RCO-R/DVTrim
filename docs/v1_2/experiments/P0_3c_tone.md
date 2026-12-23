> **独立复核结果（2026-12-23）**：6 条结论在声明范围内 **confirmed**；全部 1080 行直接 `If` 0 ULP（奇数行由第二条 tone 链 `0x7ffff778a982` 处理，已捕获）；新 ramp 0/1080、新 L2（lift+gamma=0.25、gain=0.25）0 LSB。**新增发现**：tone base curve 在 `fast_ln` 前对 `I_adj` 做 `clamp(I_adj,0,1)`；本报告的 `tone_exact.py` 缺该 clamp，高饱和 `field_6` 颜色 `(65535,65535,0)/(0,65535,65535)` 会 2/16 坏、maxdiff=155；主参考 `cm_offline_tone_exact.py` 已加 clamp（chroma gain 仍用未 clamp 的 I_adj），`test_e2e.py` 新增 satcolors+field_6 回归，当前 0 LSB。详见 [P0_3c_review.md](P0_3c_review.md)。
>
> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_3c_tone/REPORT_p0_3c.md`。`tone_exact.py`、结果、脚本、GDB、日志、非 TIFF 数据已提交在 `experiments/v1_2/p0_3c/`；大 TIFF（常量图/输出）留在工作目录，未提交（sha256 见 `SHA256SUMS`）。
>
> 结论标签：`[官方实测]` = cm_offline/GDB 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-3c：kernel B tone curve 精确闭合（base rational + L2 trim 的 JIT fast cbrt/pow 与 c1/c2/c3 求解精度）

**结论一句话**：剩余 1 LSB 的根因是 **kernel-B tone 链的 JIT fast-math 实现**（`fast_pow(I_adj,sor)`、float32 FMA 的 rational、`fast_cbrt`、以及 **即使 `power==1` 也执行 `fast_pow(y,power)`**），不是 `c1/c2/c3/sor` 的求解/float32 舍入，也不是 LUT/P/T/量化。`tone_exact.py` 在 540 个偶数行 + 10 个 ramp code（含全部 7 个失败行）上与 GDB 捕获的 `I_adj / fast_ln / x / rational / ln / cbrt / z / y / If` **全部 0 ULP**；端到端 neutral ramp 1080 行、16 patches × 4 变体、satcolors、lift/gain/gamma/lift_gamma 全部 **0 LSB**。

- 证据标签：`[官方实测]` = cm_offline 实际运行/GDB；`[源码推导]` = JIT 反汇编/常量池；`[实验假设]` = 未完全确认；`[尚未确认]` = 证据不足。
- 写范围：仅 `work/v1_2/p0_3c_tone/`；未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、`cm_offline_reverse/python/*`，未 commit/push。

---

## 1. 环境、输入与命令

| 项 | 值 |
|---|---|
| cm_offline | `extracted/cm_offline` 6.0.0-alpha1（3f9c4cea89ff043b8f4385ea7031c6bf645bc8da），sha256 `9d77554a…a437` |
| GPU | `GPU: none`（`CUDA_VISIBLE_DEVICES=""` + `--disable-gpu`；`nvidia-smi` 因驱动不可用失败，日志确认 CPU 路径） |
| Python / numpy | 3.14.10 / 2.5.5 |
| GDB | GNU gdb (Fedora Linux) 18.1-1.fc44 |
| JIT 基址 | `0x7ffff7787000`；kernel B 入口 `0x7ffff7788270`（与 P0-3b 一致） |
| 输入 | `work/cmtest/vramp.tif`（16-bit RGB，1920×1080，row r = 60·r），sha256 `1a6c1697…c525` |
| 参考输出 | `work/cmtest/vramp_rgb.tif`，sha256 `4258ef33…9ed2`；本次重跑 `out/rampout.tif` 与之逐字节相同 |
| XML | `work/cmtest/neutral_cm29_v205.xml`，sha256 `e342c23b…ac32`；L2 用 `work/reverse_tone/t3/t4/t5.xml`、`work/cmtest/t_lift_gamma.xml` |
| 输入/输出命名 | 纯字母（数字会被 cm_offline 当作帧号模板，例如 `const2700.tif` 会触发 frame-range 错误） |

主命令（neutral ramp）：
```bash
CUDA_VISIBLE_DEVICES="" /mnt/data/DV/extracted/cm_offline \
  -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml \
  /mnt/data/DV/work/cmtest/vramp.tif out/rampout.tif \
  --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" \
  --targ 1 --disable-gpu
```
日志检查：`Content Mapping Algorithm: CM 2.9`、`Target: 1`、`GPU: none`、`Wrote frame`，无 ERROR/FAIL。`out/rampout.tif` 与 `vramp_rgb.tif` 逐字节一致（`[官方实测]`）。

---

## 2. 失败行（复现）

用 `test_e2e.py` 的旧 tone 实现（`cm29_tone.py`：IEEE double `pow/cbrt`；`power==1` 时 `np.power(q,1.0)=q`，等价于跳过 power）复现 7/1080 行差 1 LSB；另用 P0-3b 的 tone 实现（`work/reverse_tone/cm_offline_tone.py: tone_map`）复现 3/1080 行。全部失败行（union）如下（`[官方实测]`）：

| row | code | 实际 RGB16 | 旧 `cm29_tone` | 旧 `reverse_tone` | 精确模型 | 精确模型 If vs JIT |
|---:|---:|---|---|---|---|---|
| 45 | 2700 | 924,924,924 | 925,925,925 | 925,925,925 | **924,924,924** | 0 ULP |
| 506 | 30360 | 37858,37859,37859 | 37858,37859,37858 | 37858,37859,37859 | **37858,37859,37859** | 0 ULP |
| 543 | 32580 | 41784,41785,41785 | 41785,41785,41785 | 41784,41785,41785 | **41784,41785,41785** | 0 ULP |
| 584 | 35040 | 46011,46011,46011 | 46010,46011,46011 | 46010,46011,46011 | **46011,46011,46011** | 0 ULP |
| 663 | 39780 | 53553,53554,53554 | 53554,53554,53554 | 53554,53554,53554 | **53553,53554,53554** | 0 ULP |
| 685 | 41100 | 55480,55480,55480 | 55480,55481,55480 | 55480,55480,55480 | **55480,55480,55480** | 0 ULP |
| 802 | 48120 | 64318,64319,64319 | 64318,64318,64318 | 64318,64319,64319 | **64318,64319,64319** | 0 ULP |

失败行只在极少数 LUT 输出舍入边界上出现：`If` 的差仅约 `1e-8…6e-8`，但足以让 `trunc(v·65535+0.5)` 跨过 0.5。

---

## 3. GDB 捕获方法与中间量

### 3.1 方法
- 先 `watch *(unsigned long long*)0x7ffff7787000` 等 JIT 模块写入；在 B 入口 `0x7ffff7788270` 下硬件断点；代码就绪后下软件断点（在入口 stop 里创建，避免被 JIT 覆盖）。
- 捕获点（`[源码推导]` + `[官方实测]`）：
  - `0x8a9f`：`I_adj = fma(chromaWeight, sqrt(P²+T²), I)`（`ymm0`），并读 `[rsp+0xa0]/[rsp+0x120]` 的 P/T；
  - `0x8b3f`：log range-reduction 的 `t`、常量指针 `rsi/rdi/r14/r13`；
  - `0x8c3e`：`fast_ln(I_adj)` 与 `sor`；
  - `0x8de8`：`x = I_adj^sor`、`c1/c2/c3/power`；
  - `0x8e00`：`rational = fma(c2,x,c1)/fma(c3,x,1)`；
  - `0x8f32`：`ln(rational)`、`1/(3ln2)`、`ln2`；
  - `0x9004`：`cbrt`；
  - `0x907b/0x9089/0x90a3`：`z`、`y=fma(z,slope,offset)`、`y=max(y,0)`；
  - `0x9130`：`ln(y)` 与 `power`（注意该断点在 `vmulps ymm4, ymm4, power` 之前，读到的是 `ln(y)`）；
  - `0x91f7`：`If`（未裁剪）；`0x927c/0x9285`：`P_gain/T_gain`；`0x92dc`：最终 `scale`；`0x92e4`：`P_scaled/T_scaled`。
- B 的循环按 **128 像素宽 × 最多 64 行的 tile** 处理（入口 `rcx=16` 个 8-pixel chunk；`[rsp+0x78]` 是 tile 内偏移；由 prologue/探针推导），且多线程调度。对 ramp 失败行使用 **全图同一 code 的常量输入**（如 `data/ca.tif`=2700），任意 lane/行同值，首个命中即可代表该 code；实测该常量图的输出与该 ramp 行一致（如 2700→924）。（`[官方实测]`）
- 另对颜色/L2 用常量图捕获：`(40000,10000,10000)`、`(65535,0,0)`、`(30000,30000,30000)`，覆盖 `field_6`（chromaWeight=0.2）、`field_7`（edgeWeight=1.2）、`t5.xml`（power=0.8333333）、`t_lift_gamma.xml`（slope=0.8, offset=0.2, power=0.8333333）。

### 3.2 中间量对比（code 2700 / row 45；`[官方实测]` vs `tone_exact.py`）

| 量 | JIT 捕获 | 精确模型 | ULP |
|---|---:|---:|---:|
| `I_adj` | 0.04119936004281044 | 0.04119936004281044 | 0 |
| `fast_ln(I_adj)` | -3.1893327236175537 | -3.1893327236175537 | 0 |
| `x=I_adj^sor` | 2.8043778002029285e-05 | 2.8043778002029285e-05 | 0 |
| `rational` | 3.180054045515135e-05 | 3.180054045515135e-05 | 0 |
| `ln(rational)` | -10.356026649475098 | -10.356026649475098 | 0 |
| `cbrt` | 0.03168192133307457 | 0.03168192133307457 | 0 |
| `z` | 0.03168192133307457 | 0.03168192133307457 | 0 |
| `y` | 0.03168192133307457 | 0.03168192133307457 | 0 |
| `ln(y)` | -3.4520092010498047 | -3.4520092010498047 | 0 |
| `If` | 0.03168191760778427 | 0.03168191760778427 | 0 |

code 35040 / row 584（`power=1` 仍执行 `fast_pow` 的关键例）：

| 量 | JIT 捕获 | 精确模型 | ULP |
|---|---:|---:|---:|
| `I_adj` | 0.5346761345863342 | 0.5346761345863342 | 0 |
| `fast_ln` | -0.6260940432548523 | -0.6260940432548523 | 0 |
| `x` | 0.12775275111198425 | 0.12775275111198425 | 0 |
| `rational` | 0.07790090888738632 | 0.07790090888738632 | 0 |
| `cbrt` | 0.42708486318588257 | 0.42708486318588257 | 0 |
| `y` | 0.42708486318588257 | 0.42708486318588257 | 0 |
| `If` | 0.42708489298820496 | 0.42708489298820496 | 0 |

全部 10 个 ramp code（2700, 30360, 32580, 35040, 39780, 41100, 48120, 6000, 30000, 50000）的上述所有量均为 **0 ULP**（`data/cap_compare.json`）。其中 `I_adj` 0 ULP（中性 `chromaWeight=0` 时 `I_adj=I`）同时验证了 `cm_offline_input_exact` 在这些行的 pre-tone I 与 JIT 一致。

另外，用 `--threads 1` 对 ramp 做了**全部偶数行（540 行）的直接 `If` 捕获**：每行在 15 个列 tile 上各出现一次（另有第二遍 8100 个相同实例），跨 tile 一致、无缺行，与精确模型 **540/540 行 0 ULP**（`data/ramp_JIT_If_compare.json`）。奇数行不由 `0x7ffff7788270` 这个 B 实例处理（推测走另一 JIT 模块/通道），未直接抓 `If`，由端到端 0 LSB 覆盖。6 个颜色/L2 case 的 `I_adj, P, T, fast_ln, x, rational, ln, cbrt, z, y, If, P_gain, T_gain, gain*edge, final_scale, P_scaled, T_scaled, c1, c2, c3, power` 也全部 **0 ULP**（`data/color_compare.json`）。

### 3.3 CM29Params `c1/c2/c3/sor` 与 JIT 对比

`[官方实测]` B 入口/栈上的值与 `CM29Params.from_l1_l2` 的 float32 位模式完全一致：

| 参数 | JIT 捕获 | CM29Params | 位模式 |
|---|---:|---:|---|
| `sor` | 3.2865004539489746 | 3.2865004539489746 | `0x40525606` |
| `c1` | 3.426832563491189e-06 | 3.426832563491189e-06 | `0x3665f889` |
| `c2` | 1.0119290351867676 | 1.0119290351867676 | `0x3f8186e4` |
| `c3` | 5.1626763343811035 | 5.1626763343811035 | `0x40a534a5` |

结论：**c1/c2/c3/sor 的 double 求解 + float32 舍入在本 XML 上就是 JIT 的精确值**；1 LSB 不是它们造成的。（其他 L1/target 未重推，见 §7。）

---

## 4. kernel-B fast math 的精确实现（`[源码推导]` + `[官方实测]`）

### 4.1 `fast_ln`
range reduction：`mant=bits&0x7fffff; edx=((mant>>22)^0x7f); y=(edx<<23)|mant; t=y-1; E=(bits>>23)-edx`，`y∈[0.75,1.5)`。

```
P1 = 1 + 0.333334356 t² + 0.199806675 t⁴ + 0.149719939 t⁶ + 0.0511197634 t⁸
P2 = -0.500001073 - 0.249912113 t² - 0.16862005 t⁴ - 0.117939234 t⁶
ln = E·ln2 + t·P1 + t²·P2
```
注意 **P2 的 t⁶ 系数是 -0.117939234**。B 的 fast_ln 常量块（`0x5084…0x50a4`）与 `cm_offline_input_exact.py` 中已验证的 kernel-A fast_ln 系数一致（P2 的 t⁶ 为 -0.117939234）；这是从 B 的反汇编/常量池/GDB 独立核对的结果（不是直接复用 A 的系数），10 个 code 的 `fast_ln` 均 0 ULP。常量池：`0x5084=0.0511197634, 0x5088=0.149719939, 0x508c=0.199806675, 0x5090=0.333334356, 0x5094=0.117939234, 0x5098=-0.16862005, 0x509c=-0.249912113, 0x50a0=-0.500001073, 0x50a4=ln2`。代码用 FMA 链（`0x8b5e…0x8c33`）：
`P1=fma(0.0511197634,t²,0.149719939); P1=fma(P1,t²,0.199806675); P1=fma(P1,t²,0.333334356); P1=fma(P1,t²,1)`；
`P2=fma(0.117939234,t²,0.16862005); P2=fma(-P2,t²,-0.249912113); P2=fma(P2,t²,-0.500001073)`；
`ln=fma(t,P1,fma(t²,P2,E·ln2))`。

### 4.2 `fast_exp`
`n=floor(y·log2e); r=y−n·ln2`（`fast_pow` 用 `vfnmadd213ps` 单次 FMA；`fast_cbrt` 用 `vfmsub231ps`，`n·ln2` 先单独乘一次）：

```
P_even = 1 + 0.499998987 r² + 0.0416018814 r⁴ + 0.00119156833 r⁶
P_odd  = 1 + 0.166679844 r² + 0.0084898863 r⁴ + 0.000319659332 r⁶
exp = 2^n · (P_even + r·P_odd)
```
`2^n` 由 `((int)n<<23)+0x3f800000` 构造。

### 4.3 `fast_pow` / `fast_cbrt`
- `fast_pow(x,p)`：`ln=fast_ln(x); y=p·ln; n=floor(y·log2e); r=fma(-n,ln2,y); exp=2^n·(P_even+r·P_odd)`。
- `fast_cbrt(x)`：`ln=fast_ln(x); n=floor(ln·0.48089835); r=fma(1/3, ln, -(n·ln2)); exp=2^n·(P_even+r·P_odd)`。
- **`power==1` 时 JIT 仍走 `fast_pow(y,1.0)`**（`0x90a3…0x9130` 无条件执行；`If=exp(1·ln(y))` 与 `y` 可差 1 ULP）。这是旧 `cm_offline_tone.py`/`cm29_tone.py` 与 JIT 的关键差异之一。

### 4.4 rational 与 chroma/P/T
- rational：`num=fma(c2,x,c1); den=fma(c3,x,1.0); rat=num/den`（float32 FMA + 除法，`0x8de8…0x8dfc`）。
- `I_adj=fma(chromaWeight, sqrt(fma(T,T,P·P)), I)`（`0x8a65…0x8a99`）。
- chroma gain：`num=If·(0.5·I_adj+1)`、`den=I_adj·(0.5·If+1)`（JIT 用 FMA 形式：`fma(0.5·I_adj,If,If)`、`fma(0.5·If,I_adj,I_adj)`），`den=max(den,0.000244200259)`，`s=clamp(num/den,0.5,2)·edgeWeight`。
- P/T：`P_gain=s·P`、`T_gain=s·T`；`m=max(|P_gain|,|T_gain|)`；`scale = 62.983181 if m<=0.5080721378326416 else 32/max(m,eps)`；`P_scaled=P_gain·scale`、`T_scaled=T_gain·scale`，再 clamp 到 `[-32,32]`。捕获确认 `[rsp+0xb90]=32.0`、`[rsp+0xbb0]=0.5080721378326416`、`0x5064=62.983181`。

---

## 5. 根因分解（`[官方实测]`）

在 1080 行 ramp 上，用精确输入 + 精确 P/T packing + `cm29_lut`，只把某一级替换成 Python double 数学，统计坏行：

| 变体 | 坏行数 | 坏行 |
|---|---:|---|
| **exact（全部 JIT fast math）** | **0** | — |
| 跳过最终 `fast_pow`（`power==1` 时 `If=y`） | 3 | 584, 663, 802 |
| `x=I_adj^sor` 用 Python double pow | 1 | 45 |
| `cbrt` 用 Python double | 2 | 231, 506 |
| rational 用 double | 1 | 506 |
| 最终 `If` 用 Python double | 3 | 584, 663, 802 |
| 旧 `cm29_tone.py`（double pow/cbrt，power==1 跳过） | 7 | 45, 506, 543, 584, 663, 685, 802 |

结论：**不是单一一步，而是 fast-math 链各步的 ULP 级差异叠加**；其中最终 `power` 步（JIT 无条件 fast_pow）解释 3 行，`x^sor` 解释 1 行，`cbrt`/rational 解释 1–2 行，其余为组合效应。精确模型 0 坏行。

**P0-3b 的 0 LSB 是哪个 tone 实现？** `[官方实测]` P0-3b 报告明确用 `work/reverse_tone/cm_offline_tone.py: tone_map` + `work/reverse_lut/cm_offline_lut.py`；其 0 LSB 只在 64-case 集合（P0-3b 的 `newcases`、P0-3b review 的 `review_cases`）上验证，**1080 行 ramp 不在这些 64-case 集合内**。用同一 P0-3b pipeline 跑 ramp 仍有 3 行 1 LSB（45, 584, 663）；用主参考 `cm29_tone.py` 跑 ramp 有 7 行。P0-3b 的 0 LSB 结论在其 64-case 范围内成立，但不足以覆盖 ramp 的舍入边界。

**旧 `cm_offline_tone.py` 的两个差异**：
1. `fast_cbrt` 的 `r` 用 `(ln·1/3)` 与 `(n·ln2)` 两次舍入再相减，而 JIT 是 `vfmsub231ps` 单次 FMA；导致 cbrt 在部分点差 1–2 ULP。
2. `tone_map` 在 `power==1` 时跳过 `fast_pow`，而 JIT 无条件执行。
其 `fast_ln`/`fast_exp`/`fast_pow` 本身与 JIT 0 ULP；`REPORT.md` 里写的 `P2=…+0.117939 t⁶` 是**文字笔误**，代码里的 FMA 链实际是负号（正确）。

---

## 6. 端到端验证（`[官方实测]`）

组合：`cm_offline_input_exact.rgb16_to_ipt`（精确 kernel A）+ `tone_exact.tone_ipt`（精确 kernel B）+ `cm29_lut.sample_lut`（已验证 P/T/I 三线性与量化）。

| 用例 | 规模 | bad | maxdiff |
|---|---:|---:|---:|
| neutral ramp | 1080 行 | **0** | 0 |
| patches neutral | 16 | **0** | 0 |
| patches field_6（chroma=0.4） | 16 | **0** | 0 |
| patches field_7（edge=0.4） | 16 | **0** | 0 |
| patches field_3（lift=0.4） | 16 | **0** | 0 |
| satcolors（饱和 clamp） | 16 | **0** | 0 |
| lift=0.4 ramp | 1080 行 | **0** | 0 |
| gain=0.4 ramp | 1080 行 | **0** | 0 |
| gamma=0.4 ramp | 1080 行 | **0** | 0 |
| lift+gamma ramp | 1080 行 | **0** | 0 |
| P0-3b `newcases` neutral | 4096 像素 | **0** | 0 |
| P0-3b `newcases` L2 lift+gamma | 4096 像素 | **0** | 0 |
| P0-3b review `review_cases` neutral | 4096 像素 | **0** | 0 |
| P0-3b review `review_cases` L2 lift+gamma | 4096 像素 | **0** | 0 |

L2 交互：
- `lift=0.4`：`slope=0.8, offset=0.2, power=1`；`y=fma(z,slope,offset)` 后 `max(0)`，再 `fast_pow(y,1.0)`；0 LSB。
- `gain=0.4`：`slope=1.2, offset=0, power=1`；0 LSB。
- `gamma=0.4`：`power=1/1.2=0.8333333134651184`；GDB 捕获 `power` 与 `ln(y)`、`If` 均 0 ULP；0 LSB。
- `lift+gamma`：`slope=0.8, offset=0.2, power=0.8333333134651184`；捕获 `y/If` 与 `P_gain/T_gain/scale/P_scaled/T_scaled` 均 0 ULP；0 LSB。
- `field_6`（chromaWeight=0.2）、`field_7`（edgeWeight=1.2）：颜色捕获的 `I_adj`、`gain*edge`、`P_gain/T_gain`、`P_scaled/T_scaled` 均 0 ULP；端到端 0 LSB。

**关于 `ramp_Ipost.npy`**：`work/reverse_tone/ramp_Ipost.npy` 是前一个 tone 子智能体**由 LUT neutral line 反解**得到的 post-tone I，不是 JIT 的直接 `If` 捕获；因此精确模型（裁剪到 LUT 域后）与它的最大差为 **9.01e-6**（mean 1.64e-6），不可能逐位为 0。直接 GDB 捕获的 540 个偶数行 + 10 个 code 的 `If` 与精确模型 **0 ULP**，且 1080 行端到端 **0 LSB**，这是更强的闭合证据。`[官方实测]` + `[尚未确认]`（见 §7）。

---

## 7. 未确认 / 异常项

1. **`ramp_Ipost.npy` 的 0 差不可得**：该文件是 LUT 反解值而非 JIT 直接捕获；精确 `If`（裁剪后）与它 max 9.01e-6。直接 JIT `If` 已抓全部 540 个偶数行（0 ULP）与 10 个 code（含全部失败行）；**540 个奇数行未直接抓 `If`**（该 B 实例只处理偶数行，奇数行推测走另一 JIT 模块/通道）。若要求全 1080 行直接 `If`，需继续定位奇数行所用模块。`[尚未确认]`（奇数行直接 If）
2. **B 的 tile/线程调度**：B 按 128 像素 × 最多 64 行 tile 处理且多线程；本次用 `--threads 1` + 常量色输入 + `ignore` 采样完成偶数行捕获。端到端 0 LSB 已覆盖全部 1080 行。`[实验假设]`（奇数行模块未定位）
3. **主参考未集成**：`cm_offline_reverse/python/cm29_tone.py` 未修改（写范围限制）；`tone_exact.py` 可直接替换其 `_base_curve_f32`/`tone_ipt` 的 I 路径（并保留 P/T 公式）。`[官方实测]`（本次验证用 `tone_exact.py`）
4. **其他 target/L1**：`c1/c2/c3/sor` 只在当前 neutral/field/lift/gain/gamma XML（同一 L1、同一 target 1）上验证 bit-exact；其他 L1/target 的求解精度未重推。`[尚未确认]`
5. **L2 其他组合**：lift+gain、gain+gamma、非 0.4 值未测；已测 lift/gain/gamma/lift+gamma 0.4。`[尚未确认]`
6. **`P0-3b` 的 64-case 0 LSB 与 ramp 3 行**：P0-3b 的 0 LSB 在其 64-case 范围内成立；其 tone 实现（`cm_offline_tone.py`）在 ramp 上仍有 3 行 1 LSB，原因是 cbrt 的 FMA 顺序和 `power==1` 跳过 pow。不是 P0-3b 的 pre-tone 结论问题。`[官方实测]`

---

## 8. 可复现材料

| 路径 | 内容 |
|---|---|
| `tone_exact.py` | 精确 kernel-B tone map（fast_ln/exp/pow/cbrt、rational、chroma gain、P/T scaling） |
| `scripts/render_exact.py` | exact input + exact tone + `cm29_lut` 渲染器 |
| `scripts/test_all_exact.py` | ramp + 4×16 patches + satcolors + lift/gain/gamma/lift_gamma |
| `scripts/test_newcases.py` / `test_review64.py` | P0-3b 64-case 集合（neutral/L2） |
| `scripts/find_bad.py` | 复现旧 `cm29_tone` 的 7 行失败 |
| `scripts/decompose.py` | fast-math 分步替换的坏行统计 |
| `scripts/parse_caps.py` / `compare_color.py` | GDB 捕获 vs 精确模型的 ULP 对比 |
| `scripts/build_results.py` | 生成 `results_p0_3c.json` |
| `scripts/make_const.py` / `make_consts.py` | 生成常量色输入（纯字母名） |
| `gdb/capture_tone.gdb` / `capture_tone2.gdb` | ramp code / 颜色/L2 的 GDB 捕获脚本 |
| `scripts/run_gdb_caps.sh` / `run_gdb_color.sh` | 批量重跑上述 GDB 捕获（需要 cm_offline 与 gdb） |
| `gdb/capture_ramp_if4.gdb` | `--threads 1` 下捕获全部 540 个偶数行的 JIT `If`（16200 行实例，含两遍） |
| `gdb/capture_ramp_if*.gdb` / `probe_loop.gdb` | 全 ramp If 捕获尝试与 B tile 探针（`if1/2/3` 为多线程尝试） |
| `scripts/compare_ramp_jit_if.py` | 偶数行 JIT `If` 与精确模型 0 ULP 对比 |
| `data/ramp_JIT_If_all.npy` / `_off.npy` / `_byrow.npy` / `_compare.json` | 偶数行 `If` 原始捕获、按行整理与对比结果 |
| `logs/cap_*.txt` / `logs/gdb_*.log` | GDB 原始捕获与日志 |
| `data/cap_compare.json` / `color_compare.json` | 中间量 ULP 结果 |
| `data/test_all_exact.json` / `results_p0_3c.json` | 机器可读结果 |
| `data/ca..cj.tif`、`dcolora/b.tif`、`dneutral.tif` | 常量色输入（GDB 用） |
| `out/rampout.tif`、`out/constaout.tif` | 实际 cm_offline 输出 |
| `SHA256SUMS` | 所有文件校验和 |

重跑 GDB 捕获（示例）：
```bash
# 单 code 中间量（2700）
P03C_INPUT=data/ca.tif P03C_OUTPUT=out/g_ca.tif P03C_CAP=logs/cap_2700.txt \
  gdb -q -batch -x gdb/capture_tone.gdb /mnt/data/DV/extracted/cm_offline
# 全部偶数行 If（--threads 1 在脚本 args 内）
P03C_N=16200 P03C_OUT=data/ramp_JIT_If_all.npy \
  gdb -q -batch -x gdb/capture_ramp_if4.gdb /mnt/data/DV/extracted/cm_offline
```

`results_p0_3c.json` 含失败行表、分解表、验证表、fast-math 公式、P0-3b tone 实现说明与未确认项。

---

## 9. 判定

- **剩余 1 LSB 根因：已确认** —— kernel-B tone 链的 JIT fast-math（`fast_pow(I_adj,sor)`、float32 FMA rational、`fast_cbrt`、无条件 `fast_pow(y,power)`），不是 `c1/c2/c3/sor`，不是 LUT/P/T/量化。
- **tone curve 是否精确闭合：已闭合** —— 540 个偶数行 + 10 个 ramp code（含 7 个失败行）全部中间量 0 ULP；6 个颜色/L2 case 全部中间量 0 ULP；1080 行 neutral ramp 与 lift/gain/gamma/lift+gamma 全部 0 LSB；patches/satcolors/P0-3b 64-case 全部 0 LSB。
- **未确认**：540 个奇数行 JIT `If` 的直接捕获（该 B 实例只处理偶数行；`ramp_Ipost.npy` 为 LUT 反解）；主参考集成；其他 target/L1 与更多 L2 组合。
