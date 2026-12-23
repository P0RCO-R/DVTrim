> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_3c_review/REPORT_p0_3c_review.md`。独立复核用新 ramp（1080 行，含 7 个失败 code 锚点）、全部 1080 行直接 `If` 捕获、新颜色/新 L2（0.25）完成；脚本、GDB、日志、小数据已提交在 `experiments/v1_2/p0_3c_review/`；大 TIFF、`fullif_rampnew.json`、`jit_region.*` 留在工作目录（sha256 见 `SHA256SUMS`）。
>
> 结论标签：`[官方实测]` = cm_offline/GDB 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-3c 独立复核报告：kernel-B tone curve（CM 2.9，target 1）

**一句话**：P0-3c 的 6 条关键结论在其声明范围内均成立（根因、0 ULP、端到端 0 LSB、P0-3b 旧 pipeline 负对照、旧 tone 两个差异）。独立复核额外得到两点 P0-3c 未覆盖的补充：

1. **540 个奇数行的 JIT `If` 可以直接捕获**：同一 JIT 模块内还有第二条 tone 链（`0x7ffff778a982`，`If` 在 `0x7ffff778aeb5`），与偶数行链（`0x7ffff7788a65`，`If` 在 `0x7ffff77891f7`）是同一套 fast-math。**全部 1080 行（含 540 奇数行）直接 `If` 捕获、0 ULP**（每行 240 个 8-pixel chunk，全部一致）。
2. **tone 基曲线在 `fast_ln` 前对 `I_adj` 做 `clamp(I_adj, 0, 1)`**（两条链都有；上限常量 `1.0`、下限 `0.0` 已用 GDB 捕获）；P0-3c 的 `tone_exact.py` **未包含**该 clamp。新增的高饱和 `field_6` 颜色 `(65535,65535,0)`、`(0,65535,65535)` 的 `I_adj=1.010730624 / 1.006435752 > 1`，未加 clamp 的模型 2/16 坏行、`maxdiff=155`；**加 clamp 后中间量 0 ULP、端到端 0 LSB**。P0-3c 已测的 neutral ramp（`I_adj≤0.9999995`）和 `field_6` 颜色（`I_adj≤0.763`）都没越过 1.0，因此未暴露。

- 证据标签：`[官方实测]` = 本次 cm_offline 实际运行 / GDB；`[源码推导]` = JIT 反汇编 / 常量池；`[实验假设]` = 未完全确认；`[尚未确认]` = 证据不足。
- 写范围：仅 `/mnt/data/DV/work/v1_2/p0_3c_review/`；未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建文件、`cm_offline_reverse/python/*`；未 commit/push。

---

## 1. 环境、命令、输入/参考 sha256

| 项 | 值 |
|---|---|
| cm_offline | `extracted/cm_offline` 6.0.0-alpha1（`3f9c4cea89ff043b8f4385ea7031c6bf645bc8da`），sha256 `9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437` |
| GPU | `GPU: none`（`CUDA_VISIBLE_DEVICES=""` + `--disable-gpu`） |
| GDB / Python / numpy | GNU gdb 18.1-1.fc44 / 3.14.10 / 2.5.5 |
| JIT | 模块 `0x7ffff7787000-0x7ffff77a7000`；入口 `0x7ffff7788270`；偶数行链 `0x7ffff7788a65`；奇数行链 `0x7ffff778a982`；第三条链 `0x7ffff779d7c0` 在本次所有 neutral/field_6/L2 输入上 0 命中。GDB 下 ASLR 关闭，基址稳定。 |
| 命令 flags | `--source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1` |
| 日志检查 | 全部 `cm_offline` 运行：`Content Mapping Algorithm: CM 2.9`、`Target: 1`、`GPU: none`、`Wrote frame`，`ERROR/FAIL` 计数 0（仅有无害 `SchedulerCM40` WARN） |
| 参考输入/输出 | `work/cmtest/vramp.tif` sha256 `1a6c1697…c525`；`work/cmtest/vramp_rgb.tif` `4258ef33…9ed2`；`neutral_cm29_v205.xml` `e342c23b…ac32`；`field_6.xml` `bdc16a29…f871` |
| 新输入 | `inputs/rampnew.tif` sha256 `c237c4d5456c1057…`；`inputs/colorsnew.tif` `0f752681afa44bfb…`；全部 22 个输入/XML 的 sha256 见 `inputs/manifest.json` |
| 新 L2 XML | `newliftgamma025.xml`（lift=0.25,gamma=0.25）、`newgain025.xml`（gain=0.25）、`newgamma025.xml`（gamma=0.25）；由 neutral XML 仅替换 `<Trim>` 生成，sha256 见 manifest |

输出文件名注意：cm_offline 会把路径中最后一个数字串当帧号模板；本次所有输入/输出名均为纯字母（如 `caa.tif`、`colfieldx.tif`）。曾因 `cnn_f6` 之类命名触发 frame-range/改名，已避免。

## 2. 新输入

- **新 ramp**：1920×1080，每行常量。基础映射 `code(r) = (r*173 + 7919) & 0xffff`（与 P0-3c 的 `60*r` 不同）；7 个锚点行 `45,506,543,584,663,685,802` 放入 P0-3c 的 7 个失败 code `2700,30360,32580,35040,39780,41100,48120`；锚点相邻行放 `code±1`；首尾行放 `0,1,65535,65534,4095,4096,8191,8192,16383,16384,32767,32768,65533,65532` 边界值。完整映射 `inputs/rampnew_map.json`。
- **16 个新颜色**：`(65535,0,0),(0,65535,0),(0,0,65535),(65535,65535,0),(0,65535,65535),(65535,0,65535),(65535,65535,65535),(0,0,0),(65535,32768,0),(12345,54321,6789),(1000,60000,30000),(60000,1000,60000),(30000,30000,60000),(60000,30000,30000),(20000,45000,10000),(65535,100,100)`，放在 `colorsnew.tif` 第 0..15 行。
- **常量图**（GDB 用，纯字母名）：`caa=2700, cbb=30360, ccc=32580, cdd=35040, cee=39780, cff=41100, cgg=48120, chh=1000, cii=12345, cjj=60000, ckk=(40000,10000,10000), cll=(65535,32768,0), cmm=(1000,60000,30000), cnn=(65535,65535,0), coo=(0,65535,65535)`。

## 3. GDB 捕获方法

- `gdb/capture_both.gdb`：`starti` → watch JIT 模块首字 → 入口 `0x7ffff7788270` 硬件断点 → 设置两链的中间量断点（每个断点首命中后 `enabled=False`，避免长循环反复停；本次观察到：不 disable 时进程出现 SIGSEGV/LLVM abort，disable 后稳定）。
- 偶数行链捕获点：`I_adj` `0x8a9f`(ymm0)、`t` `0x8b3f`(ymm4)、`fast_ln` `0x8c3e`(ymm6)、`x` `0x8de8`(ymm4)、`rational` `0x8e00`(ymm1)、`ln_rat` `0x8f32`(ymm4)、`cbrt` `0x9004`(ymm8)、`z` `0x907b`、`y_raw` `0x9089`、`y_clamped` `0x90a3`、`ln_y` `0x9130`、`If` `0x91f7`(ymm4)、`P_gain/T_gain/scale/P_scaled/T_scaled` `0x927c/0x9285/0x92dc/0x92e4`。
- 奇数行链捕获点（本次新增定位）：`I_adj` `0xa99d`(ymm1)、`fast_ln` `0xaaa5`(ymm6)、`x` `0xab74`(ymm8)、`rational` `0xabf9`(ymm1)、`ln_rat` `0xac97`(ymm6)、`cbrt` `0xad14`(ymm10)、`z` `0xad51`(ymm1)、`y_raw` `0xad64`(ymm1)、`y_clamped` `0xad6c`(ymm6)、`ln_y` `0xae02`(ymm6)、`If` `0xaeb5`(ymm6)。取“产生指令的下一条指令”处读取，保证读到结果值。
- 参数：从栈槽读（`0x8c3e` 的 ymm5=sor；`0x8de8` 的 `[rsp+0x670]=c1, [rsp+0x570]=c2, [rsp+0x380]=c3, [rsp+0x7a0]=power`；`0x92dc` 的 `[rsp+0xb90]=32.0, [rsp+0xbb0]=targetMax`）；两条链的栈槽相同，捕获值一致。
- `gdb/capture_full_if.gdb`：`--threads 1` 下同时捕获 `0x7ffff77891f7`(ymm4，偶数行) 与 `0x7ffff778aeb5`(ymm6，奇数行)，行号由 I 平面指针 `[rsp+0x4e0]`（偶链）/`[rsp+0x160]`（奇链）减去入口 `[rdx+0x10]` 得到。**注意**：`ignore_count` 在本 GDB 下未生效，结果反而记录了全部命中（每链 259200 = 540 行×240 chunk×2 遍），第一遍覆盖全部 1080 行；第二遍使用不同 I 缓冲基址（行号偏移无效），但 129600 个值全部落在第一遍值集合内。

## 4. 中间量与 If 对比（GDB vs `tone_exact.py`）

12 个 case × 28 个量 = 336 个捕获值；**参数（c1/c2/c3/sor/power/targetMax/scale32）全部 0 ULP、0 个不一致**。其中 10 个 `I_adj≤1` 的 case **全部 0 ULP**：

| case | 输入 | XML | I_adj | 捕获点数 | 非 0 ULP（未 clamp） | 非 0 ULP（clamp） |
|---|---|---|---:|---:|---:|---:|
| caa | code 2700（row 45，旧失败） | neutral | 0.041199 | 28 | 0 | 0 |
| cdd | code 35040（row 584，power==1） | neutral | 0.534676 | 28 | 0 | 0 |
| cee | code 39780（row 663，旧失败） | neutral | 0.607004 | 28 | 0 | 0 |
| cgg | code 48120（row 802，旧失败） | neutral | 0.734264 | 28 | 0 | 0 |
| cii | code 12345（新 code） | neutral | 0.188373 | 28 | 0 | 0 |
| ckk | (40000,10000,10000) | neutral | 0.412544 | 28 | 0 | 0 |
| ckk_f6 | (40000,10000,10000) | field_6 | 0.515027 | 28 | 0 | 0 |
| caa_lg | code 2700 | 新 lift+gamma 0.25（power=0.8889） | 0.041199 | 28 | 0 | 0 |
| caa_gain | code 2700 | 新 gain 0.25（power=1） | 0.041199 | 28 | 0 | 0 |
| caa_gamma | code 2700 | 新 gamma 0.25（power=0.8889） | 0.041199 | 28 | 0 | 0 |
| **cnn_f6** | **(65535,65535,0)** | field_6 | **1.010731** | 28 | **23** | **0** |
| **coo_f6** | **(0,65535,65535)** | field_6 | **1.006436** | 28 | **23** | **0** |

- 表内“28 点”= 偶链 16 点 + 奇链 11 点 + `T_scaled` 1 点。`[官方实测]`
- 两条链对同一 code 的 `I_adj/fast_ln/x/rational/ln_rat/cbrt/z/y/If` 完全一致（如 code 2700：两链均 `I_adj=0.04119936004`、`fast_ln=-3.189332724`、`x=2.8043778e-05`、`rational=3.180054046e-05`、`cbrt=0.03168192133`、`If=0.03168191761`）。`[官方实测]`
- 详细逐点值/ULP 见 `data/cap_compare_review.json`。

### 4.1 参数位模式（`[官方实测]` + `[源码推导]`）

| 参数 | 捕获值（float32） | 位模式 | `CM29Params` 位模式 |
|---|---:|---|---|
| sor | 3.2865004539489746 | `0x40525606` | `0x40525606` |
| c1 | 3.426832563491189e-06 | `0x3665f889` | `0x3665f889` |
| c2 | 1.0119290351867676 | `0x3f8186e4` | `0x3f8186e4` |
| c3 | 5.1626763343811035 | `0x40a534a5` | `0x40a534a5` |
| power（neutral） | 1.0 | `0x3f800000` | `0x3f800000` |

与 P0-3c 的位模式一致；两链、12 case 均 0 差异。**方法注记**：P0-3c 的 `capture_tone.gdb` 在 `0x8a9f` 处读 `rdx+0x24..` 作为参数，但该处 `rdx` 已被复用为 I 平面指针（其 `cap_2700.txt` 里这些行全是 `0.041199…`，即 I_adj 值），不是参数结构；其报告表格实际使用的是 `0x8c3e`/`0x8de8` 的寄存器/栈槽。本复核直接使用栈槽，结论不受影响，但该脚本的 param 读取行不应再作为证据。

## 5. 全部 1080 行 If 直接捕获（解决 P0-3c 未确认项 1）

`data/fullif_rampnew.json` / `data/fullif_compare.json`（`[官方实测]`）：

| 链 | 行 | 实例 | 每行 chunk | 不一致行 | 缺失行 | 非 0 ULP | max ULP |
|---|---:|---:|---:|---:|---:|---:|---:|
| 偶链 `0x91f7` | 0,2,…,1078（540） | 129600 | 240 | 0 | 0 | **0** | **0** |
| 奇链 `0xaeb5` | 1,3,…,1079（540） | 129600 | 240 | 0 | 0 | **0** | **0** |

- 并集 **1080/1080 行**；7 个锚点行 `45,506,543,584,663,685,802` 的 `If` 与模型 0 ULP（如 row45/code2700 `If=0.03168191761`；row584/code35040 `If=0.427084893`；row802/code48120 `If=0.5036141276`）。`[官方实测]`
- 14 个边界行（code 0,1,65535,65534,4095,4096,8191,8192,16383,16384,32767,32768,65533,65532）也全部 0 ULP。`[官方实测]`
- 第二遍 129600 个值与第一遍值集合 129600/129600 匹配。`[官方实测]`
- 结论：P0-3c 的“奇数行未直接捕获”是**捕获点选择问题**，不是数据/模型问题；同一模块内第二条链可覆盖奇数行。**P0-3c 未确认项 1 已被本次复核解决**。

## 6. 根因的独立证据

### 6.1 FMA / fast_pow / cbrt 的直接对比（GDB 捕获 vs 各变体，`[官方实测]` + `[源码推导]`）

对 5 个 code，比较“模型（JIT 顺序）”与“Python double / 非 FMA / 跳过 pow”变体对 GDB 捕获值的 ULP：

| code | x: fast_pow vs double pow | rational: FMA vs 先乘后加 | cbrt: FMA r vs 两次舍入 | If: fast_pow(y,1) vs 跳过 pow | y_clamped vs If |
|---|---:|---:|---:|---:|---:|
| 2700 | **0** / 14 | **0** / 0 | **0** / 1 | **0** / 1 | 1 |
| 35040 | **0** / 1 | **0** / 0 | **0** / 0 | **0** / 1 | 1 |
| 39780 | **0** / 1 | **0** / 0 | **0** / 0 | **0** / 1 | 1 |
| 48120 | **0** / 0 | **0** / 0 | **0** / 1 | **0** / 1 | 1 |
| 12345 | **0** / 2 | **0** / 1 | **0** / 1 | **0** / 0 | 0 |

- `x=I_adj^sor` 必须用 fast_pow（double pow 在 4/5 个 code 上差 1–14 ULP）；`rational` 的 FMA 在 code 12345 上与非 FMA 差 1 ULP；`fast_cbrt` 的 `r=fma(1/3,ln,-(n·ln2))` 在 2700/48120/12345 上与两次舍入差 1 ULP；**`power==1` 时 JIT 的 `If` 与 `y` 差 1 ULP**（2700/35040/39780/48120），即无条件 `fast_pow(y,power)`。`[官方实测]`
- 旧 `cm_offline_tone.fast_ln/fast_exp/fast_pow` 与精确模型在 8 个 code 上全部 0 ULP；旧 `fast_cbrt` 在 2700/48120/12345 上差 1 ULP（两次舍入），与 P0-3c 的差异说明一致。`[官方实测]`

### 6.2 新 ramp 上的消融（`[官方实测]`）

用 exact input + exact P/T packing + `cm29_lut`，只把某一级换成 Python double / 跳过；对比 `rnneutral.tif` 实际输出（1080 行）：

| 变体 | 坏行 | 坏行列表 |
|---|---:|---|
| **exact（全部 JIT fast math）** | **0** | — |
| 跳过最终 `fast_pow`（`If=y`） | 4 | 500, 584, 663, 802 |
| `x=I_adj^sor` 用 double pow | 4 | 45, 174, 772, 944 |
| `cbrt` 用 double | 6 | 164, 174, 500, 506, 772, 944 |
| `rational` 用 double | 2 | 506, 613 |
| 最终 `If` 用 double | 4 | 500, 584, 663, 802 |
| 旧主参考模型（全部 double + power==1 跳过） | 12 | 45,164,174,500,506,543,584,663,685,772,802,944 |
| 旧 P0-3b pipeline（见 §8） | 4 | 45, 500, 584, 663 |

- 新 ramp 的坏行集合与 P0-3c 的 7 行不同（不同 code 的 LUT 舍入边界不同），但**根因分解结构完全复现**：exact 0，跳过最终 pow / double 各步均产生 1 LSB 坏行。`[官方实测]`
- 说明：本复核的“旧主参考模型”是按 P0-3c 描述重建（exact input + double pow/rational/cbrt + power==1 跳过），并在 P0-3c 的 vramp 上验证能精确复现其 7 行（见 §8），因此该重建可信。

## 7. 端到端结果（exact input + exact tone + `cm29_lut`，`[官方实测]`）

| 用例 | 规模 | 主参考 `render_rgb16` bad / maxdiff | `tone_exact`+`cm29_lut` bad / maxdiff | 备注 |
|---|---:|---:|---:|---|
| 新 ramp neutral | 1080 行 | **0 / 0** | **0 / 0** | 含 7 锚点+边界 code |
| 新 ramp lift+gamma 0.25 | 1080 行 | **0 / 0** | **0 / 0** | 新 L2 组合 |
| 新 ramp gain 0.25 | 1080 行 | **0 / 0** | **0 / 0** | 新 L2 组合 |
| 16 新颜色 neutral | 16 | **0 / 0** | **0 / 0** | 含极值/高饱和 |
| 16 新颜色 field_6（chromaWeight=0.2） | 16 | **2 / 155** | **2 / 155** | 见 §9 clamp 缺口；加 clamp 后 **0 / 0** |

- 主参考 `cm_offline_ref.render_rgb16` 与 `tone_exact.py` 独立路径逐像素完全一致（`main_vs_te_equal=True`）。`[官方实测]`
- 新 L2 参数：lift+gamma 0.25 → `slope=0.875, offset=0.125, power=0.8888889`；gain 0.25 → `slope=1.125, offset=0, power=1`；由 `CM29Params.from_l1_l2` 得出，并与 GDB 捕获的 `power` 0 ULP。`[官方实测]`
- 未重跑 P0-3c 的 patches×4 / satcolors / P0-3b 64-case 集合；这些集合的 0 LSB 由 P0-3c 报告，本次仅独立复现 ramp 与新增颜色/L2。`[尚未确认]`（未重跑的部分）

## 8. 旧 pipeline 负对照（验证 P0-3c 对 P0-3b 的修正）

- **P0-3b 实际 pipeline**（exact input + `work/reverse_tone/cm_offline_tone.py: tone_map` + `work/reverse_lut/cm_offline_lut.py: post_tone_pt/sample_rgb_u16`，不用 tone 自带 `lut_sample`）：`[官方实测]`
  - P0-3c 的 `vramp`（1080 行，`60*r`）：坏行 **45, 584, 663**（maxdiff 1）——与 P0-3c 报告完全一致。
  - 新 ramp（1080 行）：坏行 **45, 500, 584, 663**（maxdiff 1）。
  - 16 新颜色 neutral：0 坏行；field_6：**3, 4** 坏行、maxdiff 155（与未 clamp 的新模型相同，见 §9）。
- **旧主参考模型**（重建，vramp 验证）：坏行 **45, 506, 543, 584, 663, 685, 802**（7 行，maxdiff 1），与 P0-3c 一致。`[官方实测]`（重建验证）
- 结论：P0-3c 对 P0-3b “0 LSB 只覆盖 64-case、ramp 仍有 3 行”的修正是**正确的**；旧 pipeline 的 3 行来自 cbrt 的两次舍入 + `power==1` 跳过 `fast_pow`，不是 pre-tone 输入问题。`[官方实测]`

## 9. 新发现：`I_adj` 的 `[0,1]` clamp（P0-3c 模型缺口）

**证据（`[官方实测]` + `[源码推导]`）**：

1. 反汇编：偶链 `0x8aa8 vbroadcastss (%rbx),ymm3` → `0x8aad vminps ymm3,ymm0,ymm1` → `0x8ab1 vmaxps ymm10,ymm1,ymm4`，随后进入 `fast_ln` 的 range reduction；奇链同样在 `0xa9a6 vminps ymm21,ymm1,ymm1`、`0xa9b0 vmaxps ymm0,ymm1,ymm6`。GDB 捕获常量：偶链上限 `ymm3=1.0`、下限 `ymm10=0.0`；奇链上限 `ymm21=1.0`、下限 `ymm0=0.0`（`data/cap_clamp.json`）。
2. `(65535,65535,0)` + field_6：捕获 `I_adj=1.010730624`（未 clamp），但 `fast_ln=0.0`、`x=1.0`、`rational=0.1642034203`、`cbrt=0.5475965738`、`If=0.5475965738`；这正对应 `fast_ln(1.0)=0`、`x=1`、`(c1+c2)/(1+c3)` 的 clamp 后结果。`(0,65535,65535)` 同理（`I_adj=1.006435752`）。
3. 端到端：未 clamp 模型 `2/16` 坏行（`[65535,65535,15770]` vs 实际 `[65535,65535,15925]`；`[30339,65535,65535]` vs `[30400,65535,65535]`）；**加 clamp 后 `0/16`，0 LSB**。`[官方实测]`
4. 用 P0-3c 已有的 `satcolors.tif` + field_6 也能复现：行 6、10（正是这两个颜色）未 clamp 坏 `maxdiff=155`，加 clamp 后 `0/16`。P0-3c 当时只把 satcolors 跑在 neutral 下，故未暴露。`[官方实测]`
5. 范围：chroma gain 仍使用**未 clamp** 的 `I_adj`（`[rsp+0xe0]`，在 clamp 前存入）；只有 tone 基曲线输入被 clamp。用“tone 输入 clamp、gain 用未 clamp I_adj”的模型，16 个颜色（含极端 P/T）全部 0 LSB。`[官方实测]`
6. neutral ramp 的 `I_adj` 最大为 `0.9999995232`（code 65535），P0-3c field_6 的 patcolors `I_adj` 最大 `0.762951`，均 <1；因此 P0-3c 的 0 ULP/0 LSB 结论在这些输入上不受影响。`[官方实测]`

**影响**：`tone_exact.py` / `cm_offline_tone_exact.py` 当前版本对 `I_adj>1` 的输入不是精确模型；若主参考/端到端要覆盖高饱和 + chroma trim（`chromaWeight>0`），需在 `fast_ln/fast_pow` 前加 `clip(I_adj, 0, 1)`，且保留 chroma gain 使用未 clamp 的 `I_adj`。这是**建议的修正**，本次未改正式源码。

## 10. 对 P0-3c 6 条结论的判定

| # | 结论 | 判定 | 本次证据 |
|---:|---|---|---|
| 1 | 剩余 1 LSB 根因是 kernel-B JIT fast-math（`fast_pow(I_adj,sor)`、FMA rational/除法、`fast_cbrt`、`power==1` 仍 `fast_pow`）；c1/c2/c3/sor 位模式一致；非求解/舍入 | **confirmed** | 新 ramp 消融（exact 0；skip pow 4；double x 4；double cbrt 6；double rational 2）；FMA vs 非 FMA 直接捕获对比；c1/c2/c3/sor 位模式 `0x3665f889/0x3f8186e4/0x40a534a5/0x40525606`，12 case 0 差异 |
| 2 | `tone_exact.py` 与 GDB 的 `I_adj/fast_ln/x/rational/ln/cbrt/z/y/If` 全部 0 ULP；540 偶数行 If 0 ULP；10 ramp code 0 ULP | **confirmed（声明范围内）**；**新增反例**：`I_adj>1` 时模型缺 clamp | 5 个 code × 28 点 0 ULP；**全部 1080 行 If 直接捕获 0 ULP**（超出原声明）；但 `(65535,65535,0)/(0,65535,65535)` field_6 的 23/28 点不匹配，加 clamp 后 0 ULP |
| 3 | 端到端 0 LSB：neutral ramp 1080、patches×4、satcolors、lift/gain/gamma/lift+gamma 1080、P0-3b 64-case | **confirmed（声明用例）**；**非普遍**：field_6 高饱和颜色有 2/16 例外（未 clamp） | 新 ramp neutral/lift+gamma 0.25/gain 0.25 各 1080 行 0 LSB；16 新颜色 neutral 0 LSB；field_6 2/16 坏（加 clamp 后 0） |
| 4 | P0-3b 0 LSB 只覆盖 64-case；旧 pipeline 在 1080 ramp 仍 3 行（45,584,663）；旧主参考 7 行（45,506,543,584,663,685,802） | **confirmed** | 实际 P0-3b pipeline 在 vramp 复现 3 行；重建旧主参考复现 7 行；新 ramp 旧 pipeline 4 行、旧主参考 12 行 |
| 5 | 旧 `cm_offline_tone.py` 两差异：`fast_cbrt` 的 r 两次舍入；`power==1` 跳过 `fast_pow`；其 fast_ln/exp/pow 本身与 JIT 0 ULP | **confirmed** | 旧 cbrt 在 2700/48120/12345 差 1 ULP；跳过 pow 在 2700/35040/39780/48120 差 1 ULP；旧 fast_ln/exp/pow 在 8 个 code 0 ULP |
| 6 | 未确认：540 奇数行 If 未直接捕获；`ramp_Ipost.npy` 是 LUT 反解；其他 target/L1、lift+gain/gain+gamma/非 0.4 L2 未测 | **部分解决** | 奇数行 If 已直接捕获（540/540，0 ULP）；`ramp_Ipost` 确为 LUT 反解（未作为直接 If 证据）；非 0.4 L2（lift+gamma 0.25、gain 0.25）0 LSB；lift+gain、gain+gamma、其他 target/L1 仍 `[尚未确认]` |

## 11. 特别检查

- **`ramp_Ipost.npy`**：P0-3c 说明它是 LUT neutral line 的反解 post-tone I，不是 JIT 直接 `If`；本次未把它与模型做 0 ULP 比较，也未用它作为证据。直接 GDB 捕获 1080 行 `If`（0 ULP）已取代它。`[官方实测]` + `[尚未确认]`（该文件本身仍只是反解值）。
- **奇数行直接 If 是否足以支持结论**：本次已不再需要“端到端推断”——奇数行 If 已直接捕获，540/540 行 0 ULP；因此“端到端 0 LSB 是否足以支持结论”的问题在本次复核中被更强的直接证据取代。`[官方实测]`
- **新 L2 组合**：lift+gamma 0.25、gain 0.25 均 0 LSB（1080 行），且 GDB 捕获 `power=0.8888889` / `1.0` 与模型 0 ULP。`[官方实测]`
- **第三条 tone 链 `0x7ffff779d7c0`**：在本次所有输入（neutral、field_6、新 L2、常量、ramp）上均 0 命中；其用途未定位。`[尚未确认]`
- **GDB 捕获脚本**：`capture_both.gdb` 的每个断点首命中后 `enabled=False`；本次不 disable 时观察到 cm_offline 进程 SIGSEGV/LLVM abort，disable 后稳定（已修正）。`[官方实测]`

## 12. 未确认 / 异常项

1. `lift+gain`、`gain+gamma` 组合未测；其他 L1/target 未测。`[尚未确认]`
2. 第三条 tone 链 `0x779d7c0` 的用途；本次所有输入 0 命中。`[尚未确认]`
3. `I_adj` clamp 的完整适用范围：本次只验证了 `I_adj=1.0107/1.0064` 与 `1.0` 边界；clamp 上限恰为 `1.0`、下限 `0.0` 已由 GDB 常量确认，但对 `chromaWeight` 更大或 `I_adj` 更大时的行为未逐一验证。`[尚未确认]`
4. 未重跑 P0-3c 的 patches×4 / satcolors neutral / P0-3b 64-case 集合；这些 0 LSB 仍是 P0-3c 报告值。`[尚未确认]`
5. 新 ramp 的 `If` 捕获中，第二遍 I 缓冲基址不同（行号偏移无效），仅按值集合匹配；第一遍已完整覆盖 1080 行。`[官方实测]`
6. 本次未修改正式源码；`tone_exact.py`/`cm_offline_tone_exact.py` 的 clamp 缺口建议由 lead 决定是否集成。`[官方实测]`

## 13. 可复现材料

| 路径 | 内容 |
|---|---|
| `inputs/` | 新 ramp/颜色/常量 TIFF、新 L2 XML、`rampnew_map.json`、`manifest.json`（sha256） |
| `scripts/gen_inputs.py` | 生成上述输入 |
| `scripts/model.py` | 精确/旧/消融/加 clamp 的 tone 链与 P/T packing；`chain(..., clamp=)` |
| `scripts/run_cmoffline.sh` | 6 个 cm_offline 端到端运行（neutral/新 L2/颜色/satcolors field_6） |
| `scripts/run_e2e.py` | 端到端与消融、负对照对比 |
| `scripts/compare_fullif.py` | 1080 行 If 直接捕获 vs 模型 |
| `scripts/run_caps.sh` / `scripts/compare_caps.py` | 12 个常量/颜色/L2 case 的 GDB 中间量捕获与 ULP 对比 |
| `scripts/rootcause_evidence.py` | FMA/非 FMA/double/跳过 pow 的直接 ULP 对比 |
| `scripts/old_p03b_pipeline.py` | P0-3b 实际 pipeline 负对照 |
| `scripts/validate_old_on_vramp.py` | 重建旧主参考在 vramp 上复现 7 行（验证重建） |
| `scripts/build_results_review.py` | 生成 `results_p0_3c_review.json` |
| `gdb/capture_both.gdb` | 两链 27 点中间量捕获（首命中即 disable） |
| `gdb/capture_full_if.gdb` | 两链全部 1080 行 If 捕获 |
| `gdb/probe_clamp.gdb` | clamp 常量（1.0/0.0）捕获 |
| `gdb/dump_jit.gdb` / `data/jit_region.bin` / `data/jit_region.dis` | JIT 模块 dump 与反汇编（含两链定位） |
| `data/fullif_rampnew.json` / `fullif_compare.json` | 1080 行 If 原始/对比 |
| `data/cap_*.json` / `cap_compare_review.json` | 12 case 捕获与 ULP |
| `data/cap_clamp.json` | clamp 常量 |
| `data/e2e_results.json` | 端到端/消融/负对照 |
| `data/rootcause_evidence.json` | FMA 证据 |
| `data/old_p03b_pipeline.json` / `validate_old_on_vramp.json` | 旧 pipeline 负对照 |
| `logs/` | 全部 cm_offline 与 GDB 日志 |
| `out/` | cm_offline 输出（`rnneutral.tif`、`rnliftgamma.tif`、`rngain.tif`、`colneutral.tif`、`colfieldx.tif`、`satfield.tif` 等） |
| `results_p0_3c_review.json` | 机器可读结果 |

重跑示例：
```bash
cd /mnt/data/DV/work/v1_2/p0_3c_review
python3 scripts/gen_inputs.py
./scripts/run_cmoffline.sh
python3 scripts/run_e2e.py
./scripts/run_caps.sh && python3 scripts/compare_caps.py
P03CR_XML=/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml \
P03CR_INPUT=$PWD/inputs/rampnew.tif P03CR_OUTPUT=$PWD/out/rifnew.tif \
P03CR_CAP=$PWD/data/fullif_rampnew.json \
gdb -q -batch -x gdb/capture_full_if.gdb /mnt/data/DV/extracted/cm_offline
python3 scripts/compare_fullif.py
python3 scripts/rootcause_evidence.py
python3 scripts/old_p03b_pipeline.py
python3 scripts/build_results_review.py
```
