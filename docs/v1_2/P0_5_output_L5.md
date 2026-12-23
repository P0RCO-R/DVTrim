> **仓库记录说明**：本报告来自另一会话的 P0-5 spec-only 审计（`work/p0_5_output_l5_audit/`）。只读审计 1.1.0 输出链（RGB→YUV420P16）与 L5 集成；未改生产源码。材料（`ROOT_REVIEW.md`、`DATAFLOW.md`、`TEST_MATRIX.md`、`REPRODUCE.md`、`SHA256SUMS`、`scripts/`、`logs/`）已提交在 `experiments/v1_2/p0_5/`。
>
> 结论标签：【源码事实】/【文档事实】/【实测】/【源码推导】/【假设】/【未确认】。

# P0-5 spec-only 审计：DVTrim 1.1.0 输出链（RGB→YUV420P16）与 L5 集成

- 日期：2026-12-23（UTC 11:14–11:35 左右完成）
- 写范围：仅 `work/p0_5_output_l5_audit/`（`REPORT.md`、`REPRODUCE.md`、`DATAFLOW.md`、`TEST_MATRIX.md`、`scripts/`、`logs/`）
- 只读对象：`DVTrim/` 的 `src/`、`DVTrim.py`、`docs/`、`tests/`、`scripts/gen_cm29_fixed.py`
- **未改** `DVTrim/src`、`DVTrim.py`、构建配置、`DVTrim` 正式文档；**未 commit、未 push**。
- 审计开始 HEAD：`35b8ad6`（v1.2.0）；审计过程中 lead 新增 `328be29`、`1e33c10`（只改 docs/experiments），
  `git diff v1.1.0 -- src DVTrim.py` 仍为空，所有被审计源码与 v1.1.0 tag 逐字节相同。

**结论边界（先说）**：本报告只回答“1.1.0 的输出阶段与 L5 现在如何工作、把新 cm_offline RGB16
后端接到这条输出路径需要什么接口/会碰什么冲突”。**不声称也不隐含**: 外部 cm_offline 的 YUV420
输出与 DVTrim YUV 输出 bit-exact。用户确认的验收口径就是 **RGB16 0 LSB、YUV 允许偏差**，且
cm_offline 的 YUV420 TIFF 输出早前已被证实不是真 4:2:0（见 §2 文档事实）。本报告不是
cm_offline L5 行为的新逆向；没有做 `cm_offline` 运行。

---

## 0. 结论摘要（逐条带证据类型）

| # | 结论 | 证据类型 |
|---|---|---|
| 1 | 1.1.0 的 RGB→YUV、量化和 4:2:0 下采样全部嵌在 `color_row_impl` + `render_frame_12to16` 里，**没有独立 output-stage 函数** | 【源码事实】`src/cm29_color.cpp:320-347`、`src/cm29_frame.cpp:253-321` |
| 2 | 输出矩阵 = 由 BT.709 primaries/D65 推得的 `Kr=0.2126390059, Kg=0.7151686788, Kb=0.0721923154` 按 10-bit limited 的 `876/1023`（Y）、`896/1023`（C）缩放；存储的 float32 常数与该公式最大差 `1.16e-8`；用 4 位小数 Kr/Kg/Kb 的“常规”写法会差 `3.34e-5` | 【源码推导+实测】`logs/check_output_math.log`、`logs/probe_fixed_matrix.log` |
| 3 | 固定输出常量（bit pattern 解码）：`rgb_to_yuv` 3×3 见 §3.2，`out_scale=1023`, `out_off=0`, `y_off_out=64`, `u_off_out=512`, `v_off_out=512`, `out_min=0`, `out_max=1023` | 【源码事实+实测】`scripts/gen_cm29_fixed.py:132-152`, `src/cm29_fixed.hpp:48-101`, 探针 log |
| 4 | 精确运算顺序是：`R/G/B = fma(RGB, 1023, 0)` → 3 次乘/FMA 的 Y/U/V → 分别 `+64/+512/+512` → clamp `[0,1023]` → `+0.5f` → trunc → 10-bit 代码（**量化在色度下采样之前**，4:4:4 每像素先量化） | 【源码事实】`src/cm29_color.cpp:320-347`、`src/cm29_color.cpp:106-113` |
| 5 | 色度下采样是对 **全帧** 4:4:4 10-bit U/V 做 H 9-tap → clamp 10-bit → V 12-tap → clamp → `<<6`；**H 的 `>>12` 截断夹取在随机样本上会 bind**（4/2048 随机样本、32/256 脉冲样本）；边缘是 replicate，不是 zero pad | 【源码事实+实测】`src/cm29_frame.cpp:136-151,235-251`、`logs/chroma_clamp_binding.log` |
| 6 | 输出的全部平面是 `code10<<6`，低 6 位恒为 0；无 dither、无 range stretch；`YUV420P16` 只是 10-bit 容器 | 【源码事实】`src/cm29_frame.cpp:248-249,299-303`、`docs/V1_1_SPECIFICATION.md:16` |
| 7 | L5 的语义是：active rectangle 内跑完整 tone；**区外不是黑填/裁剪/复制**，而是同一颜色转换仅旁路第 7 步 L2 tone（`If=I,Pf=P,Tf=T`）；之后**全帧** chroma 下采样，所以 margin 色度会漏进 active 区约三个色度样本 | 【源码事实+文档事实】`src/cm29_frame.cpp:266-297`、`docs/V1_1_DECISIONS.md:5-16` (R01)、`src/cm29_frame.hpp:39-63` |
| 8 | L5 几何用原始 luma 坐标、不做奇数取偶；`has_l5` 时空 active 区在写任何输出前 `invalid_argument`；`has_l5=false` 时即使结构里存了非零 offsets 也完全忽略 | 【源码事实】`src/cm29_frame.cpp:169-183` |
| 9 | 宽 W≥8 有 R07 右缘 tone-active 修正：`R_eff=max(R,min(R+(-W)%8,8))`（只影响 tone 分段，不裁像素）；W<8 用原始 R；`has_l5=true` 的全零 L5 在 W%8!=0 时也会因此产生 margin | 【源码事实】`src/cm29_frame.cpp:184-195`，实测表见 §4.3 |
| 10 | 1.1.0 的 `select_trims` 在 `has_l5=false` 时把 `trim_offset>2048` 夹到 2048；这是 DEE 1.1.0 策略，新 cm_offline 直接 L2 公式没有这个夹取（lead 的 P1_design 也列为未确认）；它属于“L5 是否存在”对参数选择的副作用，**不是输出阶段** | 【源码事实+文档】`src/cm29_tables.cpp:479-486`、`docs/v1_2/P1_design.md:37,370-373` |
| 11 | 复用列表：输出矩阵步骤 12/13、色度降采样/12 行 ring、`<<6` 写回、几何校验/行分段（含 R07）、`check_plane`/stride 合同、C ABI/VS 封装与 props 都可复用；**不能**整行复用 `color_row_scalar`（它已经做了 BT.1886） | 【源码推导】§6 |
| 12 | 主要冲突：新 RGB16 已是 gamma-encoded（BT.709/BT.1886）→ 必须删去 1.1.0 第 11 步 BT.1886；RGB16→float32 归一化顺序未钉死（3 种写法在 200k 随机输入上各差 2–3/600k 个 10-bit 样本）；新数学下的 L5 bypass 语义**未定义/未确认**；R07 tail 是否沿用未确认 | 【源码推导+实测+未确认】§6, §7 |

---

## 1. 证据标签约定

- 【源码事实】= 直接读 `DVTrim/` 当前源码；带文件:行号。
- 【文档事实】= `DVTrim/docs/` 中已有陈述（可能来自官方实测，不是本次重新验证）。
- 【实测】= 本次轻量本地检查（纯算术、参考实现复算、已有 native 测试二进制），命令/日志在 `REPRODUCE.md` 与 `logs/`。
- 【源码推导】= 从源码/常数的直接推理。
- 【假设】= 给 lead 的接口/规格提案（不是现状）。
- 【未确认】= 证据不足、不能在本审计内闭合。

本审计不去重新逆向 `cm_offline`；所有关于 cm_offline 4:2:0 输出不可作基准的陈述均引用已有报告：
`DVTrim/docs/v1_2/experiments/YUV420_reference_review.md` 与
`work/yuv420_baseline/REPORT.md`、`work/rgb16_yuv420_reference/REPORT.md`（原有文件，不修改）。
本报告不把那些结论升级为“官方 cm_offline YUV 与 DVTrim YUV bit-exact”。

## 2. 必须保持的验收前提（引用，不是本次证明）

【文档事实】`DVTrim/docs/V1_2_PLAN.md:12,28,141-145`：

- 内部 RGB 以 cm_offline 的 RGB16 输出为基准，目标 0 LSB；YUV 转换允许偏差。
- 保持 DVTrim 的输出约定：BT.709、Limited、Chroma Left、10-bit 量化后 `<<6`。
- cm_offline RGB16 是 gamma-encoded target RGB（BT.709 BT.1886）；1.2.0 **不再做 BT.1886 编码**。
- cm_offline 的 YUV420 TIFF 输出存在半幅/采样不明确问题，不能作为全幅 420 基准。

【文档事实】`docs/V1_1_DECISIONS.md:5-16` (R01) 的 L5 语义来自官方 `dee_dv_renderer` 探针；
这是 1.1.0 DEE 路径的语义，不是 cm_offline CM 2.9 的语义。

## 3. 1.1.0 输出链（源码事实）

### 3.1 位置与调用路径

- 入口：`DVTrim()` → `ModifyFrame` selector → `_NativeClip.render()` → `dvt_render()` →
  `render_frame_12to16(...)`（`src/cm29_api.cpp:179-240`）。
- `dvt_render` 在 `opts==NULL` 时默认 `color_row_avx2` / `color_row_avx2_bypass`；
  `opts->kernel==DVT_KERNEL_SCALAR (0)` 时用 `color_row_scalar` /
  `color_row_scalar_bypass`（`src/cm29_api.cpp:195-208`）。
- 输出阶段的每一步都在 `color_row_impl<ToneMap>` 的最后（`src/cm29_color.cpp:320-347`），
  以及 `render_frame_12to16` 的逐行循环（`src/cm29_frame.cpp:253-321`）里。
  **不存在只做 `RGB→YUV` 或只做 `4:4:4→4:2:0` 的公开/文件级函数**：
  它们都在匿名 namespace 的局部函数里（`src/cm29_frame.cpp:18-153`）。
- AVX2 版本是逐行镜像（`src/cm29_avx2.cpp:246-272`），标量/AVX2 输出要求逐样本一致
  （`docs/V1_1_VALIDATION.md:75`；本次 `test_avx2` 复跑 0 mismatches）。

### 3.2 固定输出常量（从 `FIXED_SCALARS_DATA` / `FIXED_MATRICES_DATA` 位模式解码）

【源码事实】`scripts/gen_cm29_fixed.py:132-152`；`src/cm29_fixed.hpp:48-101,84-90`。

`rgb_to_yuv`（row-major，float32）：

```
  0.1820838451   0.6124024987   0.06181864068     (Y 行，和为 876/1023)
 -0.1003661677  -0.3375614882   0.4379276633      (Cb 行，和为 ~0)
  0.4379276633  -0.3977745175  -0.04015313461     (Cr 行，和为 ~0)
```

`out_scale=1023.0`, `out_off=0`, `y_off_out=64.0`, `u_off_out=512.0`,
`v_off_out=512.0`, `out_min=0.0`, `out_max=1023.0`
（解码：`0x447fc000=1023`, `0x42800000=64`, `0x44000000=512`）。

【源码推导+实测】用 BT.709 primaries + D65 推得的 `Kr=0.21263900587151036`,
`Kg=0.7151686787677559`, `Kb=0.07219231536073371`，按 10-bit limited
`sy=876/1023`, `sc=896/1023`：

```
M[0] = sy * [Kr, Kg, Kb]
M[1] = sc * [-Kr/(2(1-Kb)), -Kg/(2(1-Kb)), 0.5]
M[2] = sc * [0.5, -Kg/(2(1-Kr)), -Kb/(2(1-Kr))]
```

存储的 9 个 float32 与上式 `max|diff|=1.156e-8`（float32 舍入内一致）。
若随手用 4 位小数（0.2126/0.7152/0.0722）重算，`max|diff|=3.34e-5`；
在 200000 个随机 RGB16 上，这会改变 14 个 10-bit 码（该数值用 rint 演示，
**不是** 1.1.0 的 +0.5/trunc 实际路径；仅说明不能用舍入小数重推）。
详见 `logs/check_output_math.log`, `logs/probe_fixed_matrix.log`。
【源码事实】这些常量来自 DEE kernel-object 的 fixed-table 数据，**不是 cm_offline 的 65³ LUT**；
同名字段 `FixedTables::Scalars::{out_scale,...}` 的取用见 `src/cm29_color.cpp:320-341`。
**没有证据**说这个矩阵是“按 10-bit limited”推导出来的代码注释——这是本次从数值反推得到的等价性，
不是源码写明；按【源码推导+实测】标签使用。

### 3.3 精确运算顺序（步 12–13）

【源码事实】标量 `src/cm29_color.cpp:320-347`；AVX2 `src/cm29_avx2.cpp:246-272`；
`quantize()` `src/cm29_color.cpp:106-113`；AVX2 quantize `src/cm29_avx2.cpp:65-71`。

1. `Rv = std::fma(Rv, 1023.0f, 0.0f)`（Gv/Bv 同样）。此处 Rv/Gv/Bv 来自第 11 步
   `t_bt1886` 表的 float32（值域约 0..1）。
2. 3 次乘/FMA 完成 3 行矩阵：
   `Yf = Rv*M[0][0]; Yf=fma(Gv,M[0][1],Yf); Yf=fma(Bv,M[0][2],Yf)`（U/V 同）。
3. `Yf = Yf + y_off_out`，`Uf += u_off_out`，`Vf += v_off_out`（**单独的 add，不是 fma**）。
4. `Yf = vmax(vmin(Yf, out_max), out_min)`（U/V 同，注意 vmin/vmax 的 NaN/相等语义，
   `src/cm29_color.cpp:29-37`）。
5. `quantize(x)`：`trunc(x + 0.5f)` → `vcvttps2dq`（`trunc_i32`）→ 若 `<0→0`、`>65535→65535`
   → 写 uint16。因上一步已 clamp `[0,1023]`，实际输出就是 **10-bit 码 0..1023**。
6. 输出数组 `yo/uo/vo` 是 10-bit 4:4:4，然后才进入 chroma 环。

【源码事实】`out_scale` 的乘法由 `fma(...,1023,0)` 完成：1023 可精确表示、0 为加数，
结果与单独的 float 乘法同值；但**不要**在复刻代码中改成 `x/65535*1023` 之类别的写法。
【源码事实】AVX2 quantize 用 `_mm256_round_ps(add 0.5, TO_ZERO)` + `_mm256_cvttps_epi32` +
`_mm_packus_epi32`；与标量的 `quantize()` 要求一致（`docs/V1_1_VALIDATION.md` 的 AVX2 差分测试）。

### 3.4 10-bit 量化 → 下采样 → `<<6` 的时序与“有效位”

【源码事实】实际顺序是：

```
full 4:4:4 RGB16-ish float row (post-BT.1886 at 1.1.0)
  └─ step 12-13 → 10-bit 4:4:4 Y/U/V (逐个像素先量化到 10-bit)
        ├─ Y: yo[c] << 6 → 直接写 out.y 行（src/cm29_frame.cpp:299-303）
        └─ U/V: 水平 9-tap（在 10-bit 整数域，>>12）→ 12 行 ring
                → 垂直 12-tap（10-bit 整数域，(+256)>>9）→ clamp 10-bit
                → << 6 → 写 out.u/out.v 行（src/cm29_frame.cpp:235-251）
```

- **量化在 chroma 下采样之前**：`uo/vo` 是已经 10-bit 化的值；H/V 滤波器都在 0..1023 整数上做。
  不是“先下采样（float）再量化”；若新实现换顺序，会偏离“1.1.0 的输出约定”。
- **`<<6` 在最后写平面时**：Y 行在每行立刻 `<<6`；chroma 在垂直滤波完成、行发射时 `<<6`。
  没有“10-bit 量化后先 <<6 再下采样”的写法；那样会把下采样也算到 16-bit 域，不符。
- **有效位**：三平面低 6 位恒为 0；16-bit 容器只有 10-bit 有效精度，无 dither、无 range stretch。
  【文档事实】`docs/V1_1_SPECIFICATION.md:16`，`README.md` 的 Output 节。
- 本次独立 `test_frame`/`test_l5` 的 native 输出检查与 `tests/test_vs.py` 的 `v & 0x3F == 0`
  检查一致（见 §9）。

### 3.5 色度下采样滤波与边缘

【源码事实】`src/cm29_frame.cpp:21-26`（系数）、`136-151`（水平）、`235-251`（垂直/发射）。

- 水平 9-tap：`[11,47,-262,1228,2048,1228,-262,47,11]`，offsets
  `-7,-5,-3,-1,0,1,3,5,7`，中心在 `2k`（偶列共址 = left siting）。
- `acc >> 12`：**算术右移（Arithmetic shift）做截断**；随后 `clamp10(0..1023)`。
  该 clamp **不是 no-op**：【实测】随机 64×64 10-bit 平面 `4/2048` 样本越界
  （`-4..1036`）；全幅 2 列脉冲 `32/256` 样本越界（`-66..818`）。
  `logs/chroma_clamp_binding.log`。
- 垂直 12-tap：`[2,6,-16,-30,69,225,225,69,-30,-16,6,2]`，行 offsets
  `2r-5 … 2r+6`；`(+256)>>9`（等效 round-half-up 的定点写法），clamp 10-bit。
- 边缘：`clamp_idx` 把索引夹到 `[0,n-1]`（**复制边缘**，不是零填充）。
  `n=2*cw` 为水平长度；垂直 `height`。
- 顺序：**先水平后垂直**；水平结果先 clamp 到 10-bit 再进垂直（中间 10-bit 截断）。
  【文档事实】`docs/V1_1_DECISIONS.md:55-60` (R06) 与 `docs/ALGORITHM.md:23`。
- 下采样是**全帧**（`uo/vo` 是整行 width 的 4:4:4；不看 L5）。L5 分段只在颜色行前，
  下采样在之后（`src/cm29_frame.cpp:305-318`）。
- 12 行 ring：`kDownRing=12`；垂直窗需要 `2r-5..2r+6`（最多 12 行，加两侧 clamp）。
  每行 `lr % 12` 写水平结果；当 `produced >= min(2r+6, height-1)+1` 就 emit。
  【源码事实】`src/cm29_frame.cpp:229-230,306-320`。
- 对 `W=2`（cw=1）、`H=2`（ch=1）合法；全部索引 clamp 到 0。
- 色度相位：水平偶列共址 → Chroma Left；垂直以 2r/2r+1 之间为中心（居中，非 TopLeft）。
  【文档事实】`docs/V1_1_DECISIONS.md:55-60` R06 的“Left … 并非 TopLeft”。

### 3.6 输出缓冲区 / stride 合同

【源码事实】`src/cm29_frame.hpp:79-138`；`src/cm29_api.h:68-118`；`DVTrim.py:52-62`。

- 输入/输出均为 `dvt_frame_input`/`dvt_frame_output`：3 个 `uint16_t*`（y,u,v） +
  3 个 `size_t` byte stride。Python 的 ctypes `_DvtFrame` 用**同一个布局**同时投给输入和输出
  （注释：`DVTrim.py:52-62`: “P12 -> P16 keeps 16-bit planes”）。
- 尺寸：`width,height` 偶数且 `>=2x2`；`<= INT_MAX`（`src/cm29_frame.cpp:159-168`）。
- 校验：指针 2-byte 对齐；stride 偶数 bytes；`stride >= active row bytes`；
  `(rows-1)*stride+row_bytes` 不溢出；输入样本 `<=4095`（`src/cm29_frame.cpp:59-94`）。
- 输入不被修改；输出 padding 不被写；只写 active width 的样本（`src/cm29_frame.hpp:31-37`）。
- 内存：无全帧中间量；仅 O(width) 行缓冲 + `12*cw` 的 U/V ring
  （`src/cm29_frame.hpp:27-29`、`src/cm29_frame.cpp:220-230`）。
- 输出帧格式：`vs.YUV420P16`；输出 plane 布局是 VS 自带、独立 stride；封装不复制平面，
  直接传 `get_read_ptr`/`get_write_ptr`、`get_stride`（`DVTrim.py:206-239`）。

### 3.7 标量/AVX2 的差异与共同约束

【源码事实】两者各自独立实现相同步骤；avx2 有 `n_vec = width & ~7`，剩余宽度用
`color_row_scalar` 做 tail（`src/cm29_avx2.cpp:304-330` 的 `color_row_avx2_dispatch`）。
【实测】`build/v110-full/test_avx2` 复跑：`rows=2464 pixels_full=2546920
pixels_bypass=2544940 mismatches=0`。
【源码事实】浮点环境：`ScopedFpEnv` 保存/恢复调用者 FP 环境，启用 round-to-nearest-even、
关闭 FTZ/DAZ（`src/cm29_cache.hpp:37-48,66-67`；`src/cm29_frame.cpp:217`）。
【源码事实】编译选项要求 `-ffp-contract=off -fno-fast-math`（`src/cm29_frame.hpp:65-67`）。

## 4. L5 逐帧 active area：几何、映射、边界

### 4.1 数据来源与字段

- 【源码事实】`L5ActiveArea {offset_top, offset_bottom, offset_left, offset_right}` 是
  `uint16`；`FrameMetadata {has_l5, l5}`（`src/cm29_types.hpp:68-90`）。
- 【源码事实】`cm29_rpu.cpp:85-90` 从 bridge 字段复制；bridge 只取**第一个** L5
  （`rpu_bridge/src/lib.rs:126-132`；`src/cm29_rpu.hpp:82-85` 注释 “first L5 (v29)”）。
- 【源码事实】L5 不进入 `ToneCache::Key`（`src/cm29_cache.hpp:1-10,58-75`）；
  `ToneCache::make_key` 用到的是 `select_trims(frame)` 的返回值（L5 只通过
  `select_trims` 影响 trim_offset，见 §4.7）。
- 【源码事实】“逐帧动态 L5 不自动裁剪修正、不取偶、不向下传播”见
  `docs/V1_1_DECISIONS.md:12-16`, `docs/V1_1_SPECIFICATION.md:13`, `src/cm29_types.hpp:68-70`。

### 4.2 几何与合法性

【源码事实】`src/cm29_frame.cpp:169-183`：

- active rectangle（luma 坐标）：`rows [top, height-bottom)`, `cols [left, width-right)`。
  即 `top`/`bottom` 是**行数**，`left`/`right` 是**列数**。
- 合法性检查（只在 `has_l5` 时）：
  - `top >= height` → 空（无行）
  - `bottom >= height - top` → 空（等价 `top + bottom >= height`）
  - `left >= width` → 空
  - `right >= width - left` → 空（等价 `left + right >= width`）
  这些都在写任何输出之前 `throw invalid_argument`（`src/cm29_frame.cpp:177-182`）。
- 全零 L5（`has_l5=true`）合法，**不等于无 L5 的整个语义**（见 §4.5/§4.7）。
- 未做“自动裁掉黑边”：`has_l5` 的 offsets 原样使用（`docs/V1_1_DECISIONS.md:12-16`）。
- 用 `uint16` 存 offsets；`width,height` 是 `size_t`。若 offset 很大，验证将判空；不会回绕。

### 4.3 行分段与 R07 右缘

【源码事实】`src/cm29_frame.cpp:184-196`：

```text
if width >= 8:
    pad = (8 - (width & 7)) & 7          # = (-width) % 8
    widened = right + pad
    capped = min(widened, 8)             # 代码写成 (widened<8)?widened:8
    right_eff = max(right, capped)
else:
    right_eff = right
has_margins = (top | bottom | left | right_eff) != 0
```

- 【实测】`scripts/check_output_math.py` 打印的样例：W=1366, R=0 → 2；W=1918, R=0 → 2；
  W=128, R=0 → 0；W=10, R=0 → 6；W=6, R=0 → 0。完整表在 log。
- 【源码事实】该 `right_eff` 只改变**tone 生效区域**，**不丢列**。`docs/ALGORITHM.md:21` 说
  “for this decision only … no image pixels are dropped”。
- 行内分段（`src/cm29_frame.cpp:266-297`，`has_margins==true` 时）：
  1. 行在 `[0,top)` 或 `[height-bottom,height)` → 整行 `bypass_fn`。
  2. 否则若 `left >= width - right_eff` → 整行 bypass（避免无符号下溢；此时没有有效列）。
  3. 否则：`left` 列 width（若非 0）走 bypass → `inside_w = width-left-right_eff` 走
     `row_fn` → `right_eff` 列（若非 0）走 bypass。
- 【源码事实】`has_margins==false` → 整行直接 `row_fn`（没有额外调用开销）。
- **没有对奇数边界取偶**：上面的 `left`, `right_eff`, `inside_w` 都按 luma 像素精确到 1 列
  【文档事实】`docs/V1_1_DECISIONS.md:14`。
- **全零 L5 + W%8 != 0 的隐藏效果**（【源码推导】+实测）：`has_l5=true, l5=0`、`W=10` →
  `right_eff=6`，`has_margins=true`；于是最后 6 列是 bypass，输出**不等于**相同参数下
  `has_l5=false` 的结果（即使没有其它几何差）。W=8 倍数时 `pad=0` → has_margins=false，
  row 分段与 no-L5 相同（但 `select_trims` 仍可能不同，见 §4.7）。

### 4.4 L5 对亮度/色度映射的影响（核心）

【源码事实】`color_row_impl<ToneMap>`（`src/cm29_color.cpp:155-348`）：
`ToneMap=false` 时只把第 7 步的 `If,Pf,Tf` 换成 `I,P,T`，其余全部相同（step 1–6、8–13）。
即：

- **区外：YUV→RGB、PQ EOTF、RGB→LMS、PQ OETF、IPT 矩阵、IPT clamps
  （I∈[0,1], P/T∈[-0.5,0.5]）、IPT→LMS'→PQ EOTF→LMS→RGB、clamps、BT.1886、
  RGB→YUV 矩阵、+offsets/clamp/+0.5 量化 全部仍然执行**；
  只跳过 step 7 的 T1/T2/T3 与 luma/chroma 增益（DEE tone）。
- **区内**：完整 step 1–13。
- **非黑**：不是填黑、不是复制边缘、不是直接拼接（`docs/V1_1_DECISIONS.md:12`）。
- 因此 L5 对亮度的像素级影响只发生在 active rect；对色度还有“经全帧 downsample 的串扰”这条
  路径（见 §3.5 / §4.4 下）。
- **色度串扰**：downsample 用 `uo/vo` **整行**（以及相邻行）算，跨过 active/inactive 边界；
  margin 的 4:4:4 色度会被 9-tap/12-tap 卷进 inside 约 3 个 chroma 样本
  （【文档事实】`docs/V1_1_DECISIONS.md:10,14`：“U/V 差异会进入有效区约三个色度采样”）。
  所以即使像素在 active 内，其最终 chroma 也可能受区外样本影响。
- **颜色映射的全局性**：`has_l5` 不会改变输出尺寸、stride、色度相位或 `<<6`；它只改变
  tone 生效范围（按上述分段），之后全帧统一过滤。
- **是否影响“亮度映射/色度映射”**的精确语义要区分两个阶段：输出阶段（矩阵/量化/下采样）
  **完全不看 L5**；L5 全部作用在 tone 阶段（`ColorRowFn` 选择）。这是复用边界的关键。

### 4.5 动态切换 / 奇数边距 / 非 8 倍数宽 / 空有效区

- 【源码事实】动态：`FrameMetadata` 是逐帧的；函数无跨帧 L5 状态；每次渲染用
  `frame.has_l5 / frame.l5`（`src/cm29_frame.hpp:120-122`，`src/cm29_frame.cpp:171-183`）。
  `docs/V1_1_DECISIONS.md:10`：四帧动态 L5 与对应固定 L5 逐字节相同。
- 【源码事实】输出行为不依赖 frame 序号或前一帧；`ToneCache` 不含 L5（§4.1）。
- 【源码事实】奇数边距：见 §4.3（按 luma 像素精确；`left`, `right_eff`, `top`, `bottom` 都是整数）。
- 【源码事实】宽非 8 倍数：见 §4.3 的 `pad` 公式；`W<8` 保留原始 R。`docs/V1_1_DECISIONS.md:64-68`
  （R07 的续验）有官方 27/27 非对齐尺寸对照记录。
- 【源码事实】空有效区：§4.2 的四个条件，`invalid_argument`，在 `validate_plane_values`
  和任何输出写入之前（`src/cm29_frame.cpp:169-209` 的先后顺序：L5 检查在 `check_plane`/
  `validate_plane_values` 之前）。`test_frame` 有 `expect_invalid` 验证
  “input/output 未改”的用例（`tests/native/test_frame.cpp:657-679`）。
- 【源码事实】`has_l5=false` 时，即使结构里有非零 `l5`，也被完全忽略
  （`src/cm29_frame.cpp:171-183` 只在 `has_l5` 时读；`test_frame` 有对应测试）。
- 【源码事实】若 `left` 使 `width-left <= right_eff`（如宽<8 或极端），走整行 bypass
  （`src/cm29_frame.cpp:277-281`）。

### 4.6 R07 与 1.2.0 新数学

【未确认】R07 的“右缘 tone bypass”是 1.1.0 DEE `dee_dv_renderer` 上观测到的规则
（`docs/V1_1_DECISIONS.md:61-68`）。在 cm_offline CM 2.9 新数学下，**“tone 生效区域”指的是
哪个步骤（base rational? L2 trim? 65³ LUT?）尚未定义**，所以不能假设相同的 `right_eff`
公式可直接挪到新数学。lead 的 `docs/v1_2/P1_design.md:950-956` 也把它列为待 P0-5 确认。
本审计**不**声称 cm_offline L5/R07 行为一致；也不要求在本点重新逆向 cm_offline L5。
【假设】可行做法：输出阶段（矩阵/量化/下采样）不感知 L5；只把 L5/R07 的像素分段结果
按 1.1.0 几何（`has_l5`、空区校验、right_eff）构造，真正的 `Bypass` 数学由 lead 后续定。

### 4.7 L5 与参数选择的交叉（1.1.0 的“无 L5 clamp”）

【源码事实】`select_trims`（`src/cm29_tables.cpp:459-487`）：`frame.has_l5 == false` 且
`trim_offset > 2048` 时，把有效 `trim_offset` 夹到 `2048`；`has_l5 == true` 时保留 raw
值（即使四 offsets 全零）。【文档事实】`docs/V1_1_DECISIONS.md:16`。
【文档事实】`docs/v1_2/P1_design.md:37,370-373,200`：cm_offline 的 L2 直接公式**没有**这个
夹取；offline 路径“不应使用”它，但列为 `[尚未确认]`（需要无 L5 + offset>2048 的 cm_offline
用例确认）。【源码推导】因此新后端不能直接调用 `select_trims`（它属于 DEE legacy）。
【未确认】新 cm_offline 路径是否要保留一个“has_l5 影响参数”的等价规则；按现行设计应不加。
这是 L5 交互里最容易被忘记的一条：**L5 不只影响像素，还（在 1.1.0 DEE 里）影响参数选择**。

## 5. frame props 与 VapourSynth 接口 / 缓冲布局

### 5.1 VS 公开接口

【源码事实】`DVTrim.py:293-366`：

- 唯一入口：`DVTrim(clip, rpu="RPU.bin")`。`rpu` 接受 `str` / `bytes` / `os.PathLike`
  （`DVTrim.py:310-311`）。
- 输入检查：必须是 `vs.VideoNode`；`clip.format.id == vs.YUV420P12`；
  `width,height` 偶数且 `>=2`；`num_frames > 0`（`DVTrim.py:308-324`）。
  不支持 10-bit / YUV444 / GRAY 等（`tests/test_vs.py:155-176` 覆盖）。
- 输出：`vs.YUV420P16`（`_OUTPUT_FORMAT = vs.YUV420P16`, `DVTrim.py:257`），同宽高/帧数
  （`DVTrim.py:362-366`）。
- 图构建：`template = core.std.BlankClip(clip=clip, format=YUV420P16, keep=True)` →
  `core.std.ModifyFrame(clip=template, clips=[template, clip], selector=select)`；
  selector 里 `dst = template_frame.copy()`，`dst.props = _output_props(src.props)`，再显式
  删除任何仍残留的 cleared key，再 `state.render(n, width, height, src, dst)`
  （`DVTrim.py:334-361`）。
- 【未确认/文档】VS 属性由 VS 设置（`_Matrix` 等）；`_ChromaLocation=CHROMA_LEFT` 的
  语义是 left + vertical center（VS 定义）。本审计不对 VS 内部做验证。
- `DVTrim.py` 导入时不读 RPU、不渲染、不 `set_output`（`DVTrim.py:1-16` 文档）。

### 5.2 属性处理（逐帧）

【源码事实】`DVTrim.py:254-290`：

清掉的前缀：`DolbyVision`, `HDR10Plus`, `HDR10`, `_MasteringDisplay`, `_ContentLightLevel`,
`_MaxCLL`, `_MaxFALL`, `_HDR10Plus`, `_DolbyVision`, `_ColorRange`。

然后设置（覆盖）：
`_Matrix=vs.MATRIX_BT709`, `_Transfer=vs.TRANSFER_BT709`, `_Primaries=vs.PRIMARIES_BT709`,
`_Range=vs.RANGE_LIMITED`, `_ChromaLocation=vs.CHROMA_LEFT`。
其余 `src.props` 原样复制（时序、SAR、Field、_Duration、任意自定义 key 等）。
【源码事实】`select` 先 `dst.props = _output_props(src.props)` 再从 `dst.props.keys()`
删 cleared 前缀（防止 template/VS 旧 key 残留），见 `DVTrim.py:341-349`。
【实测】`tests/test_vs.py::test_properties` 检查上述保留/清除/设置（含 `_ColorRange` 不在
stored keys 里）——本次未重跑 VS 套件（无 VS 可用/未触发），仅引用既有测试源码；见 §9。

### 5.3 缓冲布局/尺寸合同

- 【源码事实】`_DvtFrame` 的布局 = 3 个 `POINTER(c_uint16)` + 3 个 `c_size_t`，
  同时用于 `dvt_frame_input` 与 `dvt_frame_output`（`DVTrim.py:52-62`）。
  C 侧 `struct dvt_frame_input` / `struct dvt_frame_output` 同样布局（`src/cm29_api.h:68-86`）。
- 【源码事实】stride 是**byte**，对每个 plane 独立；不要求紧致（`get_stride` 可含 padding）。
  native 校验 stride 偶数、≥ active row bytes、无溢出；写只写 active samples
  （`src/cm29_frame.cpp:59-94`，`src/cm29_frame.hpp:79-104`）。
- 【源码事实】指针 2-byte 对齐（`uint16_t`）。Python 传的是 VS frame 的 read/write ptr
  （`get_read_ptr(0..2)` / `get_write_ptr(0..2)`），不复制（`DVTrim.py:211-228`）。
- 【源码事实】输出 frame 的 `dst` 是 `template_frame.copy()`，故其 stride 来自 VS 的
  YUV420P16 分配；native 在此缓冲上直接写。
- 【源码事实】`_NativeClip.render` 用 `ct.byref(fin/fout)` 调用 `dvt_render`；
  `ctypes` 释放 GIL；同一 Clip 可有并发 render（仅短期锁维护 active 计数）；
  `dvt_destroy` 延迟到 in-flight 完成（`DVTrim.py:149-247`）。
- 【源码事实】`dvt_render` 的 `opts == NULL` 走 AVX2（+ AVX2 L5 bypass），
  `opts->kernel == DVT_KERNEL_SCALAR` 走标量；其它值 / 非零 reserved 被拒
  （`src/cm29_api.h:88-98`, `src/cm29_api.cpp:195-208`）。
- 【源码事实】`dvt_create(rpu_path_utf8, video_frames, warn, warn_user, ...)`：RPU 解析一次；
  短 RPU warning 在 create 时回调（`src/cm29_api.h:58-66,103-108`）。
  **这些 ABI 里都没有 L5 的显式参数**：L5 随 `FrameMetadata` 在 clip 内部，逐帧。

## 6. 新 cm_offline RGB16 后端可复用的部件 / 会冲突的部件

下面均给 lead 的 spec 建议（【假设】/【源码推导】），不是已实现。

### 6.1 可复用（建议抽成内部函数，或复制同一实现）

| 部件 | 位置 | 复用方式 |
|---|---|---|
| 输出矩阵/偏移/量化公式 | `src/cm29_color.cpp:320-347`（标量）、`src/cm29_avx2.cpp:246-272` | 抽成 `rgb16 -> yuv444 10-bit` 的 row 函数；用**完全相同**的 float32 常量和顺序（§3.2–3.3）。不要经 `t_bt1886` |
| 色度 H 9-tap（`>>12`/clamp）+ V 12-tap（`+256>>9`/clamp） | `src/cm29_frame.cpp:136-151,235-251` | 抽成可测的 `Chroma420Downsampler`（或继续文件内函数 + 新行循环）；状态是 12 行 ring |
| `<<6` 写回、只写 active 样本 | `src/cm29_frame.cpp:299-303,248-249` | 一样；Y 行即时 `<<6`，chroma 行发射时 `<<6` |
| L5 几何：空区检查、right_eff、行分段 | `src/cm29_frame.cpp:169-196,266-297` | 可复用（但见 §6.2 的“tone bypass 语义”）；`right_eff` 只是“tone 生效范围” |
| 输入/输出结构、stride/对齐/样本范围校验 | `src/cm29_frame.hpp:79-138`、`src/cm29_frame.cpp:59-94` | 可复制/共用；新函数命名空间不要混 DEE `FrameMetadata` |
| C ABI + VS wrapper + props | `src/cm29_api.h`、`DVTrim.py` | 保留；但 1.2.0 `dvt_create_ex`/warning 由 lead 的 P1 design 定 |
| 测试基线 | `tests/native/test_frame.cpp`、`test_avx2.cpp`、`tests/reference/test_l5.py`、`tests/test_vs.py` | 可作为**回归**，但需新增 RGB16→YUV 集成 test（见 TEST_MATRIX.md） |

### 6.2 冲突/不可直接复用（重点）

1. **BT.1886 已由新 LUT 输出完成**。`color_row_impl` 第 11 步
   (`src/cm29_color.cpp:313-318`) 会再做 `t_bt1886` 编码；新 cm_offline RGB16 是
   gamma-encoded target RGB（`docs/V1_2_PLAN.md:141`），所以**不能**整行调用
   `color_row_scalar/bypass`。只能从 step 12 开始。
   【源码事实+文档】
2. **旧 `color_row_impl` 的整个前段**（YUV→RGB→PQ→LMS→IPT→tone→BT.1886）是 DEE 数学；
   新路径在 `RGB16 → pre-tone IPT (kernel A) → tone (kernel B) → 65³ LUT → RGB16`
   之后才开始输出 step 12。不能用旧 row kernel，只可抽取 step 12-13。
   【源码事实】`docs/V1_2_PLAN.md:45-52`。
3. **输出常量来自 DEE fixed tables**：`FixedTables` 的 `rgb_to_yuv` 等来自
   `cm29_fixed_data.cpp`（可由 `DVTRIM_KOBJ` 覆盖，`docs/BUILD.md`）。
   若 offline 直接调用 `fixed_tables()`，它就把“输出约定”耦合到 DEE 数据加载上；
   建议在 offline 的 `cm_offline_data`（lead design 已留 `OfflineOutputContext`）里放
   相同 bit pattern 的常量，并加一个相等性测试，而不是运行时读 DEE `FixedTables`。
   【源码推导】`src/cm29_fixed.hpp:48-101`、`docs/v1_2/P1_design.md:943,969-973`
   的 `OfflineOutputContext` 正是为此留的字段。
4. **RGB16 → 0..1023 的归一化顺序未钉死**。1.1.0 的 step 12 是从一个已经 0..1 的 float
   （BT.1886 输出）进入 `fma(x,1023,0)`；新路径从 **uint16** 进入。
   【实测】在 200,000 随机 RGB16 的纯 numpy 测试中（`scripts/output_math_probe.py`，
   未用 FMA、仅演示顺序敏感性）：`rgb16 * f32(1023/65535)` 作为基线，
   `(rgb16 * f32(1/65535)) * 1023` 差 3/600,000（max=1），
   `(rgb16/65535)*1023` 差 2/600,000；在另一组 1,000,000 样本
   （`scripts/scaling_variants.py`）中最大 diff 均为 1。
   **必须由 lead 选一个名字明确的公式并写成 oracle**（例如
   `f32(rgb16) * f32(1023.0/65535.0)`），否则不同实现会散出 1 码。
   【未确认】哪一个是他们想要的（也只是“允许偏差”的范围内）。
5. **新数学下的 L5 bypass 语义没有定义**：1.1.0 的 bypass 是“跳过 DEE step 7 (T1/T2/T3 +
   luma/chroma gain)”；新 cm_offline 的 tone 是 `base rational → L2 trim → 65³ LUT`。
   “跳过哪一步”“LUT 是否也旁路”“P/T 缩放在不在旁路内”都没有得到确认。
   【未确认】本审计不做此判断；输出阶段不知道 L5，所以接口可先只传
   `OfflineRowMode::Full/Bypass` 的 row 函数（lead design 已如此）；
   **不应**在 P0-5 的 report 里擅自定 bypass 数学。
6. **`select_trims` 的 L5 副作用不可带到 offline**：§4.7。offline 的 `OfflineCm29Params`
   不能调用 `select_trims`；`ToneCache` 也不能复用（其 Key 的语义是 1.1.0 DEE）。
   【源码事实】`src/cm29_tables.cpp:459-487`，`src/cm29_cache.hpp:56-75`。
7. **`has_l5` 的 W%8!=0 隐含 right_eff** 是 1.1.0 DEE 的 R07 观测；新数学是否保留未确认
   （§4.6）。如果保留，几何分支可以复用；如果新数学不适用，需另外 spec。无论哪种，
   输出阶段本身不受影响。
8. **色彩 transform 的 L5 语义 vs 输出阶段**：不要把 L5 当成影格裁剪；下采样必须全帧
   ——对两个引擎都成立（`docs/V1_1_DECISIONS.md:12-14`）。任何“按 active rect 裁掉
   再下采样”的实现都错。
9. **像素布局**：1.1.0 `ColorRowFn` 给的是 3 个平面 `yo/uo/vo`（10-bit）；offline
   `OfflineColorRowFn` 给的是 interleaved RGB16 `rgb16`（`interface_draft.hpp:300-306`）。
   output row 函数需要处理 RGB16 布局（例如每像素 3×u16）；不要把 RGB16 当 4:4:4
   三平面。转接层的契约需要写明（§6.3）。
10. **`dvt_render` 的输入是 YUV420P12（`DVTrim.py` 的格式检查、`cm29_api.h`）**；
    test-only RGB16→RGB16 或 RGB16→YUV 的入口不是现有 C ABI。若新增 test-only 路径，
   不能污染旧 `dvt_create/dvt_render` 的 ABI 语义（lead P1 design 的
    `dvt_create_ex` / engine 概念）。【源码事实 + 假设】
11. **输出量化/下采样的时序**：1.1.0 是“4:4:4 每像素 10-bit 量化→H 9-tap→clamp→V 12-tap→
    clamp→<<6”；不是先 float 下采样再量化。若新实现用 1.1.0 的约定必须同序。
    【源码事实】§3.4。
12. **L5 的 `trim_offset` 规则**与 CM 2.9 直接公式冲突（§4.7）；P1 design 列为未确认。

### 6.3 建议的接口边界（spec 提案）

与 lead 的 `docs/v1_2/P1_design.md:921-948` 和 `interface_draft.hpp:281-318` 对齐：

```cpp
// 新 RGB16 渲染器（已做 L5 行分段）输出 interleaved RGB16 row：
//   void offline_color_row(ctx, y,u,v, rgb16, width, mode);
// 输出阶段只关心 RGB16 row → 10-bit 4:4:4 Y/U/V row，再交给 4:2:0 下采样。
using OfflineRgbToYuvRowFn =
    void (*)(const OfflineOutputContext& ctx,
             const std::uint16_t* rgb16,      // width*3 interleaved? 见下
             std::uint16_t* yo, std::uint16_t* uo, std::uint16_t* vo,
             std::size_t width);
```

- 【假设】`OfflineOutputContext` 至少含：`rgb_to_yuv[3][3]`, `out_scale`, `out_off`,
  `y_off_out`, `u_off_out`, `v_off_out`, `out_min`, `out_max`——与 1.1.0 fixed values 相同。
- 【假设】具体“RGB16 归一化→乘 1023”的公式写进这个函数的契约；`OfflineOutputContext`
  最好附一个 `rgb16_scale`（并选定一种）；不要在函数内部各有各的常量。
- 【假设】`offline_render_frame_12to16` 只负责：逐行（Y 12→16? 不，新输入路径另说）→ 按
  §4.3 的行分段调用 full/bypass row → 拿 3 个 10-bit 4:4:4 行 → 调 `downsample_horizontal`
  → 12 行 ring → emit → `<<6` → 写 `FrameOutput`；不感知 L5 的数学（只按 `mode` 分段）。
- 【假设】L5 的行分段/right_eff/empty 校验留在 frame loop（复用 1.1.0 几何），
  但“哪个函数是 full/bypass 数学”由 lead 的 cm_offline 选择层决定。

建议数据流图见 `DATAFLOW.md`；最小测试矩阵见 `TEST_MATRIX.md`。

## 7. 风险清单（按优先级）

| 风险 | 说明/证据 | 建议缓解 |
|---|---|---|
| R1 双重 BT.1886 / 整行误用 | 新 RGB16 已是 BT.1886 gamma；旧 `color_row_scalar` 还会再编一次（`cm29_color.cpp:313-318`） | 只复用 step 12-13；新函数签名不接收 `tables` / `ToneTables`；加“输入为 0/65535 时输出必须为 64/940”单测 |
| R2 RGB16→float 的舍入顺序 | 不同写法在 200k 样本上差 2–3/600k 10-bit 码（`logs/output_math_probe.log`） | 在 spec 写死公式并做 scalar/AVX2 一致性 + 金样 hash |
| R3 把 4 位小数 Kr/Kg/Kb 重推矩阵 | 矩阵差 3.34e-5，200k 码上 14 个差 1（`rint` 演示） | 只引用生成的 float32 常量（或离线嵌入相同 bit pattern）；加常数一致性测试（对 primaries 推导） |
| R4 L5 被当 crop 或黑填 | `docs/V1_1_DECISIONS.md:12-14` 明确禁止；全帧 downsample | 代码审查 + 测试：非黑边条、active/inactive 边界、chroma bleed 的 golden |
| R5 下采样不是全帧 / 被 active 裁 | 同 R4；`src/cm29_frame.cpp:305-318` 对全 width | 单元测试：对同一 4:4:4 从 full-frame 与按 L5 分段后 down 的字节比较（应不同） |
| R6 先 downsample 再量化 | 会改变 1.1.0 约定（§3.4） | 固定顺序；参考 oracle 用“先 10-bit 再 9-tap”；给 golden 边界样本 |
| R7 新数学 L5 bypass 未定义 | `docs/v1_2/P1_design.md:1144-1148` 未确认 | P0-5 不定 bypass 数学；lead 另开小点/官方探针 |
| R8 `select_trims` 无 L5 clamp 混入 offline | `cm29_tables.cpp:479-486` vs cm_offline 直接公式 | offline 不调用 `select_trims`；加“无 L5 + offset>2048”官方对照（P1 design M23） |
| R9 非 8 倍宽 R07 tail | W=1366/1918 在 R=0 时 right_eff=2（`logs/check_output_math.log`） | 测试覆盖 `1366/1918/640x362/34x30`；确认新数学是否保留 |
| R10 色度 H 的 clamp 被当 no-op | 实测 4/2048、32/256 会 bind | 保留 clamp10（不能删）；带 clamp 的 compare |
| R11 无效 L5 先写了输出 | 空区应在写前抛 | 测 input/output 不变；参考 `test_frame.cpp:657-679` |
| R12 stride/padding 越写 | 只写 active；padding 有 sentinel 测 | `test_frame` 的 padding sentinel 用例 + 新增 RGB16 path |
| R13 L5 位置假设（“left/top/bottom/right”）顺序 | `L5ActiveArea` 字段是 top/bottom/left/right；RPU bridge 字段 l5_left…——别搞错 | 用 `cm29_types.hpp:71-76` 名字；test 带一眼能看出的不对称 offsets（如 1,3,1,2） |
| R14 兼容层把 `has_l5=true` 全零当 no-L5 | 1.1.0 的 R07 tail / select_trims 会使结果不同（W%8!=0） | 用 width 1366/1918 的 all-zero L5 vs no-L5 对照明确预期 |
| R15 AVX2/scalar 漂移 | 现 1.1.0 `test_avx2` 0 mismatch | 新 output row 也必须有 scalar 参考 + AVX2 差分 |

## 8. 最小测试矩阵（摘要；完整表见 `TEST_MATRIX.md`）

必须覆盖 8 类：

1. **输出矩阵/量化**：边界 RGB16 codes（0/1/4095/4096/65534/65535，neutral 与饱和色）、
   随机 200k、10-bit 0..1023 映射、`+0.5/trunc`、clamp 边界（含 out_min/out_max）。
2. **chroma 过滤**：2×2 / 6×10 / 12×18 / 34×30 / 64×46 随机 4:4:4 与 Python
   `dee_renderer_cm29.downsample_chroma_444_to_420` 0 差；水平/垂直 clamp bind 样本；
   边缘 replicate 脉冲；H 先 V 后；12 行 emit 时序。
3. **L5 几何**：no L5 / all-zero L5 / 奇数边距 / 1×1 active / W=1366,1918 / W<8 /
   right_eff 覆盖整行 → full-row bypass；空 effective 区（4 种条件）抛且不改写。
4. **L5 动态**：逐帧切换（0→边距→0 等）与逐帧独立参考比较；无状态泄漏。
5. **L5 影响**：non-black 边缘、active/inactive 边界、chroma bleed 至少 3 个 chroma 样本。
6. **输出/帧属性**：VS props 保留/清除/设置；`_ColorRange` 不残留；YUV420P16 尺寸;
   `<<6` 低 6 位全 0；stride padding sentinel；2-byte 对齐；2×2。
7. **一致性**：scalar vs AVX2 0 差；`output stage` 与 1.1.0 同常量的独立 Python oracle 0 差；
   同一输入重复渲染 hash 相同。
8. **接口/回归**：新 `OfflineRgbToYuvRowFn` 的 contract 测试；现有 1.1.0 tests 不回归
   （`test_frame`/`test_avx2`/`test_l5`）。

## 9. 本次轻量本地检查（已运行，只读）

详命令与日志见 `REPRODUCE.md`。摘要：

| 检查 | 结果 | 日志 |
|---|---|---|
| 预编译 `build/v110-full/test_frame` | PASS（60 组 + validation + L5 + fp env + injectable row） | `logs/prebuilt_native_tests.txt` |
| 预编译 `build/v110-full/test_avx2` | PASS（pixels_full 2546920, bypass 2544940, mismatches 0） | 同上 |
| `python3 -B tests/reference/test_l5.py <cm29_fixed_data.cpp>` | PASS（5 组输出，含动态奇数边距、R07、invalid） | `logs/test_l5_attempt.log` |
| `scripts/check_output_math.py` | 矩阵相等性、移位、与 repo ref 0 差、right_eff 表、常数敏感性 | `logs/check_output_math.log` |
| `scripts/probe_fixed_matrix.cpp`（临时编译） | 从生成表读出 12 个常量并确认 `1.16e-8` | `logs/probe_fixed_matrix.log` |
| `scripts/output_math_probe.py` | RGB16 归一化顺序差异 2–3/600k（max 1） | `logs/output_math_probe.log` |
| `scripts/scaling_variants.py` | 另一组 1M 样本的归一化差异 20–29/3M | `logs/scaling_variants.log` |
| `scripts/probe_downsample_clamp.py` | 水平 clamp bind：4/2048（random）、32/256（impulse） | `logs/chroma_clamp_binding.log` |
| `scripts/check_rgb_scaling_roundtrip.py` | 4 种归一化 0..1023 的 65536 唯一值 | `logs/rgb_scaling_roundtrip.log` |

**不可更改点**（本次全部没有改动）：`DVTrim/src/*`, `DVTrim/DVTrim.py`, `DVTrim/CMakeLists.txt`,
`DVTrim/docs/*`, `DVTrim/tests/*`, `DVTrim/scripts/*`；`git status` 在审计开始/结束均为 clean（除 lead 的
docs commits 外无 working tree 变化）。本次只往 `work/p0_5_output_l5_audit/` 与 `/tmp` 写
（临时编译产物、`test_l5` 的 tempdir）。

## 10. 未确认 / 留给 lead 的决策（不要当作本审计已定）

1. **新 cm_offline 的 L5 bypass 数学**：1.1.0 “只旁路 DEE step 7”不能直接套到
   `base rational/L2 trim/65³ LUT`；需另定（P1_design 也列为未确认）。
2. **新路径是否沿用 R07 `right_eff` 与 1.1.0 L5 几何**：`docs/v1_2/P1_design.md:956` 说
   “沿用 1.1.0”，但 cm_offline 未验证；本审计不改写。
3. **RGB16→0..1023 的确切归一化顺序**（§6.2-4）：需 lead 选定并写入 oracle；本审计的
   python 探索没有用 FMA，不能当作 production 精度结论。
4. **`select_trims` 的无 L5 `trim_offset` clamp**：1.2.0 offline 是否不加（P1 design 认为不加，
   `[尚未确认]`）。本审计不裁定。
5. **1.2.0 是否仍用 1.1.0 fixed tables 的 `rgb_to_yuv` 值**：数值上同 BT.709 limited 10-bit
   推导一致，但“允许偏差”下是否将 1.1.0 的常量原样搬到 offline，或重新定，是产品决定。
6. **实际 cm_offline 的 L5 行为**：本审计没有运行/逆向 cm_offline L5；V1_2_PLAN 明确
   “cm_offline 的 L5 行为不纳入 1.2.0”，只保留 1.1.0 规则。
7. **“YUV bit-exact”**：不要在任何后续文本中恢复这一说法；没有官方可信 420 输出作基准。

---

## 附：本审计使用的关键源码点（行号）

| 主题 | 位置 |
|---|---|
| pipeline 概述 | `src/cm29_frame.hpp:5-63` |
| 输出矩阵+量化（标量） | `src/cm29_color.cpp:320-347`；`quantize` `106-113` |
| 输出矩阵+量化（AVX2） | `src/cm29_avx2.cpp:246-272`；`quantize` `65-71` |
| 色度系数 | `src/cm29_frame.cpp:21-26` |
| 水平 9-tap | `src/cm29_frame.cpp:136-151` |
| 垂直 12-tap / emit | `src/cm29_frame.cpp:235-251` |
| 主循环 / ring / emit 条件 | `src/cm29_frame.cpp:253-321` |
| L5 active / 空区 / right_eff | `src/cm29_frame.cpp:169-196` |
| L5 行分段 | `src/cm29_frame.cpp:266-297` |
| L5 数据结构 | `src/cm29_types.hpp:68-90` |
| L5 bridge 复制 | `src/cm29_rpu.cpp:85-90`; `rpu_bridge/src/lib.rs:126-132` |
| L5-free `ToneCache::Key` | `src/cm29_cache.hpp:1-10,58-75` |
| no-L5 trim_offset clamp | `src/cm29_tables.cpp:459-487` |
| fixed output constants | `scripts/gen_cm29_fixed.py:132-152`; `src/cm29_fixed.hpp:48-101` |
| ABI / `dvt_render` | `src/cm29_api.h:68-118`; `src/cm29_api.cpp:179-240` |
| VS wrapper | `DVTrim.py:293-366`; props `254-290`; `_DvtFrame` `52-62` |
| 既有文档约定 | `docs/ALGORITHM.md:21-24`; `docs/V1_1_DECISIONS.md:5-16,55-68`; `docs/V1_2_PLAN.md:139-145` |
| lead P1 interface placeholders | `docs/v1_2/P1_design.md:921-948,950-956,969-973`; `experiments/v1_2/p1_design/interface_draft.hpp:281-318` |
