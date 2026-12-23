> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_core/REPORT_p1_core.md`。P1-B1 C++ 标量核心原型（CM29Params + exact kernel A/B + 65³ LUT + RGB16→RGB16）；未改 `DVTrim/src`、`DVTrim.py`、构建文件或 git。源码/测试/结果/小数据已提交在 `experiments/v1_2/p1_core/`；大 TXT/TIFF/NPY、`build/` 留在工作目录（sha256 见 `SHA256SUMS`）。
>
> 结论标签：`[官方实测]` / `[源码推导]` / `[实验假设]` / `[尚未确认]`。

# DVTrim 1.2.0 P1-B1：C++ 标量核心原型报告

**项目**：`/mnt/data/DV/DVTrim`（git 分支 `v1.2.0`，HEAD `0eb4b5106abc732975849634c50d8b1504e3cebd`，工作区干净）
**日期**：2026-12-23
**范围**：CM29Params builder + kernel A（RGB16→pre-tone IPT）+ kernel B（tone/chroma→LUT 坐标）+ 65³ LUT 三线性 + RGB16 输出；只做标量原型与 test-only RGB16→RGB16 路径。
**写入范围**：仅 `work/v1_2/p1_core/`。未修改 `DVTrim/src`、`DVTrim.py`、构建文件；未 commit/push；未使用 DEE；未重新运行 `cm_offline`（全部使用已有参考输出）。

## 0. 结论速览

| 项目 | 结果 |
|---|---|
| CM29Params vs `cm29_params.py`（17 个 XML） | **17/17 逐位一致** |
| CM29Params vs `cm29_params.py`（1018 个 JSON 网格 case） | **1004/1018 逐位一致**；14 个差异全部是 target==source 的恒等映射，c1/c3 只是 double 求解的舍入噪声（见 §4.1） |
| CM29Params vs P0-2 GDB 捕获（10 case） | C++ == Python；5/10 继承 Python 参考与 GDB 的 1–21 ULP 残差（见 §3.1/§4.2） |
| Kernel A vs `cm_offline_input_exact.rgb16_to_ipt` | **96,990 像素（290,970 通道）0 ULP** |
| Kernel A vs P0-3b / P0-3b review GDB 捕获 | **4096 + 4096 像素 0 ULP / 0.0** |
| Kernel B vs `cm_offline_tone_exact.tone_ipt` | **11 个 XML × 96,990 点 = 1,066,890 点 0 ULP** |
| Kernel B 原始 If vs P0-3c review GDB 捕获 | **1080/1080 行 0 ULP** |
| 65³ LUT 采样 + RGB16 量化 vs `cm29_lut.py` | **31,509 坐标 0 差**（含 I/P/T clamp 边界） |
| 端到端 RGB16→RGB16 vs `cm_offline` 参考 | **15/15 case 0 LSB**，共 22,825,984 像素，`bad=0, maxdiff=0` |
| 端到端 C++ vs Python 参考 | **15/15 case 0 LSB** |
| 单舍入 FMA 变体（`-DP1_FMA_HW`） | kernel A/B/LUT 与 15 个 e2e case 全部 0 差 |
| 输出量化两步 vs FMA 扫描 | 823,875 个 LUT 值 + 2,000,000 随机值：**0 差异** |
| 参数校验负例 | 5/5 按预期抛错 |

一句话：**在测试集上，C++ 标量核心与 Python 参考、以及 cm_offline RGB16 参考均达到 0 ULP / 0 LSB**；唯一未逐位闭合的是恒等映射参数 case 的 c1/c3 舍入噪声，已证明对 float32 曲线和端到端输出无影响。

## 1. 环境、构建与复现

- 编译器：`g++ (GCC) 16.2.1 20261029 (Red Hat 16.2.1-3)`；Python 3.14.10 / NumPy 2.5.5。
- 编译命令（`build.sh`）：
  ```
  g++ -O2 -std=c++17 -ffp-contract=off -fno-fast-math -Wall -Wextra \
      -o build/p1_core src/main.cpp src/cm29_params.cpp src/assets.cpp \
         src/tiff_io.cpp src/xml_min.cpp
  ```
  `-ffp-contract=off` 是硬要求：kernel A 的 M 通道、LUT 输出量化等位置必须保留两次 float32 舍入；不得加 `-ffast-math`。
- FMA 变体：`-DP1_FMA_HW` 把 kernel A/B 的 `fma_py` 换成单舍入 `std::fma`，生成 `build/p1_core_fmahw`。
- 全量测试：`python3 tests/run_all.py`（约 75 s），结果写入 `results_p1_core.json`。
- 参考/资产：
  - `cm_offline` sha256 `9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437`。
  - LUT block 4：块起点 `0x11c44a0`，31 B 头，payload `0x11c44bf`，长度 `1,647,750` B，sha256 `c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3`（与要求一致；C++ 加载时校验 dims=65³ 与 payload 长度，sha 由 `run_all.py` 复核）。
  - `lut0.npy`/`lut1.npy`/`lut2.npy`/`mats_f32.json` 的 sha256 记录在 `results_p1_core.json` 的 `meta.assets_sha256`。
- 未修改 DVTrim 源码/构建/git：`meta.git_status_dvtrim` 为空。

## 2. 实现说明

### 2.1 文件布局

| 文件 | 内容 |
|---|---|
| `src/p1_common.hpp` | float32 位操作；`fma_py`（double 乘加后转 f32，匹配 Python 参考）与 `fma_hw`（`std::fma`）；全部常量的十六进制浮点字面量（含 bits 注释） |
| `src/cm29_params.hpp/.cpp` | `Cm29Params`（32×f32，128 B 布局）、`ParamsInput`、PQ OETF、double 3×3 高斯消元（部分主元）、builder 与输入校验 |
| `src/assets.hpp/.cpp` | `.npy` f32 读取、`mats_f32.json` 读取、kernel A 常量/矩阵/预乘 IPT；`Lut` 类（block 4 加载 + 精确三线性采样） |
| `src/kernels.hpp` | kernel A（`fast_ln_A`、`_decode_pq`、`nonlinearity_A`、`rgb16_to_ipt`）；kernel B（`fast_ln_B`/`exp_poly_B`/`two_n_B`/`fast_pow_B`/`fast_cbrt_B`/`tone_ipt`）；`LutCoord` 额外带 `If`/`I_adj` 供 GDB 对照 |
| `src/xml_min.hpp/.cpp` | 最小 XML 读取：L1 `ImageCharacter`、L2 TID 1 `Trim`、`MasteringDisplay`/`TargetDisplay` 亮度 |
| `src/json_min.hpp` | 最小 JSON 读取（参数网格、`mats_f32.json`） |
| `src/tiff_io.hpp/.cpp` | 无压缩 RGB16 TIFF 读（单 strip/多 strip）与写（单 strip） |
| `src/main.cpp` | CLI：`params`、`params-json`、`kernel-a`、`kernel-b`、`lut`、`pipeline`、`render`、`info` |
| `build.sh` | 构建脚本 |
| `tests/*.py` | 测试向量生成、逐 kernel/端到端/GDB/负例/覆盖率测试、聚合 |
| `data/` | 测试向量、Python 参考、C++ 输出、结果 JSON；`data/e2e/*_cpp.tif` 为 C++ 端到端输出 |
| `results_p1_core.json` | 机器可读结果 |
| `SHA256SUMS` | 交付物清单哈希 |

### 2.2 CM29Params

- L1：`l1_is_codes` 时先 `float(code/4095.0)`（double 除法再转 f32，对齐 Python），否则 `float(value)`；raw min/avg/max 以 double 持有 f32 值。
- `sourceMid` clamp：`min(max(raw_mid, raw_min+0.25*rng), raw_min+0.75*rng)`；`sourceMin/Max` 恒为 raw min/max。
- source PQ：优先使用 `source_min_pq/source_max_pq`（`float(code/4095.0)`）；否则 `pq_oetf_nits(nits)`。target PQ 用 `pq_oetf_nits(0.005/100)`。
- `r/slope_base/sor/delta/tmin/tmax/tmid` 按 `cm29_params.py` 的 double 公式。
- 3×3 有理曲线求解：`c1 + c2·X − c3·X·Y = Y`，`X=S^sor`、`Y=T^3`；double 高斯消元 + 部分主元；结果转 f32。
- trim：`slope=(1-lift/2)(1+gain/2)`、`offset=(lift/2)(1+gain/2)`、`power=1/(1+gamma/2)`、`chroma_weight=chroma/2`、`edge_weight=1+sat/2`；`ms_weight=ms`。
- 固定字段：`slope_min/mid/max=0`、`field_5c=4.0`、`field_64=0.5`、reserved=0；`source_*2`=raw L1。
- 校验：L1 非降、L1 code 范围、source PQ 范围、奇异矩阵 → 抛 `std::invalid_argument`（CLI 返回 1 并带原因）。

### 2.3 Kernel A

- `r/g/b = float(code) * float(1/65535)`。
- `_decode_pq`：`idx=v*930.909058`；`v>1.1 → 1024`；`v<=7.3095589e-07 → 0`；`i=trunc(idx)`；`frac=idx-i`；`i=clamp(0,1023)`；`fma(LUT0[i+1]-LUT0[i], frac, LUT0[i])`。
- RGB→XYZ（BT.2020）与 XYZ→LMS（Dolby）严格按参考 FMA 顺序；**M 非融合**：`M = fma(M_Y, Y, (X*M_X)+(Z*M_Z))`。
- `nonlinearity`：`c=clamp(c,0,10000)`；`x=fma(8,c,1)`；`u=fast_ln_A(x)*83.4796219`；`j0=trunc(u)`；`z0=fma(LUT1[j0+1]-LUT1[j0], frac, LUT1[j0])`；LUT2 反演按 `c<=a / c>b / else` 选 `idx=j-1/j/j+1`；**回退 `frac(u)<=f32(1e-4) || frac(u)>=f32(0.9999)` → z0**；否则 `z=idx+(c-lo)/(hi-lo)`（`den==0` 或 `idx==1024` 时 frac=0），最后 clamp 0..1024。
- `fast_ln_A`：kernel-A 专用 8 阶多项式，`t^8` 系数 **−0.117939234**，even/odd 链与参考逐操作一致（含 `Pt2 + 0.199806675` 的广播常量）。
- IPT 矩阵预乘 `S_IPT=0.00107421877`，累加顺序 **S→L→M**。

### 2.4 Kernel B

- `rad=sqrt(fma(T,T,P*P))`；`I_adj=fma(chromaWeight, rad, I)`。
- `tone_in=clamp(I_adj,0,1)`（仅 base curve 使用）；**chroma gain 使用未 clamp 的 I_adj**。
- `x=fast_pow(tone_in, sor)`；`rat=fma(c2,x,c1)/fma(c3,x,1)`，`rat=max(rat,0)`；`z=fast_cbrt(rat)`；`y=fma(z,slope,offset)`，`y=max(y,0)`；**无条件** `If=fast_pow(y,power)`（power==1 也不短路）。
- `fast_ln_B`（含 `-Q` 的 vfnmadd 语义）、`exp_poly_B`、`two_n_B`（`(n<<23)+0x3F800000` 位构造）、`fast_pow_B`、`fast_cbrt_B` 按参考；`x<=0` 返回 0。
- chroma gain：`num=fma(0.5*I_adj,If,If)`、`den=fma(0.5*If,I_adj,I_adj)`、`den=max(den,0.00024420025874860585)`、`s=clamp(num/den,0.5,2)*edgeWeight`。
- `m=max(|Pg|,|Tg|)`；`scale = 62.983181 if m<=pt_max else 32/max(m,eps)`；`P/T=clamp(Pg/Tg*scale,-32,32)`。
- `Il=clamp(If, lut_i_min, lut_i_max)`；**pt_max 用 LUT domain 的 0.5080721378326416，不是 `params.target_max`（0.508078396）**。

### 2.5 65³ LUT + RGB16 输出

- 从 `cm_offline` 偏移 `0x11c44a0` 读取 31 B 头：dims=(65,65,65)，6×int16 domain/32767；payload 1,647,750 B → `uint16/65535.0f`，布局 `[channel][T][P][I]`（T stride 4225、P stride 65、I stride 1）。
- 采样常量：`SCALE=129.81849670410156`、`IMIN=1.9571622610092163`、`IMAX=65.95716094970703`、`IDIFF=2.957162380218506`（与 `cm29_lut.py` 完全一致）。
- 三线性顺序 T→P→I；R/G 与 B 的 FMA 操作数顺序不同（逐通道按 `cm29_lut.py`）；LUT 采样使用**真 fmaf**（`std::fma`），因为 `cm29_lut.py` 通过 libm `fmaf` 计算。
- 输出：`v=max(0,v)`；`q=trunc((v*65535.0f)+0.5f)`（两步舍入，匹配 `cm29_lut.py`）；写 uint16；额外做 [0,65535] 安全饱和（测试集未触发）。
- 读取 TIFF 支持单 strip（cm_offline 输出）与多 strip（`vramp.tif` 输入，1080 strips）。

### 2.6 FMA 语义与一致性

- 默认 `fma_py` 用 double 乘加后转 f32，逐位复刻 Python 参考的 `F32(np.float64(a)*np.float64(b)+np.float64(c))`；LUT 采样用 `fma_hw`。
- `-DP1_FMA_HW` 变体把 kernel A/B 也改为单舍入 `std::fma`；在全部 kernel 向量和 15 个 e2e case 上与默认版本 **0 差**。这说明该测试域内两种 FMA 语义结果一致，生产/AVX2 可以统一用硬件 FMA（见 §5）。

### 2.7 输入解析

- XML：按 `cm_offline_ref.parse_xml` 的语义读取 L1、L2 TID 1 Trim、MasteringDisplay/TargetDisplay 亮度；不实现 RPU bridge、L8、metadata selection。
- JSON 参数表：支持 `l1`/`l1_is_codes`、source nits 或 source PQ codes、target nits、9 个 trim；用于非中性 L1/source 网格与 P0-2 GDB case。
- CLI 可用 `--params-json` 直接把参数表喂给 `kernel-b`/`pipeline`/`render`。

## 3. 测试结果

### 3.1 CM29Params

**(a) XML case（17 个）**：`cmtest/neutral_cm29_v205.xml`、`field_6/7/3`、`t_lift_gamma`、`reverse_tone/t3/t4/t5`、`reverse_meta` 的 `cm29_l1_alt`、`cm29_l1_alt2`、`cm29_l1alt_lift02`、`cm29_md4000`、`cm29_l2_t1_liftgain`、`_liftgain_neg`、`_chroma`、`_sat`、`_gamma`。逐字段（26 个 f32）与 Python **全部逐位一致（17/17）**。

**(b) JSON 网格（1018 个有效 case）**：15 组 L1 × 6 组 source codes × 10 组 trim 的全交叉（跳过奇异）+ 160 个随机 L1/source/trim + 10 个 nits-derived source case + 10 个 P0-2 GDB authored case。
- 逐位一致 **1004/1018**。
- 14 个差异全部满足 **target == source**（恒等映射），仅 `c1`/`c3` 不同，`c2=1`、target/source/sor 全同。差异是 double 求解在精确解 (0,1,0) 附近的舍入噪声：
  - 例：`l1=[0.1,0.2,0.3], source_pq=7/2081`：C++ c1=2.10e-19、c3=−6.52e-15；Python c1=1.11e-19、c3=−4.85e-15。
  - 该例 100,001 点 base curve 最大差 **1.78e-15**；1080 行 ramp 端到端 **0 LSB**（见 `data/results_degenerate.json`）。
  - 14 个差异的完整列表与字段在 `data/results_params.json` 的 `json_grid.detail`。

**(c) P0-2 GDB 捕获（10 case）**：用 `results_p0_2_review.json` 的 authored L1/L2/MD 构造参数，与 `results_gdb.json` 的 `orig.params`（前 26 字段）比较。
- C++ 与 Python 在这 10 个 case 上 **逐位一致**（全部包含在 (b) 的 `gdb_*` case 中）。
- 继承 Python 参考与 GDB 的残差：5/10 case 有差异：
  | case | 字段（ULP 差） |
  |---|---|
  | revL1A | target_min 1、c1 1、c3 1 |
  | revL1B | target_mid 1、source_mid 1、c1 1、c2 1、c3 21 |
  | revL1C | target_mid 1、source_mid 1、c3 13 |
  | revL1E | c3 2 |
  | revL1F | c3 2 |
  revNeutral/revL1D/revL2/revL2B/revMD 为 0 差。
- 这些残差与 P0-2 review 报告的“c3 条件数 260–1120、c3 残差 ≤1.33e-6、cm_offline 内部求解顺序未完全逆向”一致；**不是本 C++ 移植引入的**。详见 §4.2。

### 3.2 Kernel A

输入像素 96,990 个（290,970 通道），Python `cm_offline_input_exact.rgb16_to_ipt` 逐点生成参考；C++ 输出与参考按 32-bit 位模式比较：

| 集合 | 像素数 | 不一致 |
|---|---|---|
| `vramp.tif` 行（1080 行） | 1080 | 0 |
| `patcolors.tif` 行 | 1080 | 0 |
| `satcolors.tif` 行 | 1080 | 0 |
| P0-3b `newcases.tif` 全部像素 | 4096 | 0 |
| P0-3b review `review_cases.tif` 全部像素 | 4096 | 0 |
| 中性全码 `(c,c,c), c=0..65535` | 65536 | 0 |
| 边界颜色（0/1/65535、高饱和、已知 P0-3b 例） | 22 | 0 |
| 随机 RGB16（seed 20261223） | 20000 | 0 |
| **合计** | **96990** | **0** |

GDB 独立对照：P0-3b 的 `data/cap_new/a_full_planes.npy` 与 P0-3b review 的 `data/cap_a/a_full_planes.npy`（各 3×4096 f32，planes=[I,P,T]）与 C++ 输出 **0 ULP / 0.0**（`results_gdb_a.json`）。

### 3.3 Kernel B

- 输入：上述 96,990 个像素的 pre-tone IPT（Python kernel A 输出，逐位）。
- 11 个 XML：neutral、field_6、field_7、field_3、t_lift_gamma、t3(lift)、t4(gain)、t5(gamma)、cm29_l1_alt、cm29_l1_alt2、cm29_md4000。
- 每个 XML 96,990 点，合计 **1,066,890 点 × 3 通道**，与 `cm_offline_tone_exact.tone_ipt` **0 ULP**。
- GDB 独立对照：对 `rampnew.tif` 的 1080 行，C++ kernel B（`--raw`）的原始 `If` 与 P0-3c review 的 `fullif_rampnew.json` 捕获 **1080/1080 行 0 ULP**；同时与 Python 原始 If 0 ULP（`results_gdb_if.json`）。
- 分支覆盖（`data/coverage.json`）：
  - `I_adj>1`：field_6 命中 462 次（clamp 路径）；
  - `If>i_max`、`If<i_min`、`rat==0`、`P/T scale=32/max`、chroma gain 上/下限均在 11 个 XML 中命中（如 `l1_alt2`：rat_zero 5055、If<i_min 5102、gain<0.5 5333）。

### 3.4 65³ LUT 采样

- 31,509 个坐标：neutral+field6 的 tone 输出（ramp/patches/64×64/boundary + 2000 随机）、I/P/T 边界网格（I 含 0、i_min、i_max、1.0；P/T 含 ±32、±33、±40、±100）、2000 随机坐标。
- 与 `cm29_lut.sample_lut` 的 uint16 RGB **0 差异**。
- 覆盖：I<i_min 1605、I>i_max 1062、|P|>32 918、|T|>32 918、I<=0 1301（`data/coverage.json`）。

### 3.5 端到端 RGB16→RGB16

先由 `tests/gen_e2e_ref.py` 确认 Python 参考与 cm_offline 参考输出在全部 15 个 case 上 **0 LSB**；再用 C++ `render` 比较完整图像，并用 C++ `pipeline` 比较 Python 的唯一像素输出。

| case | XML / 输入 | 像素数 | vs cm_offline bad | maxdiff | vs Python bad |
|---|---|---|---|---|---|
| ramp_neutral | neutral / `vramp.tif` | 2,073,600 | 0 | 0 | 0 |
| pat_neutral | neutral / `patcolors.tif` | 2,073,600 | 0 | 0 | 0 |
| pat_field6 | field_6 / patcolors | 2,073,600 | 0 | 0 | 0 |
| pat_field7 | field_7 / patcolors | 2,073,600 | 0 | 0 | 0 |
| pat_field3 | field_3 / patcolors | 2,073,600 | 0 | 0 | 0 |
| sat_neutral | neutral / `satcolors.tif` | 2,073,600 | 0 | 0 | 0 |
| sat_field6 | field_6 / satcolors | 2,073,600 | 0 | 0 | 0 |
| ramp_lift | t3 / vramp | 2,073,600 | 0 | 0 | 0 |
| ramp_gain | t4 / vramp | 2,073,600 | 0 | 0 | 0 |
| ramp_gamma | t5 / vramp | 2,073,600 | 0 | 0 | 0 |
| ramp_lift_gamma | t_lift_gamma / vramp | 2,073,600 | 0 | 0 | 0 |
| newcases_neutral | neutral / P0-3b newcases | 4,096 | 0 | 0 | 0 |
| newcases_lift | t_lift_gamma / newcases | 4,096 | 0 | 0 | 0 |
| review_neutral | neutral / P0-3b review cases | 4,096 | 0 | 0 | 0 |
| review_lift | t_lift_gamma / review cases | 4,096 | 0 | 0 | 0 |
| **合计** | | **22,825,984** | **0** | **0** | **0** |

参考输出路径与 sha256 记录在 `data/results_e2e.json`。1080 行图像是行常量输入，C++ 完整 2M 像素与 cm_offline 完整输出比较；Python 比较使用唯一行（1080）或全部 4096 像素（64×64）。

> 说明：`work/reverse_tone/` 只有 t3=lift 0.4、t4=gain 0.4、t5=gamma 0.4（t6/t7 是 chroma/sat，不是 lift+gamma）；lift+gamma 0.4 的参考使用 `work/cmtest/t_lift_gamma.xml` + `work/cmtest/lift_gamma.tif`（L2 Trim `0,0,0,0.4,0,0.4,0,0,0`）。

### 3.6 FMA 变体与量化扫描

- `-DP1_FMA_HW`：kernel A 96,990 像素、kernel B 1,066,890 点、LUT 31,509 坐标、15 个 e2e case（22,825,984 像素）全部 **0 差**。
- 另用 `-O0` 构建抽检：kernel A 96,990、kernel B field_6 96,990、LUT 31,509 均 **0 ULP**，说明 `-O2` 未改变舍入（`-ffp-contract=off` 生效）。
- 量化：`trunc((v*65535)+0.5)` 两步舍入 vs 单 FMA：823,875 个 LUT 值 + 2,000,000 随机 f32 值 **0 差异**。实现采用 `cm29_lut.py` 的两步舍入（端到端 0 LSB 已验证）。

### 3.7 负例/校验

5 个负例全部返回非 0 并给出原因：L1 非降、L1 code 越界、source PQ 相等、source PQ 反向、L1 range=0 奇异矩阵。

## 4. 差异与未解决问题

### 4.1 恒等映射参数 case 的 c1/c3 噪声（已闭合到“无影响”）

- 现象：target==source 时有理曲线精确解为 `(c1,c2,c3)=(0,1,0)`；double 求解器返回的是 ~1e-19/~1e-15 的舍入噪声，C++ 与 numpy/OpenBLAS 的噪声位不同。
- 范围：JSON 网格 14/1018；XML case 未出现（中性/非中性 XML 的 target≠source）。
- 证据：14 个 case 全部 target==source；base curve 最大差 ~1.8e-15；该参数下的 1080 行 ramp 端到端 **0 LSB**（`results_degenerate.json`）。
- 结论：不影响 0 LSB；若未来要求“参数逐位等于 numpy”，需要复刻 OpenBLAS `dgesv` 的内部 kernel（不值得），或对 target==source 显式设 `(0,1,0)`（会更“正确”但不等 numpy 噪声）。本原型保持通用高斯消元。

### 4.2 非中性 L1 的 GDB 残差（继承自 Python 参考）

- 5/10 P0-2 case 有 1–21 ULP 差异（§3.1c）。P0-2 review 已记录 c3 条件数与求解顺序未完全逆向；C++ 与 Python 在这些 case 上逐位一致。
- **未验证项**：本阶段没有对非中性 L1 做 cm_offline 端到端 0 LSB 验证（测试集都是中性 L1）。按设计 E7，该域应记录最大 LSB，不宜宣称 0 LSB。若后续要闭合，需要：
  1. 用 `cm_offline` 对非中性 L1 XML 生成参考输出（`CUDA_VISIBLE_DEVICES="" --disable-gpu`，日志确认 `GPU: none`）；
  2. 对 c1/c2/c3 求解器与 OpenBLAS 的顺序做进一步对照；
  3. 评估 target/source 1 ULP 对 LUT 输出的影响。

### 4.3 输出量化：两步舍入 vs FMA（设计 K12 的未决项）

- 设计指出 `cm_offline_lut_verified.py` 用单 FMA，`cm29_lut.py` 用两步舍入；P0-3c 端到端 0 LSB 用的是后者。
- 本原型按任务要求实现 `trunc(max(0,v)*65535+0.5)`（两步），并与 `cm29_lut.py` 0 差；扫描显示两种形式在 LUT 值与 2M 随机值上无差异。
- 建议：保留两步舍入以与已验证参考逐位一致；若后续以 JIT 反汇编证据为准改用 FMA，现有扫描表明测试集不会变化，但仍需重跑 e2e。

### 4.4 测试集未覆盖/不可达分支

- Kernel A 的 `idx==1024`、`z` 被 clamp 到 0/1024、`j0>=1024` 在有效 RGB16 域内不可达（c≤10000 时 z0≤~931）；代码保留这些防御分支。`den==0` 命中 655 次，`frac(u)` 回退命中 3853 次，`idx=j±1` 分支均命中。
- Kernel B 的 `rat==0`、`If<i_min`、chroma gain 下限只在 `cm29_l1_alt2` 等非中性参数下命中；中性/常规 L2 下不可达。
- 1080 行图像为行常量；完整图像比较覆盖所有像素，但 Python 参考只对唯一行/全部 64×64 像素计算。
- 未覆盖：YUV420P12→RGB16 输入、L5 旁路、输出 RGB→YUV、RPU bridge/metadata selection、AVX2、线程/缓存、API/warning（均在 P1 其他任务或 P0-5 范围）。

## 5. 生产集成建议

1. **文件映射**（按 P1 设计 §3.1）：`cm_offline_fastmath.hpp`、`cm_offline_input.hpp/.cpp`、`cm_offline_tone.hpp/.cpp`、`cm_offline_lut.hpp/.cpp`、`cm_offline_params.hpp/.cpp`；本原型的 `p1_common.hpp`/`kernels.hpp`/`assets.*` 可直接拆分为上述模块。
2. **FMA 统一**：建议标量与 AVX2 都用**单舍入硬件 FMA**（标量 `std::fma`，AVX2 `_mm256_fmadd_ps`）。本原型的 `-DP1_FMA_HW` 已在全部 kernel 向量和 15 个 e2e case 上 0 差，说明该域内与 Python 参考兼容；这样可避免标量 `fma_py`（double 两次舍入）与 AVX2 单舍入在极端输入上出现 1 ULP 分歧。切换后必须重跑本报告的全套测试（`run_all.py` 已支持）。
3. **LUT 数据**：按设计建议 embed uint16（1.57 MiB）或从 block 4 加载；运行时转 float32 时保持 `float(u16)/65535.0f`。不要分发 cm_offline 二进制本身；`NOTICE.md` 增加说明，构建脚本校验 payload 长度/sha。
4. **常量**：全部用十六进制浮点字面量（本原型 `p1_common.hpp` 可直接复用），避免不同编译器/优化级别对十进制常量的舍入差异。
5. **不可优化点**：kernel A 的 M 非融合、kernel B 的 `fast_pow(y,1)` 不短路、`clamp(I_adj,0,1)` 与未 clamp 的 I_adj 分别保留、`frac(u)` 回退闭区间、LUT 的 R/G vs B 顺序、输出两步舍入（或按 lead 决定改 FMA）。
6. **AVX2 注意事项**：LUT1/LUT2 索引用 gather 并 clamp 到合法范围；`_two_n` 用 int 位操作；`floor` 用 `_mm256_floor_ps`；`frac(u)` 用比较+blend；`-ffast-math` 禁止；`M` 通道不要用 FMA 融合；`I_adj` clamp 与 chroma gain 的未 clamp 值分开保存。
7. **参数缓存**：CM29Params 仅由 L1/source/target/trim 决定；L5 不参与；按帧缓存，trim 变化时重建。LUT 全局只读单例。
8. **测试迁移**：把 `tests/run_kernel_test.py`、`tests/run_e2e_test.py`、`tests/run_gdb_*` 的向量与比较逻辑迁到 `tests/native/test_offline_kernel.cpp` 或 CTest；保留 `cm_offline` 参考输出的 sha256 清单。
9. **非中性 L1 风险**：在 c1/c2/c3 求解顺序未完全闭合前，不要对非中性 L1 承诺 0 LSB；建议先做 E7 的参考输出与残差记录。

## 6. 复现命令

```bash
cd /mnt/data/DV/work/v1_2/p1_core
./build.sh
g++ -O2 -std=c++17 -ffp-contract=off -fno-fast-math -Wall -Wextra -DP1_FMA_HW \
    -o build/p1_core_fmahw src/main.cpp src/cm29_params.cpp src/assets.cpp \
       src/tiff_io.cpp src/xml_min.cpp
python3 tests/run_all.py            # 全量，约 75 s；生成 results_p1_core.json
```

单项：
```bash
./build/p1_core params --xml /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml
./build/p1_core kernel-a --in data/kernel_a_in.txt --out /tmp/ka.txt
./build/p1_core kernel-b --xml /mnt/data/DV/work/cmtest/field_6.xml \
    --in data/kernel_b_in.txt --out /tmp/kb.txt
./build/p1_core render --xml /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml \
    --input /mnt/data/DV/work/cmtest/vramp.tif --output /tmp/out.tif
```

## 7. 交付物清单

- 报告：`work/v1_2/p1_core/REPORT_p1_core.md`（本文件）
- 机器可读结果：`work/v1_2/p1_core/results_p1_core.json`
- C++：`src/`（10 个文件）、`build.sh`、`build/p1_core`、`build/p1_core_fmahw`
- 测试：`tests/`（`common.py`、`gen_*.py`、`run_*.py`、`analyze_coverage.py`）
- 数据：`data/`（参数网格、kernel 向量、LUT 向量、GDB 对照、e2e 输入/参考/Python 唯一输出/C++ 输出、结果 JSON）
- 哈希清单：`SHA256SUMS`

**声明**：本报告所有 0 LSB/0 ULP 结论均来自上述测试集；未对非中性 L1 端到端、YUV 输入、L5、AVX2、RPU/metadata selection 做 0 LSB 声明。所有差异与未解决项已在 §4 列出，未强行宣称超出测试域的 0 LSB。
