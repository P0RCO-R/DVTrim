# P0-5 建议接口数据流（proposal，不是已实现行为）

证据标签：`【源码/文档事实】`、`【可复现实测】`、`【源码推导】`、`【假设】`、`【未确认】`。
本文件是接口/spec 提案；没有修改 `DVTrim/src`、`DVTrim.py` 或构建配置。

## 1. 建议的边界：把“色调/输入阶段”和“输出阶段”拆开

【源码/文档事实】1.1.0 的 RGB→YUV 和 4:4:4→4:2:0 都不是独立函数：
它们嵌在 `color_row_impl` 的第 12/13 步（`src/cm29_color.cpp:320-347`）和
`render_frame_12to16` 的逐帧循环（`src/cm29_frame.cpp:235-321`）里。
1.1.0 的输入是 YUV420P12，经 RPU 矩阵、PQ、DEE IPT/tone、BT.1886、BT.709 矩阵，
**最后**才到 10-bit 4:4:4 YUV。

【假设】建议把可复用部分固定成两个小接口（名称仅示意，不是要求的生产签名）：

```text
(1) 新 cm_offline RGB16 renderer（逐行或逐块）
    - 输入：YUV420P12 经新的输入 stage + cm_offline kernel A/tone/65³ LUT
    - 内部得到 gamma-encoded target RGB16（0..65535，BT.709/BT.1886 目标）
    - L5 的“哪些像素参加/不参加 tone”语义在这一层决定（见 §3）
    - 输出：一行 4:4:4 RGB16（或等价的 float 归一化 RGB）

(2) 可复用的 output stage
    - (2a) rgb16_row -> y10/u10/v10  (4:4:4, 每样本 0..1023)
          使用 1.1.0 的固定 BT.709 limited 输出常数和同一舍入顺序；
          **不做 BT.1886**（RGB16 已经是目标 gamma 编码）
    - (2b) Chroma420Downsampler
          输入完整宽度的 4:4:4 10-bit U/V 行；
          水平 9-tap -> 12 行环形缓冲 -> 垂直 12-tap -> <<6 -> 写出 4:2:0 行
    - 输出：Y/U/V 16-bit 平面（stride 合同不变），交给现有 VS 封装的写指针
```

**关键约束**：`(2b)` 必须处理整帧的所有像素，包括 L5 active area 外和
L5 边界；不得先在 (1) 里裁剪、黑填或按 active area 拼接后再下采样。

## 2. 建议的数据流图

```mermaid
flowchart TD
    A["RPU frame f<br/>has_l5, l5 offsets, L2/L8 selected metadata"] --> B["新 cm_offline CM2.9 RGB16 renderer<br/>input stage → tone → 65³ LUT"]
    B --> C["RGB16 4:4:4 rows (gamma-encoded target)<br/>L5 pixel selection already applied here"]
    C --> D["(2a) rgb16_row → y10/u10/v10<br/>1.1.0 fixed BT.709 limited constants<br/>fma 1023 → M → +64/+512 → clamp → +0.5/trunc"]
    D --> E["(2b) horizontal 9-tap on whole row<br/>clamp >>12 [0,1023]"]
    E --> F["12-row ring buffer"]
    F --> G["vertical 12-tap rows 2r-5..2r+6<br/>(+256)>>9 clamp [0,1023], <<6"]
    D --> H["Y10 << 6 → Y16 row"]
    G --> I["U16/V16 chroma rows"]
    H --> J["YUV420P16 planes (per-plane stride)"]
    I --> J
    J --> K["VS ModifyFrame: wrapper props<br/>BT.709 / Limited / Chroma Left"]
```

```text
RPU frame f ──► cm_offline RGB16 renderer ──► RGB16 4:4:4 row (L5 semantics applied)
                                                    │
                                                    ▼
                                 [2a] RGB16 → 10-bit 4:4:4 Y/U/V  (reuse exact constants/order)
                                                    │
                      ┌─────────────────────────────┴─────────────────────────────┐
                      ▼                                                           ▼
             Y10 <<6 → out.y row                                   U10/V10 → [2b] whole-frame chroma
                                                                             downsampler → U/V <<6
```

## 3. L5 应放在哪一侧（建议，不是已确认）

【源码/文档事实】1.1.0 的 L5 语义作用于 **tone 阶段**：
active area 内跑 `color_row_scalar`（含 L2 tone map + luma/chroma gain）；
区外跑 `color_row_scalar_bypass`，只把第 7 步替换成 `If=I, Pf=P, Tf=T`，
其余（YUV→RGB、PQ、矩阵、IPT clamps、BT.1886、输出矩阵、量化）都保留。
颜色降采样在逐行函数返回后全帧进行（`src/cm29_frame.cpp:305-319`）。
因此：

- 【假设】新接口建议的放置：**L5 的像素选择由新的 cm_offline tone/输入
  renderer 完成，output stage (2a)/(2b) 对 L5 一无所知**；它只收到已经
  按 L5 规则处理好的 RGB16 行，然后全帧统一滤波。
- 【未确认】cm_offline CM2.9 的“tone stage”到底是什么（base rational、
  L2 trim、65³ LUT 哪几步属于可被 L5 旁路的步骤）。《V1_2_PLAN》§0.1 只写
  “L5 保留 1.1.0 规则”，没有给出 cm_offline 数学下的步骤映射。
  在本审计中不决定；需要 lead 单独确认。
- 【未确认】1.1.0 的 R07 右缘 tail bypass 是旧 AVX2 renderer 的观测规则
  （W≥8 时 `right_eff=max(R,min(R+pad,8))`，`pad=(-W)%8`），是否也套到
  新 cm_offline 路径，计划中没有写。它属于“tone 生效范围”问题，不是
  output stage 问题。

## 4. 边界与缓冲合同（建议沿用 1.1.0 的契约）

【源码/文档事实】1.1.0 的 native 契约（`src/cm29_frame.hpp:79-138`、
`src/cm29_api.h:68-118`）：

- 尺寸：even，>=2x2；width/height <= INT_MAX。
- 平面：每个 plane 有独立 byte stride；指针 2-byte 对齐；stride 为偶数
  bytes 且 >= 该行 active bytes；不能有 row*stride 溢出。
- 输出只写 active samples，不写 padding；输入不被修改。
- 内存：无 full-frame 中间缓冲；只有 width 级行缓冲 + 12 行 chroma ring。
- 输出格式：YUV420P16，所有样本是 10-bit code << 6，低 6 位为 0。

【假设】新 output stage 应保留这些合同。若新实现用 full-frame 4:4:4 中间
缓冲做参考/测试实现，不应作为生产内存模型；生产必须能按行流式入、按
chroma 行出。`Chroma420Downsampler` 需要一个显式 `finish()`（或等价状态）
来输出最后 `H/2` 行 chroma（第一行 chroma 最早在 6 个 luma 行之后才完整）。

## 5. 输入 scale 的未决点（必须在 spec 里钉死）

【源码/文档事实】1.1.0 的 step 12 假定进入矩阵的 Rv/Gv/Bv 是 float32
（由 BT.1886 表产生，约 0..1）；它先做 `fma(Rv, 1023, 0)`，然后乘固定
`rgb_to_yuv`，加 64/512/512，clamp，`trunc(x+0.5f)`。

【源码推导/可复现实测】对 RGB16 输入有多个“看起来一样”的归一化顺序：
`rgb16 * f32(1023/65535)`、`rgb16/65535 * 1023`、`(rgb16*1023)/65535`、
`float64 归一化后 cast f32`。在 1,000,000 个随机 RGB16 样本的玩具测试中，
这些顺序与 `rgb16 * f32(1023/65535)` 在 20–29 / 3,000,000 个 10-bit
样本上差 1 个码（见 `logs/scaling_variants.log`；该测试未用 FMA，是
数量级演示，不是精确的 production 比较）。
【假设】建议：在 spec 中固定**一个**有名字的公式并把它作为测试 oracle；
例如“`float32(rgb16) * f32(1.0f/65535.0f)` 得到 [0,1] float，然后再走
1.1.0 的 `fma(...,1023,0)` 与固定矩阵”。不要在各实现中各自挑一种。
