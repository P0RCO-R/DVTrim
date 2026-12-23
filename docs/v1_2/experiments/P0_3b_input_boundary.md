> **独立复核结果（2026-12-23）**：数值结论 **confirmed**（v2 pre-tone 0.0、fallback、端到端 0 LSB、通道归属、LUT/矩阵）；但 **kernel-B 符号叙述 refuted**：独立 live 探针显示 kernel-B 的有效 t^8 系数也是 `-0.117939234`，旧模型的 `+0.117939234` 是 P0-3a 自身推导错误，不是 kernel-B 的性质。旧模型的 odd/最终加法顺序也与 JIT 不完全相同，v2 已一并修正。详见 [P0_3b_review.md](P0_3b_review.md)。
>
> **跨会话独立交叉复核（2026-12-23）**：64×64 混色探针（192 通道）与 65536 中性码×3 通道全扫描，P0-3b v2 **0 反例**（192/192、196608/196608）；`frac(u)` 回退对 L/M/S 一致；阈值必须按 **f32 常量** `f32(1e-4)`/`f32(0.9999)` 且两端闭区间理解（v2 代码已用 `F32`）。详见 [P0_3b_cross_review.md](P0_3b_cross_review.md)。
>
> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_3b_input/REPORT_p0_3b.md`。精确模型 `input_exact_v2.py`、输入/输出、GDB 日志、数据、脚本已提交在 `experiments/v1_2/p0_3b/`。
>
> 结论标签：`[官方实测]` = cm_offline/GDB 实际运行/捕获；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-3b 输入 stage 边界闭合（JIT 精确 fast_ln/u + frac(u) 回退）报告

**项目**：`/mnt/data/DV/DVTrim`（git 分支 `v1.2.0`，未修改源码/git）
**日期**：2026-12-23
**结论一句话**：P0-3a 的 `fast_ln` 系数取自 **kernel-B** 常量块，t^8 系数符号与 kernel-A 相反；这是 u 最大差 0.063 的唯一根因。改用 kernel-A 多项式后，u 与 JIT **逐位一致**；回退条件 `frac(u)<=1e-4 OR frac(u)>=0.9999` 对 L/M/S **全部 confirmed**；pre-tone IPT 在 5 个集合 320 case + 新 64 边界 case 上 **0.0 残差**；端到端 neutral 与 L2（lift=0.4+gamma=0.4）**0 LSB**。

## 1. 环境、命令与 GDB 方法

- 工具：`cm_offline = /mnt/data/DV/extracted/cm_offline`（sha256 `9d77554a…`）；GDB 18.1-1.fc44；Python 3.14.10 / numpy 2.5.5。
- XML：`work/cmtest/neutral_cm29_v205.xml`（sha256 `e342c23b…`，L2 全 0）；`work/cmtest/t_lift_gamma.xml`（sha256 `f6573e3b…`，L2 Trim `0,0,0,0.4,0,0.4,0,0,0`）。
- cm_offline 命令模板（实际使用 `--disable-gpu --disable-validation`）：
  ```
  cm_offline -m <xml> <in.tif> <out.tif> \
    --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
    --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
    --targ 1 --disable-gpu --disable-validation
  ```
  输出名只用纯字母（`refNeutral.tif`/`refLift.tif`/`refFracNeutral.tif`/`refFracLift.tif`），避免末段数字被替换为帧号。日志确认 `Content Mapping Algorithm: CM 2.9`、`Target: 1`、`Wrote frame 0`，无 ERROR/FAIL。
- GDB：JIT 代码基址 `0x7ffff7787000`，在 A 入口 `watch` 后下断点。A 输出在 B 入口（`0x7ffff7788270`）读取，`B buf == A out` 为 True。行 0 像素通过 `[rsp+0x58]` 输入指针减输入基址/6 定位；所有 trace 只取前 64 个像素（=行 0）。
- 断点：scalar fast_ln `0x736`（x）、`0x76a`（t/t2）、`0x7da`（E/even/odd）、`0x7ed`（ln）、`0x7f9`（u）；2-lane fast_ln `0x968`（x）、`0x9ad`（t_S/t2_S）、`0x9ff`（t_L/t2_L/P_L）、`0xaa2`（even 乘积/E）、`0xab2`（even+E·ln2/odd）、`0xac8`（u）；最终 z `0x11e3`；回退掩码 `0xd54`（S）、`0xdbf`（L）、`0xe22`（M）。
- 通道归属（由 x/u/z 捕获与模型逐位匹配确定）：**scalar 0x736 = M**；**2-lane 0x968 = [L(lane0), S(lane1)]**；最终 z 在 `0x11e3`：`xmm0=S, xmm1=L, xmm2=M`。复核报告把 scalar 路径记作 S 不准确；其用 2-lane 的 `xmm19/xmm21` 验证 S 掩码的数值结论仍成立，但 L/M 掩码与 scalar 通道归属由本次补全。
- 未使用 DEE/dee_dv_renderer/dvcmrenderer；未修改 `DVTrim/src`、`DVTrim.py`、构建文件；未 commit/push。

## 2. fast_ln 逐步对比与根因

### 2.1 kernel-A JIT 的 fast_ln 结构

`[源码推导]`（`data/fast_ln_disasm.txt`、`data/constpool_map.json`、`data/constpool_live.bin`）

- 常量池（live，`0x7ffff7785000`）中 kernel-A 使用 `0x5034..0x5044` + `0x5180/0x5188`；`0x5048=ln2`，`0x504c=83.4796219`，`0x505c=0.9999`，`0x5060=1e-4`，`0x5030=nan`（x<=0 守卫）。
- range reduction：`mant=bits&0x7fffff; edx=(mant>>22)^0x7f; E=(bits>>23)-edx; y=(edx<<23)|mant; t=y-1.0`（float32）。
- 多项式（kernel-A）：
  ```
  ln = E*ln2 + t - 0.5*t^2 + (1/3)*t^3 - 0.249912113*t^4
              + 0.149719939*t^5 - 0.16862005*t^6
              + 0.0511197634*t^7 - 0.117939234*t^8
  ```
  求值顺序：`P=fma(0.0511197634,t2,0.149719939); Pt2=P*t2`；even 链 `a=-0.16862005-0.117939234*t2; b=fma(a,t2,-0.249912113); c=fma(b,t2,-0.500001073); even=c*t2`；odd 链 `d=Pt2+0.199806675; b=fma(d,t2,0.333334357); c=fma(b,t2,1.0); odd=c*t`；`ln=fma(E,ln2,even)+odd; u=ln*83.4796219`。`0x5044=0.199806675` 经 `vbroadcastss` 广播（不是只写 lane0）。
- 2-lane 路径的每个 lane 与 scalar 路径的运算顺序相同；已由逐步捕获确认（见 2.2）。

### 2.2 逐步捕获（代表例：x=38 的 M 通道）

`[官方实测]` 捕获值 vs 模型（`data/rootcause_detail.json`）：

| 步骤 | JIT 捕获 | input_exact_v2 | P0-3a 旧模型 |
|---|---|---|---|
| c | 95.0649643 | 95.0649643 | 同 |
| x=1+8c | 761.519714 | 761.519714 | 同 |
| t=y-1 | 0.487343192 | 0.487343192 | 同 |
| t2 | 0.237503380 | 0.237503380 | 同 |
| E | 9 | 9 | 同 |
| odd = t*P1 | 0.532474637 | 0.532474637 | 0.532474637（相同） |
| even | **-0.135483220** | **-0.135483220** | **-0.134732693** |
| ln | **6.635315895** | **6.635315895** | **6.636066437** |
| u | **553.913635** | **553.913635** | **553.976318** |

- x、t、t2、E、odd 完全一致；唯一分歧在 even：旧模型 -0.134732693 vs JIT -0.135483220，差 `+0.000750527`。
- 64 个新 case × 3 通道的全部捕获中间量（x、t、t2、E、even、odd、ln、u；2-lane 的 x/t/t2/P/even 乘积/E/even+E·ln2/odd/ln/u）与 `input_exact_v2` **0 不一致**（`scripts/cmp_steps.py`）。

### 2.3 根因

`[源码推导]`+`[官方实测]`

- P0-3a `input_exact.fast_ln` 的系数与常量池 **kernel-B 块 `0x5080..0x50a8`** 完全对应（含 t^8 系数 `+0.117939234`）；kernel-A 的 even 链用 `xmm7 - xmm16`，即 t^8 系数为 **`-0.117939234`**。odd 部分与 range reduction 两者相同。
- 因此旧模型在 t 较大时产生 `2*0.117939234*t^8` 的误差。x=38 M 的 t=0.487343192：`2*0.117939234*t^8 = 7.50529e-4`，与实测 even 差 `7.50527e-4` 一致；换算 u 误差 `≈0.0627`，正是复核报告的 0.063。
- 复核数字复现：review newcases 上旧/新 u 最大差 **0.0626831**，`>0.01` 的通道 **7/192**；旧模型 `fast_ln` 在 review newcases 的 x 上对 `np.log` 最大 ln 误差 **7.50e-4**（u 约 0.0627）；在 200k 网格上旧模型最大 ln 误差 **9.22e-4**（u 约 0.077）；新模型在 review newcases 上最大 ln 误差 **9.02e-7**。在 P0-3b 新 64 case 上旧/新 u 最大差 **0.0659180**（23/192 >0.01）。
- 旧模型在常规域仍 0 残差，是因为误差量级（≤8.7e-6 IPT）不足以改变常规 case 的 j/idx/z；在近整数 u 边界才暴露。

### 2.4 JIT fast_ln 与 np.log 的差异

`[官方实测]`

- 在 200,000 个 x（c∈[1e-6,10000] 与 x∈[1,2] 密采样）上：kernel-A `fast_ln` 对 `np.log` 最大 ln 误差 **9.9677e-7**，对应 u 最大误差 **8.321e-5**（`data/ln_error.json`）。
- 15 个 `frac_codes` 上 JIT u 对真值 u 最大差 **5.660e-5**，与复核报告 `≤5.7e-5` 一致。
- 因此模型目标不是 `np.log`，而是 JIT 的 8 阶多项式；`input_exact_v2` 已与 JIT u 逐位一致。

## 3. 精确 fast_ln/u 的实现与验证

`input_exact_v2.py`（相对 `input_exact.py` 的改动）：

1. `fast_ln` 改为 kernel-A 的 8 阶多项式、常量与 FMA 顺序；`0x5044=0.199806675` 按广播参与 odd 链。
2. 回退条件改为字面 `frac(u)<=1e-4 OR frac(u)>=0.9999`（float32 比较；`frac=u-trunc(u)`，`trunc(u)<1024` 否则 0）。
3. LUT2 反演逻辑不变（P0-3a/复核已确认）；`idx==1024` 置 frac=0、`den==0` 置 frac=0，最终 clamp 0..1024（`[源码推导]`，本域不可达/未单独触发）。

验证（`[官方实测]`）：

| 集合 | 来源 | 旧模型 max\|Δ\| / 非零 | **v2 max\|Δ\| / 非零 / bit-diff** |
|---|---|---|---|
| regular64 | P0-3a | 0 / 0 | **0 / 0 / 0** |
| review_new64 | P0-3a review | 0 / 0 | **0 / 0 / 0** |
| review_frac64 | P0-3a review | 8.68e-6 / 11 | **0 / 0 / 0** |
| review_mf64 | P0-3a review | 0 / 0 | **0 / 0 / 0** |
| **p0_3b_new64** | 本次新 64 边界/随机 | 8.68e-6 / 16 | **0 / 0 / 0** |

- 捕获 u/x：review_frac64 384 个 x/u **0 不一致**、192 个最终 z **0 不一致**；p0_3b_new64 384 个 x/u **0 不一致**、192 个 z **0 不一致**（`data/trace_u_frac.json`、`data/trace_u_new.json`）。
- 常量池/表/矩阵再次独立核对：LUT0/LUT1/LUT2 前缀与 `data/*.npy` 全等，`rgb2xyz/xyz2lms/ipt` 精确 float32 全等。

## 4. 回退条件验证

`[官方实测]`+`[源码推导]`

- 掩码指令：S = `0xd06 vcmpleps(frac,1e-4)` / `0xd0f kshiftrb` / `0xd15 kmovd` / `0xd19 or` / `0xd54 kmovd` / `0xd58 vmovss{k1}=z0`；L = `0xd06 k0 lane0` / `0xd7b kmovd` / `0xd7f or` / `0xdbf kmovd` / `0xdcc vmovss{k2}=z0`；M = `0xdc3 vcmpleps(xmm15,1e-4)` / `0xdd2 vcmpleps(0.9999,xmm15)` / `0xe1e korw` / `0xe22 vmovss{k3}=z0`。
- 掩码捕获：review_frac64 192 个通道 **0 不一致**（每通道 11 次回退）；p0_3b_new64 192 个通道 **0 不一致**，且包含 L-only / M-only / S-only 混合模式（各 4 例）。
- 关键例：

| case | c / u / frac | JIT 掩码 L,M,S | 是否回退 | z0 | 捕获 z |
|---|---|---|---|---|---|
| `(0,0,0)` | c=0, u=0, frac=0 | 1,1,1 | 是 | 6.8045349e-4 | 6.8045349e-4 |
| `(1098,1098,1098)` | c=0.006135, u=3.999923, frac=0.999923 | 1,1,1 | 是（c>0） | 15.6049109 | 15.6049109 |
| `(2531,2531,2531)` | u=19.999397, frac=0.999397 | 0,0,0 | **否**（在阈值外） | 35.9530754 | 35.9522514（≠z0） |
| `(4266,4266,4266)` | u=52.999954, frac=0.999954 | 1,1,1 | 是 | 60.6006660 | 60.6006660 |
| `(39661,43965,52804)` | frac L/M/S = 0.999939/0.479858/0.965698 | 1,0,0 | 仅 L | L=608.948486 | L=608.948486 |
| `(38537,52939,35255)` | frac = 0.711426/6.10e-5/0.275635 | 0,1,0 | 仅 M | M=727.548035 | M=727.548035 |
| `(3067,36257,17895)` | frac = 0.229675/0.502747/6.10e-5 | 0,0,1 | 仅 S | S=285.396973 | S=285.396973 |

- 结论：JIT 回退条件就是 `frac(u)<=1e-4 OR frac(u)>=0.9999`，**不是** `idx<0` 或 `x<=1`；c=0 与 c>0 近整数 u 均回退；L/M/S 使用同一条件。`(2531)` 的 frac=0.999397 在阈值外且不回退，反证阈值是字面 1e-4/0.9999，而非“任意近整数”。
- 通道归属修正：scalar fast_ln = M，2-lane = [L,S]；复核报告的 S 掩码对应 2-lane lane1，L 掩码为 lane0，M 掩码在 scalar 路径。数值结论不变，归属以本次捕获为准。

## 5. pre-tone IPT 残差

见 §3 表。所有 5 个集合、320 个 case：`input_exact_v2` 的 pre-tone IPT 与 GDB 捕获 **逐位相同（0.0；0 bit-diff）**。其中：
- `review_frac64` 是原 11/64 失败集，现 0/64；
- `p0_3b_new64` 是本次新增 64 个随机/边界 RGB16（含 c=0、c>0 近整数 u、阈值外近整数、L/M/S 单独回退、极值/高饱和、近黑、随机），现 0/64。
- 新 64 case 清单与每通道 u/frac/回退标记见 `inputs/newcases.json`；输入 TIFF sha256 `6dcbd6346d127f5640a7dafa7d74324377907c617f8a6fba53aeb0cc77d2220d`。

## 6. 端到端

`input_exact_v2`（或 GDB 捕获 A）+ `work/reverse_lut/cm_offline_lut.py` 的已验证 P/T 阶段 + `work/reverse_tone/cm_offline_tone.py: tone_map`，与 cm_offline RGB16 比较（`[官方实测]`）：

| 测试集 | XML | modelA max LSB / 非零 | capA max LSB / 非零 | 旧模型 max LSB / 非零 |
|---|---|---|---|---|
| p0_3b_new64 | neutral | **0 / 0** | **0 / 0** | 3 / 5 |
| p0_3b_new64 | L2 lift0.4+gamma0.4 | **0 / 0** | **0 / 0** | 3 / 6 |
| review_frac64 | neutral | **0 / 0** | — | 0 / 0 |
| review_frac64 | L2 lift0.4+gamma0.4 | **0 / 0** | — | **1 / 2** |
| review_new64 | neutral | **0 / 0** | — | 0 / 0 |
| review_new64 | L2 lift0.4+gamma0.4 | **0 / 0** | — | 0 / 0 |

- 参考输出 sha256：newcases neutral `fdc12407…`、L2 `73628bc0…`；frac neutral `00adc88d…`、L2 `fb4e4488…`。
- 旧模型在 `frac64 + L2` 上 2/64 出现 1 LSB、在新 64 上最多 3 LSB，说明该边界缺陷有实际像素级影响；v2 修复后全部 0 LSB。
- 负对照（tone 模块自带 `lut_sample` 域外缩放错误）复核报告已给出，本次未重复；端到端均使用已验证 LUT/P/T 阶段。

## 7. 对 P0-3a review 两条新发现的判定

| 发现 | 判定 | 依据 |
|---|---|---|
| JIT 回退条件是 `frac(u)<=1e-4 OR >=0.9999`，不是 `idx<0`/`x<=1`；c>0 近整数 u 也回退 | **confirmed** | 反汇编常量/掩码指令 + frac64/new64 掩码 0/192 不一致 + c=0、c>0、L/M/S 混合例 + 阈值外 `(2531)` 反证 |
| `input_exact.fast_ln` 与 JIT 不等价（u 最大差 0.063；frac64 11/64 不一致） | **confirmed** | 旧/新 u 最大差 0.0626831（7/192 >0.01）；旧 frac64 11/64 max 8.68e-6；根因为 kernel-B t^8 符号；新模型逐位一致 |

## 8. 未确认 / 异常项

1. `[尚未确认]` kernel-B 的 fast_ln 精确求值/range reduction 未解码；只确认其常量块 `0x5080..0x50a8` 是 P0-3a 系数的来源。kernel-A 结论不受影响。
2. `[尚未确认]` `idx==1024`、`den==0` 分支只从反汇编推导，未在测试中触发（z0≤930.91，idx≤931；den==0 仅 c=0，已由 frac 回退覆盖）。
3. `[尚未确认]` 仅测 target 1、neutral 与一个非中性 L2（lift=0.4、gamma=0.4）；其他 L1/L2/target 未测。
4. `[尚未确认]` kernel-A 每行执行两遍（复核报告已注意）；未追查原因，与本任务无关。
5. 无其他异常：所有测试集 pre-tone 0.0、端到端 0 LSB；未发现 v2 与捕获不一致的 case。

## 9. 可复现材料

| 路径 | 说明 |
|---|---|
| `input_exact_v2.py` | 精确模型（kernel-A fast_ln/u + frac 回退） |
| `inputs/newcases.tif` / `inputs/newcases.json` | 新增 64 边界/随机 case（含每通道 u/frac/回退/z） |
| `scripts/gen_newcases.py` | 生成新 case（固定 seed） |
| `scripts/verify_existing.py` / `verify_new.py` | 对 5 个捕获集的 pre-tone 比较 |
| `scripts/cmp_trace_u.py` / `cmp_trace_new.py` / `cmp_steps.py` | u/x/z/回退掩码/fast_ln 中间量比较 |
| `scripts/rootcause.py` / `ln_error.py` / `report_tables.py` | 根因量化、ln 误差、报告表格 |
| `scripts/e2e_v2.py` / `e2e_generic.py` | 端到端 neutral/L2 |
| `scripts/make_results.py` | 生成 `results_p0_3b.json` |
| `gdb/capture_new.gdb` | 新 case 的 A 输出捕获 |
| `gdb/trace_u.gdb` / `trace_u_new.gdb` | u/x/z/掩码捕获 |
| `gdb/trace_steps.gdb` | fast_ln 中间量捕获 |
| `gdb/trace_masks_frac.gdb` | frac64 回退掩码捕获 |
| `logs/gdb_*.log`、`logs/ref*.log` | GDB 与 cm_offline 日志 |
| `data/constpool_live.bin`、`constpool_map.json`、`fast_ln_disasm.txt` | 常量池与反汇编证据 |
| `data/trace_*.json`、`data/cap_new/` | 捕获数据 |
| `data/rootcause*.json`、`ln_error.json`、`verify_*.json`、`e2e_*.json` | 机器可读结果 |
| `results_p0_3b.json` | 汇总结果 |
| `SHA256SUMS` | 全部文件哈希 |

复现顺序（在 `work/v1_2/p0_3b_input/` 下）：
```
python3 scripts/gen_newcases.py
gdb -batch -x gdb/capture_new.gdb --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/trace_u.gdb --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/trace_u_new.gdb --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/trace_steps.gdb --args /mnt/data/DV/extracted/cm_offline
gdb -batch -x gdb/trace_masks_frac.gdb --args /mnt/data/DV/extracted/cm_offline
python3 scripts/verify_existing.py
python3 scripts/verify_new.py
python3 scripts/cmp_trace_u.py
python3 scripts/cmp_trace_new.py
python3 scripts/cmp_steps.py
python3 scripts/rootcause.py
python3 scripts/ln_error.py
python3 scripts/e2e_v2.py
python3 scripts/e2e_generic.py inputs/newcases.json data/cap_new/a_full_planes.npy out/refNeutral.tif out/refLift.tif data/e2e_new_p0_3b.json
python3 scripts/e2e_generic.py /mnt/data/DV/work/v1_2/p0_3a_review/inputs/fraccases.json /mnt/data/DV/work/v1_2/p0_3a_review/data/frac/a_full_planes.npy out/refFracNeutral.tif out/refFracLift.tif data/e2e_frac.json
python3 scripts/make_results.py
```
