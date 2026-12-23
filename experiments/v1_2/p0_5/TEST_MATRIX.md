# P0-5 最小测试矩阵（spec 提案）

标签：【源码事实】= 已有实现当前会做；【假设】= 建议加给 1.2.0 输出阶段的测试。
所有用例的“期望”在 1.2.0 新路径尚未实现前只能以 1.1.0 的语义/独立 oracle 为参照；
**不要**把任何用例期望写成“与 cm_offline YUV 输出 bit-exact”。

## A. 输出矩阵 / 量化（RGB16 4:4:4 → 10-bit 4:4:4）

| # | 输入 | 期望 | 备注/依据 |
|---|---|---|---|
| A1 | 中性 RGB16 码 0,1,4095,4096,65534,65535 | 10-bit Y = 64,64,119,119,940,940；U=V=512 | 【实测】`logs/output_math_probe.log` 末尾（用 `mul f32(1023/65535)` 路径） |
| A2 | 200k 随机 RGB16 | 与 scalar oracle 0 差；与 AVX2 0 差；重复 hash 相同 | 【假设】oracle 需先钉死归一化顺序 |
| A3 | 纯红/绿/蓝/黄/青/品红 (65535/0) | Y 约 63..940，U/V 在 64..960; 与 BT.709 limited 公式差 ≤1 码（按公式可精确算） | 【源码推导】 |
| A4 | 矩阵行和：M[0] 和 876/1023, M[1]/M[2] 和≈0 | 用生成常量（float32）断言；对 primaries 推导 max≤1.16e-8 | 【实测】`logs/check_output_math.log` |
| A5 | out_min/out_max clamp 边界：RGB16 全 0 / 全 65535，加上按 1.1.0 的 0..1023 clamp | 不溢出；无 65535 的 10-bit 直接输出（最大 1023 且 clamp 前 ≤1023） | 【源码事实】`cm29_color.cpp:339-341` |
| A6 | 归一化顺序敏感性 | 同一组 200k 输入的 3 种“看似等价”写法最大差 1（600k 中 2–3 个） | 【实测】`logs/output_math_probe.log`；要求 lead 选定公式 |
| A7 | +0.5/trunc 边界：构造 x = k+0.4999 / k+0.5 / k+0.5001 的输入（反推 RGB16） | trunc(x+0.5f) 向上，不 banker's；AVX2 同 | 【源码事实】`cm29_color.cpp:106-113` |

## B. Chroma 4:4:4→4:2:0

| # | 输入 | 期望 | 依据 |
|---|---|---|---|
| B1 | 2×2 / 6×10 / 12×18 / 34×30 / 64×46 随机 4:4:4 10-bit | 与 `tests/reference/dee_renderer_cm29.downsample_chroma_444_to_420` 逐样本 0 差 | 【实测】`logs/check_output_math.log` |
| B2 | 水平 9-tap 越界（脉冲/随机） | clamp 10-bit 生效（4/2048 random, 32/256 impulse） | 【实测】`logs/chroma_clamp_binding.log` |
| B3 | 水平边缘：左/右第一列与最后一列 | `clamp_idx` 复制边缘（非 zero pad） | 【源码事实】`cm29_frame.cpp:136-151` |
| B4 | 垂直边缘：首行/末行 | `2r-5..2r+6` 用 `clamp_idx(…, height)` 行复制 | 【源码事实】`cm29_frame.cpp:242-246` |
| B5 | 顺序 | 先 H 9-tap + clamp + `>>12`，再 V 12-tap + `(+256)>>9` + clamp | 【源码事实】 |
| B6 | 12 行 ring 时序 | 逐行 feed 后 `emit` 只在 window 完整时产生；最后一行后恰好 `H/2` 行 | 【源码事实】`cm29_frame.cpp:305-320` |
| B7 | W=2/H=2（1×1 chroma） | 边缘全 clamp 到 0；与参考 0 差 | 【源码事实】+`test_frame` |
| B8 | 12-bit→10-bit 中间截断 | H 结果先 clamp 到 `[0,1023]` 再进 V；与“float 先下采样再量化”必须不同（spec 不允许后者） | 【源码事实】§3.4 |

## C. YUV420P16 输出 / 写入

| # | 输入 | 期望 | 依据 |
|---|---|---|---|
| C1 | 任意输出 | 3 平面全部 `code10 << 6`；`&0x3F == 0` | 【源码事实】`cm29_frame.cpp:248-249,299-303` |
| C2 | 非紧致 stride + padding sentinel | 不写 padding；只写 active width | 【源码事实】; `test_frame.cpp` 已有 |
| C3 | 2-byte 对齐、偶数 stride、row*stride 溢出、null | 抛 `invalid_argument` | 【源码事实】`cm29_frame.cpp:59-94` |
| C4 | 尺寸奇数 / <2 / >INT_MAX | 抛 | 【源码事实】`cm29_frame.cpp:159-168` |
| C5 | 输入样本 >4095 | 抛，且在写输出前 | 【源码事实】`src/cm29_frame.cpp:207-209`（v`alidate_plane_values` 在 row 之前） |
| C6 | 输出 YUV420P16 宽高/帧数 | 同输入；VS props per §5 | 【源码事实】`DVTrim.py:362-366` |

## D. L5 几何 / 动态 / 边界

| # | 输入 | 期望 | 依据 |
|---|---|---|---|
| D1 | no L5（`has_l5=false`, 任意存值） | 完全忽略 l5；整行 `row_full`（除非有 R07 tail，见 D5） | 【源码事实】`cm29_frame.cpp:171-196` |
| D2 | has_l5=true, all zero, W%8==0 | 与 no-L5 的 1.1.0 输出相等（同参数，无 trim_offset 副作用时） | 【源码事实】+`test_frame.cpp:636-652` |
| D3 | has_l5=true, all zero, W=10/1366/1918 | **不等于** no-L5（right_eff=6/2/2）；与 1.1.0 的预期一致 | 【实测】`logs/check_output_math.log` 表 |
| D4 | 奇数边距 `{1,0,0,0}` 等，W=10,H=6 | 不取偶，按像素精确 | 【源码事实】; `test_frame.cpp:789-805` |
| D5 | W<8 与 W>=8 | W>=8 用 pad 公式；W<8 用原始 R | 【源码事实】`cm29_frame.cpp:189-195` |
| D6 | 1×1 active（如 `{1,6,1,6}` on 8×8） | 合法，只有一个内部像素 | `test_frame.cpp:798-801` |
| D7 | 空有效区（4 种条件） | 抛 `invalid_argument`；输入/输出未改 | `test_frame.cpp:657-679`；`test_l5` invalid 用例 |
| D8 | 4 帧 dynamic L5 序列（0→边距→0 等） | 每帧独立，无跨帧状态；同帧顺序无关（乱序请求） | 【源码事实】; `test_l5.py` 动态 |
| D9 | 非黑边条 / 灰阶 / 饱和探针 | 区外不是黑、不是原样；同 1.1.0 R01 语义 | 【文档事实】`V1_1_DECISIONS.md:7-10` |
| D10 | active/inactive 边界 | chroma 差异跨边界渗入 active 约 3 个 chroma 样本 | 【文档事实】+ 可写 golden |
| D11 | yes-L5 + W%8!=0 + left 使 `left >= width-right_eff` | 整行 bypass，不无符号下溢 | 【源码事实】`cm29_frame.cpp:277-281` |

## E. 非 8 倍宽 / 2×2 / 边缘

| # | 输入 | 期望 | 依据 |
|---|---|---|---|
| E1 | 128/130/132/134/136 宽度 × R=0/1/3/7/8/12 | 同 1.1.0 right_eff 结果 | `test_l5.py` 已覆盖 130–136 |
| E2 | 1366,1918,640×362,34×30 | 无越界；输出维度不变；与 1.1.0 输出约定一致 | 【实测】表 + 旧验收 `V1_1_VALIDATION.md:81` |
| E3 | 2×2 | 合法；无越界 | 【源码事实】+ `test_vs` sizes |
| E4 | AVX2 tail 宽度 %8 != 0 | 用 scalar tail；0 mismatch | 【源码事实】`cm29_avx2.cpp` dispatch; `test_avx2` |
| E5 | 27 个非对齐尺寸 | 与 1.1.0 官方对照一致（已有记录） | 【文档事实】`V1_1_DECISIONS.md:64-68` |

## F. 输出 props / VS

| # | 输入 | 期望 | 依据 |
|---|---|---|---|
| F1 | src props 有 HDR/DV/HDR10+ 等 | 被清；`_Matrix/Transfer/Primaries=BT709`, `_Range=LIMITED`, `_ChromaLocation=LEFT` | 【源码事实】`DVTrim.py:254-290` |
| F2 | src 有 `_ColorRange`, custom keys, SAR, timing | `_ColorRange` 不残留；其余原样保留 | `tests/test_vs.py::test_properties` |
| F3 | 每帧 props | 按帧从 src 复制（不是模板常值） | 【源码事实】`DVTrim.py:334-353` |
| F4 | YUV420P12 之外的格式 | 拒绝（ValueError） | `tests/test_vs.py:155-190` |
| F5 | num_frames<=0 / 奇数尺寸 / <2 | 拒绝 | `DVTrim.py:317-324` |
| F6 | `set_output()` | 模块不调用；由用户调用 | `DVTrim.py:1-16` |

## G. 新接口 / 回归 / 一致性

| # | 输入 | 期望 | 依据 |
|---|---|---|---|
| G1 | `OfflineRgbToYuvRowFn` contract：width 个 RGB16 → width×3 个 10-bit YUV | 与 `A` 系列 oracle 0 差；scalar/AVX2 0 差 | 【假设】P1_design 的 `interface_draft.hpp:306-308` |
| G2 | `OfflineOutputContext` 常量 | 与 1.1.0 `FixedTables` `rgb_to_yuv`/out_* 逐位相同（或显式记录“重新定”的决定） | 【源码推导】§6.2-3 |
| G3 | 1.1.0 回归 | `test_frame`, `test_avx2`, `test_l5` 全过（现状） | 【实测】§9 |
| G4 | 新 output stage 的 Python 独立 oracle | 与 C++ scalar 逐样本 0 差；与 1.1.0 输出在相同输入下（若借用其输出约定）有确定关系 | 【假设】 |
| G5 | 1.1.0 的 `select_trims`'s no-L5 clamp 不进 offline | 无 L5 + offset>2048 情况下 offline 输出 ≠ DEE 输出（若 cm_offline 确认不夹） | 【未确认】`P1_design.md:370-373` |
| G6 | 随机顺序的 frame 请求 | 输出与顺序无关（同一 `dvt_clip`） | 【源码事实】无状态（除 cache） |
| G7 | 输出低 6 位 | 恒 0（含所有边缘/L5 情况） | 【源码事实】 |

## 不放进“最小矩阵”但应保留的独立后续项

- 新 cm_offline L5 bypass 数学（base rational / L2 trim / LUT 各写哪一步）——需要单独的
  官方/逆向小点，不在 P0-5。
- cm_offline R07/tail 是否成立——同样需单独确认。
- “与 cm_offline 的 YUV 输出 bit-exact”不可作为验收；若要做，只记录“存在/不存在官方 420
  参照”的事实，不让任何测试以不存在的参照为 oracle。
