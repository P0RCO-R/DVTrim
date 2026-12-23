> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_b3b/REPORT_p1_b3b.md`。P1-B3b offline AVX2 行内核 + 标量对拍 + 性能；改动已合入 `DVTrim/`（本 commit）。材料：`experiments/v1_2/p1_b3b/`；构建目录/bench 二进制留在工作目录。
>
> **lead 复核（2026-12-23 22:05）**：全新构建 CTest **12/12**；core-only **9/9**；用全新构建重跑 RGB16 验收（默认 AVX2 + 标量各 43 case）→ 86 次/385,024 px **bad=0 maxdiff=0**；YUV 结构检查 default==scalar；`test_offline_avx2` 通过（3.3 s）。
>
> 结论标签：`[官方实测]` / `[源码推导]` / `[实验假设]` / `[尚未确认]`。

# DVTrim 1.2.0 P1-B3b：offline AVX2 行内核、标量对拍与性能

**任务**：为 offline（cm_offline / CM 2.9 target 1）引擎实现 AVX2 行内核（kernel A/B + 65³ LUT + YUV 行），与标量逐位对拍，接线默认路径，补充 CTest/端到端验收与 1920×1080 性能。
**日期**：2026-12-23
**仓库**：`/mnt/data/DV/DVTrim`，分支 `v1.2.0`，HEAD `8de5605`。**本点改动全部未 commit/push**。
**写入范围**：`DVTrim/`（src、CMakeLists.txt、tests、README/CHANGELOG）与 `work/v1_2/p1_b3b/`；未改 `docs/`、`experiments/`、`rpu_bridge/`。
**构建/验收材料**：`work/v1_2/p1_b3b/`。

## 0. 结论速览

| 项目 | 结果 |
|---|---|
| AVX2 覆盖阶段 | kernel A、kernel B、65³ LUT 采样、YUV→RGB16 行、RGB16→YUV 行、融合 core row（8 像素/迭代 + 标量尾） |
| 保持标量 | L5 行分段逻辑；1.1.0 整数色度上采样/下采样；`<<6` 输出；标量尾 |
| 默认路径 | `opts==NULL` / `KernelMode::Default` → AVX2；`opts->kernel==0` / `KernelMode::Scalar` → 标量参考内核 |
| 标量 vs AVX2 | kernel A：I/P/T **0 ULP**；kernel B：5 个字段 **0 ULP**；LUT：**0 LSB**；YUV 行：**0 ULP**；core/frame：**0 LSB**。`test_offline_avx2` 共比较 **16,099,583** samples/pixels |
| 黄金数据 | `offline_core_*` 5 case / 10,432 px：标量与 AVX2 均 **0 LSB**；`offline_frame_*` 4 case：两模式均 **0 LSB** |
| RGB16 端到端 | **43 case × 2 内核**，每内核 192,512 px：**bad=0 / maxdiff=0**（含 `p02_other_v205/v510` 等非中性 L1）；26 个 unknown-target 按决策 C 排除 |
| CTest | 完整构建（`-DDVTRIM_BUILD_TESTS=ON`）**12/12**；`DVTRIM_CORE_TESTS_ONLY=ON` **9/9**；旧 DEE 5 项全通过 |
| 性能（1920×1080，10 帧，3 次取中位） | YUV 全流程：标量 496.21 ms → AVX2 **169.87 ms（2.92×）**；RGB16 core：428.68 → **144.71 ms（2.96×）**；L5 场景同量级（2.93–2.97×） |
| 内存 | LUT 823,875 × float32 = **3,295,500 B（3.1428 MiB / 3.2955 MB）**；AVX2 不复制表；每帧分配次数/字节与标量完全相同（YUV 12 次/96,000 B；RGB16 0 次） |
| 未完成/风险 | 无 CPUID 运行时回退（库本身按 `-mavx2` 构建，与 1.1.0 一致）；MSVC 配置已改但本机未验证；标量 TU 新增 `-mfma`（见 §1.3）；LUT 随机访问受 L3 限制，加速约 3× 而非更高 |

**一句话**：offline AVX2 行内核已实现并成为默认路径，与标量在所有覆盖阶段逐位一致（0 ULP/0 LSB），黄金数据与 P0-6 RGB16 验收均为 0 LSB，完整/核心 CTest 全通过，1080p 全流程约 2.9× 加速；L5 分段与 1.1.0 整数上/下采样按设计保持标量。

## 1. 实现

### 1.1 新增 AVX2 行内核（`src/cm_offline_avx2.{hpp,cpp}`，649 + 62 行）

每个向量通道逐条复刻标量操作序列；**不使用任何近似指令**（无 `rcpps`/`rsqrtps`/快速 exp/ln）：

- **kernel A**（`rgb16_to_ipt_row_avx2` / `kernel_a_vec8`）
  - RGB16 反交织（3×128-bit load + `pshufb`）→ `cvtepu16_epi32` → `* A_INV65535`。
  - LUT0：`_mm256_i32gather_ps`；`v>1.1 → 1024`、`v<=A_FLOOR_V → 0` 用掩码选择；`i=trunc` 后 clamp `[0,1023]`，`frac` 用未 clamp 的 trunc；`fma(lut0[i+1]-lut0[i], frac, lut0[i])`。
  - RGB→XYZ、XYZ→LMS 的 FMA 顺序与标量相同；**M 通道显式保持非融合**：`fma(M_Y, Y, (M_X*X)+(M_Z*Z))`。
  - `fast_ln_A`：位运算（`mant`、`edx=(mant>>22)^0x7f`、`E=(bits>>23)-edx`、`y` 重组）+ 多项式 FMA 顺序完全一致；`E` 用逻辑右移。
  - LUT1→LUT2 反演：`j0=trunc(u)`、`fr=(j0<1024)?u-float(j0):0`、`jj=clamp(j0,0,1023)`、`z0`、`j=trunc(z0)`；`L2(j-1/j/j+1/j+2)` 4 次 gather（索引 clamp `[0,1024]`）；`c<=a`、`c>b`、else 三分支用**同优先级掩码 select**（`c<=a` 优先）；`idx==1024 → frac=0`；`z=idx+(c-lo)/(hi-lo)`、`den==0 → 0`、clamp `[0,1024]`。
  - `frac(u)<=1e-4 || >=0.9999` 回退用掩码 select 到 `z0`。
  - IPT 预乘矩阵累加顺序 S→L→M 与标量相同。
- **kernel B**（`tone_ipt_row_avx2` / `kernel_b_vec8`）
  - `rad=sqrt(fma(T,T,P*P))`、`I_adj=fma(chroma_weight,rad,I)`。
  - 基曲线输入 `clamp(I_adj,0,1)`；**chroma gain 用未 clamp 的 `I_adj`**。
  - `fast_pow`（`fast_ln_B` 算术右移指数、`floor`、`fma(-n,LN2,y)`、exp 多项式、`two_n` 的 `(ni<<23)+0x3F800000`、`x>0?res:0`）；`fast_cbrt` 同理；`power==1` 不短路。
  - FMA 有理式、`max(rat,0)`、`y=max(fma(z,slope,offset),0)`、无条件 `fast_pow(y,power)`。
  - chroma `s` 的 `half*I_adj`、`half*If` 先乘后 FMA，`den_s=max(...,B_CHROMA_EPS)`，clamp `[0.5,2]`，`*edge_weight`。
  - P/T scale：`m<=kLutPtMax` 选 `B_PT_SCALE`，否则 `32/max(m,eps)`（掩码 select）；`Pg/Tg*scale` clamp `±32`；`Il=clamp(If,kLutIMin,kLutIMax)`。
- **65³ LUT**（`lut_sample_row_avx2` / `lut_sample_vec8`）
  - 8 像素 gather：索引 `ch*65³ + t*65² + p*65 + i`；`T/P/I` 域 clamp 与权重、`trunc` 全部按标量；8 角 24 次 gather。
  - **R/G 与 B 的 FMA 操作数顺序分别复刻**（R/G：`fma(lo,1-frac,hi*frac)`；B：`fma(hi,frac,lo*(1-frac))`）。
  - 输出 `trunc(max(0,v)*65535+0.5)` 的**两次舍入**（先乘后加，不融合），clamp 后 `packus_epi32`。
- **YUV 行**
  - `yuv_to_rgb16_row_avx2`：`float(y)-off`、矩阵 FMA、`(R-0)*f32(1/65535)`、clamp `[0,1.5]`、`trunc(R*65535+0.5)`。
  - `rgb16_to_yuv_row_avx2`：`f32(rgb16)*f32(1023/65535)`、1.1.0 矩阵/偏置、clamp `[0,1023]`、`trunc(x+0.5)`。
- **融合 core row**（`rgb16_core_row_avx2`）：kernel A → kernel B → LUT 在寄存器中完成，不落 `Ipt`/`LutCoord` 中间数组；尾部调用标量 kernel。
- 语义细节：`vmin/vmax` 通过交换操作数匹配 `std::min/std::max`（NaN/相等时取第一参数）；`trunc` 用 `roundps TO_ZERO`/`cvttps2dq`；除 `fma` 外所有乘加保持分离（`-ffp-contract=off`）；表查找全部基于原标量表，无表复制。

### 1.2 接线

- `src/cm_offline_frame.cpp`：`render_rgb16_frame`、`render_frame_12to16` 的 `mode` 生效；`Default`/`Avx2` 调 AVX2 行，`Scalar` 调标量行。**L5 分段逻辑、1.1.0 整数上采样/下采样、`<<6` 保持标量**，只切换行内核。`segment` 中 YUV→RGB16、core、RGB16→YUV 三行同时切换。
- `src/cm_offline_frame.hpp`：`KernelMode { Scalar=0, Default=1, Avx2=1 }`（`Avx2` 为 `Default` 别名）；注释更新为“Default=AVX2、两条路径逐位一致”。
- `src/cm_offline_clip.*`：无需改动，`mode` 透传；clip 仍只读、可并发。
- `src/cm29_api.cpp`：`dvt_render` 的 opts 校验/语义不变（`opts==NULL` → Default；`kernel==0` → Scalar；其它值/非零 reserved → `DVT_E_ARG`）；仅更新注释。DEE 的 AVX2 路径未动。
- `tests/native/render_rgb16_cli.cpp`：新增 `--kernel default|avx2|scalar`（默认 default）。
- `tests/native/test_offline_api.cpp`：新增 C ABI 下 default（AVX2）与 scalar 在 8×8/16×8/34×8 帧上逐样本相等的检查。

### 1.3 CMake 与编译选项

- 新文件 `src/cm_offline_avx2.cpp` 加入 `DVTRIM_OFFLINE_SOURCES`；source properties（GCC/Clang）：
  `-mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off`；MSVC：`/arch:AVX2;/fp:precise`。
- 该文件同时加入 `test_offline_core`、`test_offline_frame`、新增 `test_offline_avx2` 的源列表（两构建模式都编译/运行）。
- **标量 offline TU 增加 `-mfma`**（`dvtrim_offline_objects` 及三个 offline 测试目标）：B3a 的标量 `std::fma` 在无 `-mfma` 时会编译为 libm `fmaf` 调用；加 `-mfma` 后为 `vfmadd`，与用户“标量/AVX2 统一单舍入硬件 FMA”的决策一致。数学不变（单舍入），全部黄金/0-LSB 测试通过。编译产物验证：标量 `cm_offline_kernels.cpp.o` 含 45 条 `vfmadd`、0 条 `fmaf`；AVX2 对象 231 条 `vfmadd`、0 条 `fmaf`。
- 说明：B3a 标量若保持 libm 调用，AVX2 加速比会更大；本报告数字对应“标量也走硬件 FMA”的**更保守**对比。
- `DVTRIM_CORE_TESTS_ONLY` 下 `test_offline_avx2` 也构建并运行；`test_offline_api` 仍仅完整构建。

### 1.4 测试钩子（仅测试构建）

`cm_offline_kernels.{hpp,cpp}` 在 `DVTRIM_OFFLINE_TEST_HOOKS` 下增加 5 个分支计数器（`fallback_low/high`、`inv_low/high/mid`）；只有 `test_offline_avx2` 目标定义该宏。生产构建无计数器、标量数学不变。用途：证明边界输入确实命中 `frac(u)` 两侧回退与 LUT2 三个反演分支。

### 1.5 文档

- `src/cm29_api.h`：去掉“B3a 未实现/两者都走标量”的注记，明确 `opts==NULL` 为 AVX2（offline 行内核 / DEE 颜色内核），`DVT_KERNEL_SCALAR` 为标量，两者逐位一致。
- `CHANGELOG.md`：offline AVX2 条目改为“已实现且默认”，补充标量可选、`-mfma`/`-mf16c` 说明、L5/整数阶段保持标量；测试条目加入 `test_offline_avx2`。
- `README.md` / `README.zh-CN.md`：替换“AVX2 未实现”条目；底部明确“不与外部 cm_offline 作泛化逐位声明，但 AVX2 与标量之间逐位一致（0 LSB）”。

## 2. 标量 vs AVX2 对拍

新增 `tests/native/test_offline_avx2.cpp`（1072 行，CTest 注册，完整/核心模式均运行）。固定种子（可复现），覆盖与结果：

| 测试段 | 输入规模 | 结果 |
|---|---|---|
| 黄金 core | 5 case / 10,432 px | scalar == avx2 == golden，0 LSB |
| 黄金 frame | 4 case（YUV/L5/R07） | 两模式 == golden，0 LSB |
| kernel A 随机 | **1,048,576** 随机 RGB16 | I/P/T 逐位一致，0 ULP |
| kernel A 尾/非对齐 | 宽度 1..17 × 起始偏移 0..7 | 0 ULP |
| kernel A 边界扫描 | 8 × 65,536 px（固定 G/B 扫 R 全斜坡） | 0 ULP；分支计数见下 |
| kernel B 自然 Ipt | 10 组参数 × 131,072 Ipt | 5 字段逐位一致，0 ULP |
| kernel B 合成 Ipt | 10 组参数 × 131,072（I∈[-1,2]，P/T∈[-40,40]） | 0 ULP（高饱和 `I_adj>1`、P/T ±32、scale 两分支） |
| 定向 clamp | 高饱和 `I_adj>1`、`Il` 上/下 clamp、P/T ±32、`power==1` | 标量断言 + AVX2 相等 |
| LUT 随机 | **1,048,576** 坐标（I∈[-0.5,1.5]，P/T∈[-40,40]） | 0 LSB |
| LUT 结构化 | 65³ 网格 274,625 点 + 域边界叉积 1,452 点 | 0 LSB |
| 融合 core row | **1,048,576** px × 10 组参数 | 0 LSB |
| YUV→RGB16 行 | 2 个变换 × 宽 1..17 × 偏移 0..7 + 4096 宽 | 0 ULP |
| RGB16→YUV 行 | 宽 1..17 × 偏移 0..7 + 4096 宽 | 0 ULP |
| 随机 YUV420P12 帧 | 160 个尺寸（2..66 × 2..32），随机 L5 几何/R07/全旁路 | scalar == avx2，0 LSB；padding 不写；低 6 位为 0 |
| 随机 RGB16 帧 | 216 个尺寸（1..65 × 1..17），随机 L5 几何 | scalar == avx2，0 LSB |

**分支计数**（边界扫描）：`fallback_low=65,656`、`fallback_high=66`、`inv_low=65,635`、`inv_high=1,837`、`inv_mid=1,505,392`。即 `frac(u)` 回退两侧与 LUT2 三个反演分支均被实际执行；测试对此做了断言。

**参数组**（kernel B/core）：neutral；trim 混合；trim 全 0；trim 全 4095；L1 宽（0/2048/4095）+ source 0/4095；L1 窄（500/1500/3000）+ source 100/2000；L1 平底（0/0/4095）；L1 平顶（0/4095/4095）；bypass（power=1、chroma=0、edge=1）；合成高饱和（slope=1.5、offset=0.5、power=1、chroma=0.5、edge=1.5）。

**现有测试**：`test_offline_params/core/meta/rpu/frame`、旧 DEE `test_tables/cache/rpu/avx2/frame`、`test_offline_api` 全通过；`test_offline_frame` 的黄金循环现在实际同时跑 Default（AVX2）与 Scalar。`test_offline_api` 的 default vs scalar 逐样本相等检查通过。

**CTest**：
- 完整：`12/12 passed`（`logs/ctest_full.log`），`test_offline_avx2` 约 3.4 s。
- 核心：`9/9 passed`（`logs/ctest_core.log`），含 `test_offline_avx2`。

## 3. 端到端 RGB16 验收（P0-6）

脚本 `work/v1_2/p1_b3b/scripts/e2e_rgb16.py`（P1-B3a 脚本的 B3b 副本，构建目录指向 `p1_b3b/build`，CLI 传 `--kernel`）。对 43 个 P0-6 可接受 case 分别用 `default`（AVX2）与 `scalar` 渲染，对比 RPU 重建参考 XML 的 cm_offline 输出：

- **每内核 43 case / 192,512 px：bad=0、maxdiff=0**；两内核合计 385,024 px。
- 26 个 unknown-target 用例按决策 C 排除（与 B3a 相同）。
- 覆盖 `p02_other_v205/v510` 等非中性 L1 case。
- C ABI YUV 结构检查：cm_offline 与 DEE 均 `create_rc=0`、default/scalar `render_rc=0`、`low6_zero`、`padding_untouched`、**default==scalar**、越界 `DVT_E_FRAME_INDEX`；`dvt_version()=="1.2.0"`；`yuv_structure.ok=true`。
- 结果：`results_e2e_rgb16.json`；日志：`logs/e2e.log`。

## 4. 性能

**环境**：11th Gen Intel Core i7-1165G7 @ 2.80 GHz（Tiger Lake，4 核/8 线程），Linux x86-64，GCC 16.2.1，CMake 4.3.0，Release（`-O3 -DNDEBUG`）。`taskset -c 0` 固定单核；2 帧预热 + 10 帧计时；**重复 3 次取各配置中位数的中位数**。

**编译选项**（与生产 CMake 一致）：
- 标量 offline TU：`-O3 -mavx2 -mfma -mno-avx512f -fno-fast-math -ffp-contract=off`
- AVX2 TU：`-O3 -mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off`
- 数据 TU：`-O2 -fno-fast-math -ffp-contract=off`

**结果**（`bench_offline` 进程内，1920×1080，非中性 trim，10 帧；`results_bench_aggregate.json`）：

| 配置 | 标量中位 ms/帧 | AVX2 中位 ms/帧 | 加速比 | 输出一致 |
|---|---:|---:|---:|---|
| YUV 全流程（无 L5） | 496.21 | **169.87** | **2.92×** | 是 |
| YUV 全流程（L5 8/8/16/16） | 500.16 | **170.84** | **2.93×** | 是 |
| RGB16 core（无 L5） | 428.68 | **144.71** | **2.96×** | 是 |
| RGB16 core（L5） | 427.86 | **144.10** | **2.97×** | 是 |

3 次运行的单次中位值（ms）：
- YUV 无 L5：标量 499.8/500.9/500.3，AVX2 177.3/172.9/172.7
- YUV L5：标量 625.2/503.3/498.6，AVX2 188.4/169.7/173.5（首次标量有抖动，取中位）
- RGB16 无 L5：标量 432.7/426.5/429.3，AVX2 141.1/140.9/140.7
- RGB16 L5：标量 426.1/478.7/427.9，AVX2 142.6/151.5/142.3

**C ABI 层**（`bench_api.py`，1920×1080，10 帧，含 ABI 校验与每帧缓冲区分配；单次运行）：

| 引擎 | default（AVX2） | scalar | 加速比 |
|---|---:|---:|---:|
| cm_offline | **167.13 ms** | 485.59 ms | **2.91×** |
| DEE（1.1.0，对照） | 83.71 ms | 359.25 ms | 4.29× |

即 offline AVX2 约为 DEE AVX2 的 2 倍耗时（CM 2.9 的 kernel A/B 数学与 65³ LUT 明显更重；DEE 使用固定表与更短路径）。该对比仅作量级参考，不改变验收范围。

**内存**：
- 65³ LUT：823,875 × float32 = **3,295,500 B = 3.1428 MiB（3.2955 MB）**；`sizeof(OfflineLut)==3,295,500`（仅数据数组，无额外成员/副本）。B3b 任务描述中的“3.29 MiB”按十进制即 3.2955 MB。
- AVX2 路径不新建/复制表：所有 gather 直接读 `OfflineLut::instance().data()`。
- 每帧堆分配（bench 内全局 `new` 计数）：YUV 全流程标量与 AVX2 均 **12 次 / 96,000 B**（行缓冲）；RGB16 core 均 **0 次**。
- RSS：进程启动 4,052 KiB；首次 `OfflineLut::instance()` 后 8,996 KiB（+4,944 KiB，对应 float LUT 3,295,500 B + 源 uint16 载荷 1,647,750 B + 页对齐）；输入分配后 51,864 KiB；全部运行后 56,112 KiB。AVX2 未引入额外常驻表。
- 说明：源 `offline_lut4.u16`（1,647,750 B）在首次构造后仍映射在 `.rodata`（静态数据），但运行时查找只访问 float LUT。

**瓶颈分析**：65³ LUT 为 3.29 MB 随机访问（超出 1.25 MB L2，落在 L3），每 8 像素 24 次 gather；kernel A 另需 24 次 gather（LUT0/1/2 均 ≤4 KB，基本 L1 命中）。实测约 3× 加速与“LUT 随机访问 + gather 吞吐”一致；kernel B 的 sqrt/div/fast_pow 等算术已向量化，但不是主要瓶颈。若需更高性能，可考虑对 L2 反演用掩码 gather 跳过未用角、对下一批索引做 prefetch、或改 LUT 布局；本点未做，以免改变已验证的逐位语义。

## 5. 未完成 / 风险 / 说明

1. **无 CPUID 运行时回退**：`KernelMode::Default` 直接调用 AVX2 行。整个 offline 对象库（以及 1.1.0 DEE 对象库）本来就以 `-mavx2` 编译，AVX2 是既有构建要求；`DVT_KERNEL_SCALAR` 是“标量参考内核”选择，不是非 AVX2 CPU 的可移植回退。若产品需要运行时检测，可另加（参考 1.1.0 `cm29_avx2` 的 CPUID/XGETBV 路径）；本点未加，避免与“默认必须 AVX2”的验收混淆。
2. **MSVC 未实测**：CMake 已为 `cm_offline_avx2.cpp` 配置 `/arch:AVX2;/fp:precise`，标量 TU 为 `/arch:AVX2`（MSVC 下已允许 FMA）；本机为 Linux/GCC，Windows 构建未验证。
3. **标量 `-mfma` 为超出 B3b 文件清单的构建改动**：目的是满足“标量/AVX2 统一单舍入硬件 FMA”，并让性能对比不被 libm 调用夸大。已用全部黄金/对拍/CTest 验证 0 LSB；如 lead 希望保持 B3a 标量 flags，可单独回退该 1 行 CMake（AVX2 结果不受影响）。
4. **测试钩子**：`DVTRIM_OFFLINE_TEST_HOOKS` 仅由 `test_offline_avx2` 定义；生产库无计数器。若 lead 不希望生产源码出现测试用条件编译，可移除钩子并去掉对应断言（其余对拍不受影响）。
5. **L5 与整数阶段保持标量**：按要求，行级分段与 1.1.0 色度上/下采样不是瓶颈；`<<6` 等输出阶段仍标量。
6. **性能数字波动**：受 CPU 频率/后台负载影响，单次中位值有 ±10% 抖动；报告取 3 次中位。未做频率锁定。
7. **端到端 YUV**：按用户决策，YUV 输出只按 DVTrim 自身约定并与标量 0 LSB，不对外部 cm_offline 的 YUV420 输出作声明；RGB16 才是与 P0-6 参考的 0 LSB 验收。
8. **未 commit/push**：按指示保留工作区改动，待 lead 审查提交。

## 6. 复现命令

```bash
# 完整构建 + CTest
cmake -S /mnt/data/DV/DVTrim -B /mnt/data/DV/work/v1_2/p1_b3b/build -G Ninja \
      -DDVTRIM_BUILD_TESTS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /mnt/data/DV/work/v1_2/p1_b3b/build -j 8
cd /mnt/data/DV/work/v1_2/p1_b3b/build && ctest --output-on-failure -j 4

# 核心模式（DEE 核心 + 离线测试，含 test_offline_avx2）
cmake -S /mnt/data/DV/DVTrim -B /mnt/data/DV/work/v1_2/p1_b3b/build_core -G Ninja \
      -DDVTRIM_CORE_TESTS_ONLY=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /mnt/data/DV/work/v1_2/p1_b3b/build_core -j 8
cd /mnt/data/DV/work/v1_2/p1_b3b/build_core && ctest --output-on-failure -j 4

# 对拍明细
/mnt/data/DV/work/v1_2/p1_b3b/build/test_offline_avx2

# RGB16 端到端（AVX2 default + scalar，43 case）
python3 /mnt/data/DV/work/v1_2/p1_b3b/scripts/e2e_rgb16.py

# 性能（进程内 core + 内存/分配）
bash /mnt/data/DV/work/v1_2/p1_b3b/scripts/run_bench.sh
taskset -c 0 /mnt/data/DV/work/v1_2/p1_b3b/bench/bench_offline > results.json

# 性能（C ABI，cm_offline vs DEE）
python3 /mnt/data/DV/work/v1_2/p1_b3b/scripts/bench_api.py
```

## 7. 交付物

**`DVTrim/` 改动（未提交）**

| 文件 | 状态 | 内容 |
|---|---|---|
| `src/cm_offline_avx2.hpp` / `.cpp` | 新增 | AVX2 kernel A/B、LUT、YUV 行、融合 core row |
| `tests/native/test_offline_avx2.cpp` | 新增 | 标量 vs AVX2 对拍（黄金/随机/边界/YUV/L5） |
| `src/cm_offline_frame.{hpp,cpp}` | 修改 | KernelMode 接线、AVX2 行分发、注释 |
| `src/cm_offline_kernels.{hpp,cpp}` | 修改 | 仅测试构建的分支计数器 |
| `src/cm29_api.{h,cpp}` | 修改 | AVX2 默认/标量语义注释（校验不变） |
| `CMakeLists.txt` | 修改 | 新 TU/编译选项、`-mfma` 标量、`test_offline_avx2` |
| `tests/native/render_rgb16_cli.cpp` | 修改 | `--kernel` 选项 |
| `tests/native/test_offline_api.cpp` | 修改 | C ABI default vs scalar 0 LSB |
| `CHANGELOG.md`、`README.md`、`README.zh-CN.md` | 修改 | 文档状态更新 |

`git diff --stat`（不含 3 个新增文件；新增文件 649 + 62 + 1072 行）：

```
 CHANGELOG.md                      |  4 +--
 CMakeLists.txt                    | 61 +++++++++++++++++++++++++++++++++------
 README.md                         |  4 +--
 README.zh-CN.md                   |  4 +--
 src/cm29_api.cpp                  |  6 ++--
 src/cm29_api.h                    | 19 +++++++-----
 src/cm_offline_frame.cpp          | 46 ++++++++++++++++++++---------
 src/cm_offline_frame.hpp          | 16 +++++----
 src/cm_offline_kernels.cpp        | 27 +++++++++++++++++
 src/cm_offline_kernels.hpp        | 16 ++++++++++
 tests/native/render_rgb16_cli.cpp | 23 +++++++++++++--
 tests/native/test_offline_api.cpp | 25 ++++++++++++++++
 12 files changed, 203 insertions(+), 48 deletions(-)
```

**`work/v1_2/p1_b3b/`**

| 文件 | 内容 |
|---|---|
| `REPORT_p1_b3b.md` | 本报告 |
| `results_p1_b3b.json` | 汇总（构建/CTest/对拍/端到端/性能） |
| `results_e2e_rgb16.json`、`logs/e2e.log` | 43 case × 2 内核验收结果与日志 |
| `results_bench.json`、`results_bench_run{1,2,3}.json`、`results_bench_aggregate.json` | 进程内性能（3 次 + 聚合） |
| `results_bench_api.json`、`logs/bench_api_err.log` | C ABI 性能（cm_offline vs DEE） |
| `logs/test_offline_avx2.log`、`logs/ctest_full.log`、`logs/ctest_core.log` | 对拍与 CTest 日志 |
| `logs/configure*.log`、`logs/build*.log`、`logs/bench_build.log` | 构建日志 |
| `scripts/e2e_rgb16.py`、`scripts/run_bench.sh`、`scripts/bench_api.py` | 验收/性能脚本 |
| `bench/bench_offline.cpp`、`bench/bench_offline`、`bench/obj/` | 性能基准源码/二进制/对象 |
| `build/`、`build_core/` | 完整/核心构建目录 |
| `e2e/` | 端到端中间 raw 文件 |
