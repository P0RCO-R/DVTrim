> **用户最终决策（2026-12-23 19:52）**：① L8 首块 TID 一律使用；L2 仍只认 {1,28,49}，其他 L2 target 不用于 trim + warning（任何非白名单 L2 target 都 warning；任何 L2 仍禁用该帧 L8；无已知 L2 则中性）；② L5 区外 neutral L2 trim，仍做 base curve + 65³ LUT，L5 几何/R07 沿用 1.1.0；③ RGB16→0..1023 用 `f32(rgb16)*f32(1023/65535)`；④ LUT 块起点/payload 修正、参考 XML 扁平化 shot/frame + RPU 顺序、bridge max 8/5、DEE engine 只发 SHORT_RPU。
>
> **复核修正（2026-12-23，P1_design_review）**：10 条关键事实声明 confirmed；需修正：① 65³ LUT `0x11c44a0` 是含 31 B 头的块起点，payload 在 `0x11c44bf`；② 参考 XML 必须扁平化 shot/frame + 保留 RPU 顺序（原始 XML 对 shot+frame 混合 TID 会不一致）；③ 官方对非 `{1,28,49}` target 会使用 L2/L8 trim（L2 近似较小 target 优先，T16 组合可能插值），用户决策 ② 的“未知→中性”是有意偏差；L8 白名单 `{1,28,49}` 会误伤标准 TID27/48；L2 未知+已知并存时需 warning；④ libdovi validate 上限 L2=8/L8=5；⑤ `dvt_create_ex(engine=DEE)` 只发 SHORT_RPU；⑥ L2 TID 映射非单射。详见 [P1_design_review.md](P1_design_review.md)。
>
> **用户决策（2026-12-23 19:27）**：① L8 多块按 RPU 位流顺序，参考 XML 重建保留 RPU 顺序；② 未知 L2 target / 未知 L8 TID 视为不可用，无已知 TID 则中性 + warning，不报错；③ 65³ LUT + PQ 表允许嵌入并分发（按现有四表同样方式，附来源/NOTICE）；④ 先 test-only RGB16→RGB16 验收，再 YUV420P12→RGB16；⑤ warning ABI 用 `dvt_create_ex`/`dvt_warning_event`，旧 `dvt_create` 默认 cm_offline，DEE legacy 用 `engine=1`；⑥ L5 bypass 等 P0-5；⑦ CM29Params C++ 求解器与 Python 参考网格对照。
>
> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p1_design/REPORT_p1_design.md`。P1-A 设计（元数据选择层决策 C、warning 机制、模块架构、C++/AVX2 接口、测试矩阵、风险）。**待独立复核**；未修改 `DVTrim/src`、`DVTrim.py`、构建文件或 git。材料（`interface_draft.hpp`、`results_p1_design.json`、`probe/`）已提交在 `experiments/v1_2/p1_design/`。
>
> 结论标签：`[源码推导]` / `[实验假设]` / `[尚未确认]`；阶段 0 的 `[官方实测]` 见 P0 报告。

# DVTrim 1.2.0 阶段 1 设计报告：元数据选择层（决策 C）、warning 机制与模块架构

- 日期：2026-12-23
- 角色：独立设计子智能体 `p1-meta-design`（当前唯一运行的子智能体）
- 范围：P1-A（1.2.0 元数据选择层 + warning + 模块架构 + C++/AVX2 数学移植接口 + 测试矩阵 + 风险）
- 约束：未修改 `DVTrim/src`、`DVTrim/DVTrim.py`、构建文件、git；未 commit/push；所有写入仅在 `/mnt/data/DV/work/v1_2/p1_design/`。本报告是设计，不是实现。
- 标签约定：
  - `[官方实测]` = 阶段 0 的 cm_offline / GDB / dovi_tool 实际运行结论（P0 报告已记录）；
  - `[源码推导]` = 本报告从现有 1.1.0 源码、libdovi 3.3.2 源码、dovi_tool 生成结果推导；
  - `[实验假设]` = 机制性推断，尚未被独立实验穷举；
  - `[尚未确认]` = 证据不足，实施前需 lead/用户/实验确认。
- 证据材料：
  - 现有源码：`DVTrim/src/*`、`DVTrim/rpu_bridge/src/lib.rs`、`DVTrim/DVTrim.py`、`DVTrim/CMakeLists.txt`、`DVTrim/tests/native/*`；
  - 阶段 0 报告：`DVTrim/docs/V1_2_PLAN.md`、`DVTrim/docs/v1_2/experiments/P0_1b_review.md`、`P0_2_review.md`、`P0_3b_review.md`、`P0_3c_review.md`；
  - libdovi 3.3.2：`~/.cargo/registry/src/index.crates.io-*/dolby_vision-3.3.2/src/rpu/*`；
  - 本报告新增探针：`/mnt/data/DV/work/v1_2/p1_design/probe/`（dovi_tool 2.3.4 从 P0-1b XML 生成的 RPU 与 JSON 导出）。

---

## 0. 结论速览（给 lead）

1. **必须新增一条与 1.1.0 并行的 cm_offline 路径**，而不是改 1.1.0 的 `FrameMetadata`/`ToneCache`/`select_trims`。1.1.0 的 DEE 数学、四张固定 LUT、`cm29_rpu` 策略（R05：重复 2081 报错、整片无 2081 报错、只认 2081、忽略 L8）与决策 C 直接冲突，保留为 legacy 最安全。
2. **RPU 没有 shot/frame 作用域**。libdovi 的 `DoviRpu`/`VdrDmData` 是逐帧结构；shot 级元数据由编码器（dovi_tool `generate`）在生成时铺到每一帧，frame 级同 TID 通过“替换”覆盖 shot 级。DVTrim 读 RPU 时只能按“该帧 RPU 块列表”处理；shot/frame 合并已经物化在 RPU 里。`[源码推导]`
3. **L2 没有 TID 字段，TID 由 `target_max_pq` 推断**：TID1=2081、TID28=2851（600 nit）、TID49=3079（1000 nit）。L8 的 TID 是显式 `target_display_index`。`[源码推导]`（libdovi `xml/parser.rs` + `utils.rs`；本报告用 dovi_tool 生成的 RPU JSON 核对）
4. **L8 多块“第一个 L8 块 TID”规则与 RPU 块顺序强相关，而 dovi_tool 写出 RPU 前会按 `(level, target)` 排序**（L8 按 TID 升序），因此 RPU 中的 L8 顺序不等于原 XML 文档顺序。DVTrim 只能按 **RPU 位流顺序**执行“第一个 TID 锁定 + 同 TID 后者生效”。**验收用的 RPU 重建参考 XML 必须保留 RPU 块顺序**，否则 L8 多块用例会与 cm_offline 不一致。`[源码推导]`（dovi_tool 2.3.4 探针：`lEightFrameOrderB.xml` 的 L8 顺序 T28→T1，RPU 中变为 T1→T28）
5. **L8Trim 与 L2 Trim 使用同一 12-bit 编码**：XML `<L8Trim>` 的 lift/gain/gamma/chroma/sat/ms 经 libdovi XML parser 用与 `<Trim>` pos3–8 完全相同的公式编码成 `trim_slope/offset/power/chroma_weight/saturation_gain/ms_weight`。RPU 里只有这 6 个 12-bit 字段，没有 lift/gain 原值；C++ 层直接 1:1 映射，不再做 lift/gain 转换。`[源码推导]`（`xml/parser.rs` 的 `parse_level2_trim` 与 `parse_level8_trim` 对照；RPU JSON 中 L8Trim=0.4 的 `trim_slope=1229` 与 L2 lift=0.4 相同）
6. **新 bridge 必须读 `cmv40_metadata`**：当前 `rpu_bridge/src/lib.rs` 只遍历 `DmData::V29`；L8 位于 `DmData::V40`（`CmV40DmData::ALLOWED_BLOCK_LEVELS = [3,8,9,10,11,254]`）。L8-only RPU 的 v29 容器通常仍有 L1/L5/L6，没有 L2；v40 容器有 L3/L8/L9/L11/L254。`[源码推导]`（libdovi `cmv29.rs`/`cmv40.rs`；dovi_tool 探针 `l8.json`）
7. **warning 用新 C ABI 事件回调**（`dvt_warning_event` + `dvt_warning_fn2` + `dvt_create_ex`），不修改现有 `dvt_warning` 布局；旧 `dvt_create` 继续只发短 RPU warning。所有元数据 warning 在 **create 时**计算并回调（RPU 只解析一次），render 不产生 warning，天然线程安全且不改变渲染。`[源码推导]`/设计选择
8. **1.1.0 与决策 C 的冲突**（必须显式处理）：
   - 1.1.0 R05：重复 2081 报错、整片无有效 2081 报错、只认 2081、其他 target 用中性、忽略 L8；决策 C：不报错、TID 回退、无 L2 才用 L8、L8 fallback、重复后者生效。→ 新路径独立实现；DEE legacy 保留旧策略。
   - 1.1.0 `select_trims` 有“无 L5 时 `trim_offset>2048` 夹到 2048”的 DEE 策略；cm_offline 的 L2 直接公式没有这个夹取，1.2.0 offline 路径不应使用它（`[尚未确认]` 需用无 L5 + offset>2048 的 cm_offline 用例确认）。
   - 1.1.0 只读 v29、忽略 v40；新路径必须读 v40 的 L8。
9. **L5/输出阶段是接口边界**：本设计把 `RGB16 → YUV420P16` 与 L5 旁路语义留给 P0-5 报告；新 row kernel 输出 **RGB16**，输出阶段单独注入；L5 只负责把 row 分成 full/bypass 段。**不要在本设计上直接实现 L5 bypass 的数学**。
10. **输入 `YUV420P12 → RGB16` 的量化是 RGB 0 LSB 验收的前置未决项**：1.1.0 的 `norm_scale=0x37800080` 实际是 **1/65535**（不是 1/65536），与 cm_offline 的 `code/65535` 刻度一致；剩余问题是 YUV→RGB 的矩阵/整数升采样能否精确还原原 RGB16、以及应把 float R 直接喂给 kernel A 还是先 `round(R*65535)` 量化。必须由 lead 指定测试夹具（YUV 如何从 RGB16 生成）。建议提供 test-only 的 RGB16→RGB16 路径，先把 kernel A/B/LUT 的 0 LSB 验收与 YUV 输入解耦。`[尚未确认]`
11. **65³ LUT 数据**：target 1 block 4，偏移 `0x11c44a0`，31 字节头，`3×65³` uint16，原始 1,647,750 字节，sha256 `c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3`（本报告从 cm_offline 6.0.0-alpha1 读取核对）。PQ 表 LUT0/1/2 = 932/944/1025 float32，共 2901 个 float（约 11.3 KiB），不是计划里写的“932+943 ≈ 7.5 KiB”。分发权限需与现有四表一并确认。`[源码推导]`
12. **版本/兼容**：`dvt_version()` 升到 `1.2.0`；旧 `dvt_create` 默认切到 cm_offline（决策 1）；DEE legacy 通过 `dvt_create_ex` 的 `engine=1` 访问；旧 1.1.0 Python 会因版本检查拒绝 1.2.0 库（这是有意的，避免静默行为变化）。

---

## 1. 现状盘点（1.1.0，只读）

### 1.1 数据流、生命周期、缓存、L5、帧对齐、错误

#### 1.1.1 入口与数据流

- `dvt_create(rpu_path, video_frames, warn, warn_user, &clip, err, cap)`（`src/cm29_api.cpp:105-169`）：
  1. 校验 `out_clip`、路径非空、`video_frames>0` 且不超 `uint32_t/size_t`；
  2. `parse_rpu_file(path, video_frames)` 解析一次，得到 `RpuTimeline`（`std::vector<FrameMetadata> frames` + 可选短 RPU warning + message）；
  3. 新建 per-clip `ToneCache`；
  4. 若 `timeline.warning` 且 `warn!=NULL`，在 create 内同步调用一次旧 `dvt_warning` 回调；回调异常被 `catch(...)` 吞掉，不跨 C ABI；
  5. 返回 `dvt_clip`。
- `dvt_clip`（`cm29_api.cpp:96-99`）只有 `unique_ptr<ToneCache> cache` 和 `RpuTimeline timeline`；没有其他状态。
- `dvt_render(clip, frame_index, width, height, in, out, opts, err, cap)`（`cm29_api.cpp:179-258`）：
  1. 校验 clip/in/out；`opts==NULL` → AVX2 row kernel + AVX2 L5 bypass；`opts->kernel==DVT_KERNEL_SCALAR(0)` → scalar row kernel；其他 kernel 或非零 reserved → `DVT_E_ARG`；
  2. 帧号越界 → `DVT_E_FRAME_INDEX`（消息含 `video_frames`）；
  3. 取 `FrameMetadata frame = timeline.frames[frame_index]`；
  4. `cache->get(frame)` 得到 `shared_ptr<const ToneTables>`（线程安全，同 key 并发共享一次构建）；
  5. `render_frame_12to16(width, height, fin, fout, frame, *tables, color_row, color_row_bypass)`；
  6. 捕获 `bad_alloc`→`DVT_E_NOMEM`、其他 `std::exception`→`DVT_E_RENDER`（消息带 `frame N: ...`）。
- `dvt_destroy` 删除 clip；析构 noexcept，异常被吞。

#### 1.1.2 渲染管线

`src/cm29_frame.cpp` 的 `render_frame_12to16`（注释见 `src/cm29_frame.hpp`）：
- 输入 YUV420P12：Y 左移 4 位进 16 位中间量；U/V 先垂直 `(3a+b+2)>>2`，再水平 8 抽头 `(acc+2048)>>12`，限幅 [0,4095]，再左移 4 位；得到 16 位左对齐 4:4:4。
- 每行调用注入的 `ColorRowFn`：`color_row_scalar` / `color_row_avx2` 或 bypass 版本，输出 10-bit 4:4:4 Y/U/V。
- 输出阶段：U/V 4:4:4→4:2:0（水平 9 抽头 `>>12` 截断、垂直 12 抽头 `(+256)>>9`、限幅 [0,1023]）；三平面 `<<6` 装 YUV420P16。
- 内存：无全帧中间量，只有宽度行缓冲和 12 行色度环；适合 1920×1080 流式。
- 浮点：`ScopedFpEnv`（保存/恢复 x87/SSE/MXCSR，round-to-nearest、FTZ/DAZ off）；`-ffp-contract=off -fno-fast-math`。
- 输入/输出指针、步长、2 字节对齐、行溢出、输入样本 ≤4095 都校验；宽度/高度必须偶数且 ≥2。

#### 1.1.3 L5

- `FrameMetadata::has_l5` + `L5ActiveArea{offset_top,offset_bottom,offset_left,offset_right}`；`copy_extension` 从 bridge 的 `has_l5/l5_*` 复制（`cm29_rpu.cpp:85-90`）。
- `render_frame_12to16`：若 `has_l5`，有效区为 `[left, width-right) × [top, height-bottom)`；空有效区在写任何输出前 `invalid_argument`；原始 offsets 不取偶、不裁剪、不自动修正。
- 有效区内走 `color_row`（完整 tone map）；区外走 `color_row_bypass`，**只旁路 L2 tone-map 步骤**（T1/T2/T3 与亮度/色度增益），其余 YUV→RGB、PQ、IPT、PQ EOTF、LMS→RGB、BT.1886、RGB→YUV 仍执行；色度降采样对全帧统一做，边缘色度会渗入有效区。
- `R07` 右边缘：宽度 ≥8 时有效右边距 `max(R, min(R+pad,8))`，`pad=(-W)%8`；宽度 <8 用原始右边距；有效右边距覆盖全宽时整行 bypass。
- 无 L5 时 `has_margins=false`，整行 `color_row`；`select_trims` 在无 L5 时把 `trim_offset>2048` 夹到 2048（DEE 专属策略，见 §1.4）。
- 动态 L5 逐帧生效，不继承（`no-DM` 继承帧除外，见下）。

#### 1.1.4 帧对齐、短 RPU、长 RPU

`cm29_rpu.cpp:117-240`：
- `rpu_frames = min(nals.size(), video_frames)`；只解析前 `rpu_frames` 个 NAL；尾部多余 NAL（含损坏/重复）忽略，不报错。
- 空 NAL 不跳过，按零基帧号报错（`RPU frame k: empty NAL`），避免后续帧移位。
- 每个 NAL 通过 `parse_one_nal` → bridge `dvt_rpu_parse_nal`；libdovi 解析失败/CRC 失败抛出，外层加 `RPU frame k: `。
- 短 RPU（`video_frames > rpu_frames`）：把最后一帧**完整解析后的有效元数据**（含 L5、L2 选择结果、矩阵、source）复制到 `rpu_frames..video_frames-1`；`frame_index` 重写为零基；发一次旧 `RpuWarning{video_frames,rpu_frames,padded_frames}` 和 message；不是重复画面，也不是重复“最后一次非中性 L2”。
- 长 RPU：不警告；尾部忽略。
- 首帧必须有 DM；否则 `no DM metadata and no previous frame to inherit`。

#### 1.1.5 DM 继承

- `has_dm==0`（`vdr_dm_metadata_present_flag==0`）：继承上一帧**完整解析后的** `FrameMetadata`（base + 扩展块 + 已选 L2 + L5），`has_dm=false`，`frame_index` 更新（`cm29_rpu.cpp:151-160`）。首帧无 DM → 报错。
- 独立 DM（`dm_compressed==0`）：base 与扩展块都是本帧的；必须有 L1；若没有 2081 L2，保留 L1、`l2_blocks` 为空（本地中性）；重复 2081 → 报错。
- 压缩 DM（`dm_compressed==1`）：base（source/matrices/offsets）继承上一帧；扩展块（L1/L2/L5）不继承，来自本帧；必须有 L1；上一帧不存在 → 报错；重复 2081 → 报错（`cm29_rpu.cpp:177-202`）。
- `scene_refresh_flag`/`affected_dm_metadata_id`/`current_dm_metadata_id` 当前不参与策略；1.1.0 R04 实测场景刷新组合 111/000/101 不改变结果。`[官方实测]`

#### 1.1.6 错误与 warning 汇总（1.1.0）

- 报错（`std::runtime_error`，create 阶段）：
  - 文件打不开/读失败/空 RPU/无 NAL；
  - 单帧解析/CRC 错误（含帧号）；
  - 空 NAL；
  - 首帧无 DM；压缩 DM 无上一帧 base；独立/压缩 DM 缺 L1；
  - 重复 2081（含帧号与出现次数）；
  - 整片没有任何有效 2081（`RPU has no effective L2 block with target_max_pq 2081`）；
  - `video_frames==0`、`video_frames` 超范围等参数错误（`DVT_E_ARG`）。
- 渲染期错误（`DVT_E_RENDER`）：尺寸/指针对齐/步长/样本越界/L5 空有效区、`compute_cm_params`/`build_tone_tables` 的 `invalid_argument`、cache 构建异常等；消息带帧号。
- warning：**只有短 RPU**，旧 `dvt_warning` 结构（video/rpu/padded + message），create 内一次；`warn==NULL` 静默。
- 没有 per-frame warning、没有元数据 warning 代码。

### 1.2 `BridgeRpuInfo` 与 libdovi 能力

#### 1.2.1 当前 bridge 暴露字段（`rpu_bridge/src/lib.rs:17-47`，C++ 镜像 `cm29_rpu.hpp:68-93`）

| 字段 | 含义 |
|---|---|
| `has_dm`, `dm_compressed` | DM 存在、压缩标志 |
| `has_l1`, `l1_min_pq/l1_max_pq/l1_avg_pq` | 第一个 L1（v29） |
| `source_min_pq/source_max_pq/source_diagonal` | source 端点 |
| `ycc_to_rgb_coef[9]`, `ycc_to_rgb_offset[3]` | 输入 YUV→RGB（/8192、/4096） |
| `rgb_to_lms_coef[9]` | DEE 输入 LMS（1.2.0 offline 不用） |
| `has_l5`, `l5_top/bottom/left/right` | 第一个 L5（v29） |
| `l2_2081_count`, `trim_slope/offset/power/chroma_weight/saturation_gain`, `ms_weight` | 只统计/保存第一个 2081 L2；不暴露其他 target、不暴露 L8 |

`BridgeRpuInfo` 固定 96 字节，有 `static_assert` 偏移校验；旧 `dvt_rpu_parse_nal` 继续保留。

#### 1.2.2 libdovi 3.3.2 可获取的信息（源码推导）

- 容器：
  - `VdrDmData`（`rpu/vdr_dm_data.rs`）有 `compressed`、`affected_dm_metadata_id`、`current_dm_metadata_id`、`scene_refresh_flag`、矩阵/offset、`source_min_pq/source_max_pq/source_diagonal`、`cmv29_metadata: Option<DmData>`、`cmv40_metadata: Option<DmData>`。
  - `DmData::V29(CmV29DmData)`：`ALLOWED_BLOCK_LEVELS = [1,2,4,5,6,255]`。
  - `DmData::V40(CmV40DmData)`：`ALLOWED_BLOCK_LEVELS = [3,8,9,10,11,254]`。
  - 解析顺序：先读 v29 容器，再在剩余 bit 足够时读 v40 容器（`vdr_dm_data.rs:84-110`）。
- L1：`ExtMetadataBlockLevel1{min_pq,max_pq,avg_pq}`，在 v29；规范最多一个；libdovi `CmV29DmData::validate` 检查 `level1_count<=1`（但 `parse_unspec62_nalu` 是否调用 validate 需看路径；当前 bridge 取第一个）。
- L2：`ExtMetadataBlockLevel2{target_max_pq, trim_slope, trim_offset, trim_power, trim_chroma_weight, trim_saturation_gain, ms_weight}`；**没有 TID 字段**；`ms_weight` 13-bit signed（>4095 时减 8192）；`target_max_pq` 是 12-bit；v29 可有多个 L2（不同 target，或畸形重复）；当前 bridge 只保留 2081。
- L5：`ExtMetadataBlockLevel5{active_area_left_offset,right_offset,top_offset,bottom_offset}`；v29；当前 bridge 取第一个。
- L8：`ExtMetadataBlockLevel8{length, target_display_index, trim_slope, trim_offset, trim_power, trim_chroma_weight, trim_saturation_gain, ms_weight, target_mid_contrast, clip_trim, saturation_vector_field0..5, hue_vector_field0..5}`；在 v40；`target_display_index` 即 TID（1/28/49 等）；`length` 10/12/13/19/25 决定哪些字段存在于位流。**`parse` 用 `..Default::default()` 初始化，缺省字段在运行时是中性值 2048/128（不是 0）**（`level8.rs:190-215` 的 `Default`；文件顶部注释“default to zero”是陈旧表述）；`ms_weight` 12-bit unsigned；当前 bridge 完全不读 v40。`[源码推导]`
- L4/L6/L9/L10/L11/L254/L255：可读，但 CM2.9 target 1 选择/参数不需要；L254 的 `dm_version_index` 可辅助判断 CM 版本，但本设计不因 CM4.0 拒绝（只使用 L8 fallback）。
- DM 继承：libdovi 只解析 `compressed` 标志和 ID，不做继承解析；`affected_dm_metadata_id`/`current_dm_metadata_id` 当前无人消费。1.1.0 用“继承上一帧”的简化规则。
- CRC：`DoviRpu::parse_unspec62_nalu` 会校验 CRC32；失败返回错误字符串（`rpu/dovi_rpu.rs:121-137`）。
- **shot/frame**：libdovi 的 RPU 结构里没有 shot/frame；只有 XML parser 的 `<Shot>`/`<Frame>`，`generate.rs:155-185` 把 shot 块铺到 shot 内每一帧，frame edit 再 `replace_metadata_block`。`[源码推导]`
- `sort_blocks`：`WithExtMetadataBlocks::update_extension_block_info()` 在 `add_block`/`replace_*` 后调用 `sort_by_key(sort_key)`；L2 sort_key `(2, target_max_pq)`，L8 sort_key `(8, target_display_index)`；`parse` 不排序。`[源码推导]`
- 因此：
  - **L2 TID** = 由 `target_max_pq` 推断：2081→TID1，2851→TID28，3079→TID49（PQ(100/600/1000 nit) 的 12-bit 码；libdovi `nits_to_pq_12_bit` 计算：100→2081、600→2851、1000→3079）。
  - **L8 TID** = 显式 `target_display_index`。
  - **RPU 块顺序**：dovi_tool 生成的 RPU 是排序后的（L2 按 target 升序、L8 按 TID 升序）；libdovi 解析保持位流顺序。`[源码推导]` + 本报告探针。

#### 1.2.3 本报告探针（dovi_tool 2.3.4，`probe/`）

用 P0-1b 的 XML 生成 RPU 并 `dovi_tool export -d all=json=...` 核对（不是修改源码）：

| XML 用例 | XML 中的 L8 顺序 | RPU 中的 L8 顺序（target_display_index, trim_slope） | 结论 |
|---|---|---|---|
| `lEightTidOne` | frame L8 T1=0.4 | T1, 1229 | L8 在 v40；v29 无 L2，有 L1/L5/L6 |
| `lEightFrameOrderB` | frame L8 T28=0.4, T1=0.2 | **T1 1638, T28 1229** | RPU 按 TID 排序，丢失 XML 文档顺序 |
| `lEightShotTwentyEightFrameOne` | shot L8 T28=0.4, frame L8 T1=0.2 | **T1 1638, T28 1229** | 同上 |
| `twentyEightLiftLEightOneTwo` | L2 T28=0.4 + L8 T1=0.2 | L2: [2851, 1229]；L8: [T1, 1638] | L2/L8 分属 v29/v40；L2 存在时 L8 应被忽略 |
| `tidOneLiftTwentyEightNeutral` | L2 T1=0.4, T28=0 | L2: [(2081,1229),(2851,2048)] | L2 按 target 升序；TID 优先级需按 TID 而非顺序 |
| `dupLiftNeutralShot` | shot L2 T1=0.4, T1=0 | L2: 仅 1 个 neutral（2048） | dovi_tool 在生成时已把重复 TID 折叠为“后者”，RPU 不含重复 |
| `fortyNineLiftLEightOneTwo` | L2 T49=0.4 + L8 T1=0.2 | L2: [3079,1229]；L8: [T1,1638] | TID49 → 3079 |

关键影响：
- **L8 多块规则必须按 RPU 顺序**；dovi_tool 生成的 RPU 中 L8 顺序是 TID 升序，因此“第一个 L8 块 TID”在实践中等于“最低 TID 的 L8 块”。这与 XML 原始文档顺序可能不同；验收参考 XML 若按 RPU 顺序重建，则 DVTrim 与 cm_offline 一致；若参考 XML 按原始 XML 顺序重建，则不一致。`[源码推导]` + `[尚未确认]`（参考 XML 生成器尚未定义 L8 顺序）
- **重复 L2 同 TID** 在 dovi_tool 路径下不会出现在 RPU；DVTrim 对“畸形/其他编码器产生的重复 L2”仍按决策 C 后者生效并 warning。官方 cm_offline 对原始重复 RPU 的行为 `[尚未确认]`（P0-1b 的重复用例是 XML 层，cm_offline 直接读 XML）。
- **L8Trim 编码**：L8 `trim_slope=1229` 对应 L8Trim lift=0.4，与 L2 lift=0.4 的 `trim_slope=1229` 相同；1:1 映射成立。`[源码推导]`

### 1.3 可复用 / 需新并行模块

| 模块 | 1.1.0 文件 | 1.2.0 处理 |
|---|---|---|
| C ABI | `cm29_api.h` | 保留旧声明；新增 `dvt_create_ex`/warning 类型（见 §3） |
| C ABI 实现 | `cm29_api.cpp` | 最小改动：`dvt_clip` 增 engine/offline 字段；`dvt_create` 默认 offline；`dvt_create_ex`；`dvt_render` 按 engine 分支 |
| DEE RPU 策略 | `cm29_rpu.hpp/cpp` | **原样保留**，仅 DEE legacy 使用；新 offline 用新 parser |
| DEE 类型 | `cm29_types.hpp` | 原样保留 |
| DEE 参数/曲线 | `cm29_tables.hpp/cpp` | 原样保留；新 offline 参数 builder 独立 |
| DEE 缓存 | `cm29_cache.hpp/cpp` | 原样保留（ToneCache）；offline 新 `OfflineParamsCache`；`ScopedFpEnv` 可复用（或复制） |
| DEE 颜色/帧/AVX2 | `cm29_color.*`、`cm29_frame.*`、`cm29_avx2.*` | 原样保留；offline 新并行模块（不能改 DEE 的 row signature/四表） |
| 固定四表 | `cm29_fixed.hpp` + `cm29_data/*` + 生成脚本 | 原样保留；offline 新增 PQ 表 + 65³ LUT 数据，不复用 DEE 四表 |
| Rust bridge | `rpu_bridge/src/lib.rs` | 保留 `dvt_rpu_parse_nal`；新增 v2 函数/结构（读 v29+v40 全量 L2/L8） |
| Python | `DVTrim.py` | 升版本；改 `dvt_create_ex`/新 warning；engine 选项；props 保留 |
| 构建 | `CMakeLists.txt` | 加 offline 源文件、数据生成、测试；DEE 目标不变 |
| 测试 | `tests/native/*`、`tests/test_vs.py` | 旧测试保留；新增 offline 测试与 1.1.0 DEE 回归 |

**不覆盖原则**：offline 的 `OfflineCm29Params` 与 DEE 的 `Cm29Params` 是两个不同类型；offline 的 `OfflineFrameMeta` 与 DEE 的 `FrameMetadata` 分离；offline 的四张固定 LUT 仍用 DEE 的 `cm29_data/`，新数据放 `cm29_data/`（`lut_a.u16`、`pq_a.bin`、`mat_a.bin`）；`cm29_fixed_data.cpp` 生成内容不变。

### 1.4 与 1.1.0 的明确冲突（必须记录）

| # | 1.1.0 行为 | 决策 C / 1.2.0 | 处理 |
|---|---|---|---|
| C1 | 重复 2081 → 报错（`cm29_rpu.cpp:168-176,197-201`） | 不报错，后者生效 + warning | offline 新 parser；DEE 保留 |
| C2 | 整片无有效 2081 → 报错（`cm29_rpu.cpp:219-221`） | 不报错；无 L2/L8 中性；TID 回退 | offline 新 parser；DEE 保留 |
| C3 | 只认 2081；其他 target L2 被忽略；L8 被忽略 | TID1>TID28>TID49 回退；L8 fallback | offline 新 parser/选择层；DEE 保留 |
| C4 | 无 L5 时 `trim_offset>2048` 夹到 2048（`cm29_tables.cpp:479-485`） | cm_offline L2 直接公式无此夹取 | offline 参数 builder **不**调用 `select_trims`；`[尚未确认]` 用无 L5 用例确认 |
| C5 | 只读 v29；`cmv40` 忽略 | 必须读 v40 的 L8 | bridge v2；DEE 保留旧 bridge 调用 |
| C6 | 1.1.0 R05 产品策略明确“不模拟其他 target 回退” | 决策 C 明确模拟 TID 回退 | 文档/CHANGELOG 说明 1.2.0 行为变更 |
| C7 | 1.1.0 忽略 L8；R05 只认 2081 | L8 fallback 生效 | 同上 |
| C8 | 短 RPU warning 只有旧结构 | 需要元数据 warning + 短 RPU | 新 ABI；旧回调保留 |

> 结论：**不能通过修改 1.1.0 的 `select_trims`/`build_timeline` 来满足 1.2.0**；否则 DEE legacy 回归与 1.1.0 测试会改变。新增并行路径是唯一低风险方案。

---

## 2. 元数据选择层设计（决策 C）

### 2.1 输入模型：RPU 是逐帧的

- 输入：`OfflineRawFrame` 序列（每帧一个 RPU NAL 的解析结果）。
- **没有 shot 对象**：shot 级 L2/L8 在编码时已铺到 shot 内每一帧；frame 级同 TID 通过“替换”覆盖 shot 级。DVTrim 读 RPU 时，**该帧的 L2 列表 / L8 列表就是该帧生效的候选集**。
- **前提**：shot 级元数据必须已被编码器物化到该 shot 的每一帧（dovi_tool `generate` 正是这样做）。若某个编码器只在 shot 首帧写 L2、后续帧不写，DVTrim 无法从 RPU 恢复 shot 作用域；它会按“该帧无 L2”处理（中性或 L8 fallback），这也与“从 RPU 重建的参考 XML”一致。`[源码推导]`/`[尚未确认]`（其他编码器行为）
- 若 RPU 中同一 TID 出现多个块（畸形/其他编码器），按“后者生效”；若同一 TID 在 shot/frame 都出现且编码器未折叠，后者（RPU 顺序靠后）生效。
- **L8 多块顺序**：按 RPU 位流顺序。dovi_tool 会排序，故实践中是 TID 升序；但实现不依赖排序，按 `blocks_ref()` 返回顺序。
- **L2 TID 优先级与顺序无关**：先按 `target_max_pq` 映射 TID，再按 TID 优先级；同一 TID 内取最后一个。
- **target 1 固定**：不提供 target 选项；L2 TID28/49 的 trim 直接用于 target 1（官方实测），L8 TID28/49 同理。
- **CM 2.9 only**：不实现 CM4.0 的 L8 插值/multiscale；L8 只取 `L8Trim` 的 6 个 12-bit trim 字段；mid/clip/vectors 忽略。
- **L5 不参与选择**：L5 逐帧保留；offline 参数不使用 1.1.0 的“无 L5 夹 offset”。

### 2.2 完整选择算法（伪代码）

```text
// 输入：raw（已按 1.1.0 规则完成 no-DM/compressed-DM 继承后的单帧）
// 输出：EffectiveFrameMeta + 该帧 warning 事件（不改变渲染）

function select_frame(raw):
    eff = base fields from raw (frame_index, has_l1/l1 codes, has_l5/l5,
                                source_*, ycc_to_rgb, rgb_to_lms)
    // 1) 是否有任何 L2（任何 TID、任何值、包括 neutral）
    if raw.l2 not empty:
        chosen_tid = 0
        chosen_idx = NONE
        for tid in [1, 28, 49]:                  // 固定优先级
            target = TARGET_CODE[tid]            // 2081 / 2851 / 3079
            idx = NONE; count = 0
            for i in 0..len(raw.l2)-1:
                if raw.l2[i].target_max_pq == target:
                    idx = i; count += 1           // 后者覆盖
            if idx != NONE:
                chosen_tid = tid; chosen_idx = idx
                if count > 1: warn(L2_DUPLICATE, tid, count)
                if tid != 1: warn(L2_TID_FALLBACK, tid)
                break
        if chosen_idx != NONE:
            eff.trim = trim_from_l2(raw.l2[chosen_idx])
            eff.trim_source = L2; eff.selected_tid = chosen_tid
            eff.selected_block_index = chosen_idx
            // L8 完全不参与
        else:
            // 只有未知 target 的 L2；仍然禁用 L8
            warn(L2_UNKNOWN_TARGET, target=first_unknown_target, count=len(raw.l2))
            eff.trim = neutral_trim(); eff.trim_source = Neutral
        // 可选 verbose: if raw.l8 not empty: warn(L8_IGNORED_BY_L2)
        return eff
    // 2) 无 L2：L8 fallback
    if raw.l8 not empty:
        first_tid = raw.l8[0].target_display_index    // RPU 顺序第一个
        if len(raw.l8) > 1: warn(L8_MULTIPLE, first_tid, len(raw.l8))
        idx = NONE; count = 0
        for i in 0..len(raw.l8)-1:
            if raw.l8[i].target_display_index == first_tid:
                idx = i; count += 1                   // 同 TID 后者覆盖
        if count > 1: warn(L8_DUPLICATE, first_tid, count)
        if first_tid in [1,28,49]:
            eff.trim = trim_from_l8(raw.l8[idx])      // 6 字段 1:1
            eff.trim_source = L8; eff.selected_tid = first_tid
            eff.selected_block_index = idx
            warn(L8_FALLBACK, first_tid)              // 无 L2、用了 L8
            if first_tid != 1: warn(L8_TID_FALLBACK, first_tid)
            if L8 extras present and verbose: warn(L8_EXTRAS_IGNORED, flags)
        else:
            warn(L8_UNKNOWN_TID, first_tid)
            eff.trim = neutral_trim(); eff.trim_source = Neutral
        return eff
    // 3) 无 L2 且无 L8
    warn(NEUTRAL_NO_TRIM)
    eff.trim = neutral_trim(); eff.trim_source = Neutral
    return eff
```

辅助定义：

```text
TARGET_CODE = {1: 2081, 28: 2851, 49: 3079}
TARGET_OF_CODE = {2081: 1, 2851: 28, 3079: 49}   // 用于告警/诊断
neutral_trim = {slope:2048, offset:2048, power:2048,
                chroma_weight:2048, saturation_gain:2048, ms_weight:2048}
trim_from_l2(b) = {b.trim_slope, b.trim_offset, b.trim_power,
                   b.trim_chroma_weight, b.trim_saturation_gain, b.ms_weight}
trim_from_l8(b) = 同上（L8 的 6 个 12-bit 字段，ms 为 12-bit）
```

**关于 L2 优先级**：
- 只对 TID∈{1,28,49} 做优先级；其他 `target_max_pq` 视为未知 target。
- 若存在任何 L2（即使只有未知 target），L8 被禁用；若没有已知 TID 的 L2，则中性。`[实验假设]`（决策 C 的“任何 L2” + “无可用 L2/L8 中性”；未知 target 官方行为 `[尚未确认]`）
- 同一 TID 重复：取 RPU 顺序最后一个；warning 只在**被选中 TID**上发；非选中 TID 的重复可选 verbose。`[设计选择]`

**关于 L8 多块**：
- 第一个 L8 块的 TID 锁定；只在该 TID 内取最后一个；其他 TID 忽略。
- 单 L8 块 TID1/28/49 均可用（官方实测）。
- 若第一个 L8 块 TID 未知：锁定后没有可用 trim → 中性；warning。`[尚未确认]`（官方未测未知 TID）
- L8 多块 + 同一 TID 重复：同时发 `L8_MULTIPLE` 和 `L8_DUPLICATE`（聚合）。
- **不**把 L2 的 TID 优先级外推到 L8（P0-1b review 明确反驳）。

**关于 L8 extras**：
- `length>10 && target_mid_contrast != 2048` → mid 非中性；
- `length>12 && clip_trim != 2048` → clip 非中性；
- `length>13 && any(saturation_vector_field != 128)` → satvec 非中性；
- `length>19 && any(hue_vector_field != 128)` → huevec 非中性；
- 以上任一成立且 L8 被选中 → 可选 `L8_EXTRAS_IGNORED`（verbose/低噪声）；不影响渲染。`[官方实测]`（P0-1b review 5.2，限定测试值）
- 注意：`length` 为 10 时缺省字段在 libdovi 中由 `Default` 填为中性值 2048/128（不是 0）；因此“与中性比较”在缺省字段上不会误报。但为清晰/防未来改动，仍建议按 `length` 判断字段是否存在，再比较 2048/128。`[源码推导]`

### 2.3 L8Trim 编码与映射

**RPU 表示** `[源码推导]`：
- L8 块 `trim_slope/trim_offset/trim_power/trim_chroma_weight/trim_saturation_gain/ms_weight` 都是 12-bit 无符号（ms 也是 12-bit）；`ms_weight` 在 L2 中是 13-bit signed（libdovi 把 >4095 的值减 8192）。target 1 SDR 上 `ms_weight` 惰性。
- XML `<L8Trim>` 的 6 个值（lift/gain/gamma/chroma/sat/ms）在 libdovi XML parser 中编码为上述 6 个 12-bit 字段，公式与 L2 `<Trim>` pos3–8 **逐字相同**：
  ```
  trim_slope  = round(((gain+2)*(1-lift/2)-2)*2048 + 2048)   // clamp 0..4095
  trim_offset = round(((gain+2)*(lift/2))*2048 + 2048)       // clamp 0..4095
  trim_power  = round(((2/(1+gamma/2)-2))*2048 + 2048)       // clamp 0..4095
  trim_chroma_weight = round(chroma*2048 + 2048)             // clamp 0..4095
  trim_saturation_gain = round(sat*2048 + 2048)              // clamp 0..4095
  ms_weight = round(ms*2048 + 2048)                          // clamp 0..4095
  ```
- 因此 DVTrim 从 RPU 得到的已经是 12-bit 编码值；**不要**再从 lift/gain 反推/重编码。`[官方实测]`（P0-2 直接公式 0 差；本报告 L8 probe `trim_slope=1229` 对应 lift=0.4）
- `L8Trim[0:6]` 1:1 映射到 L2 pos3–8 的**编码值**（不是 XML 的 lift/gain 原值）；C++ 的 `trim_from_l8` 直接拷贝 6 个字段。

**CM29Params 直接公式**（与 P0-2 一致；double 计算，写 float32）：
```
slope        = (trim_slope / 2048.0 + 1.0) / 2.0        // = trim_slope/4096 + 0.5
offset       = (trim_offset / 2048.0 - 1.0) / 2.0       // = trim_offset/4096 - 0.5
power        = (trim_power / 2048.0 + 1.0) / 2.0
chromaWeight = (trim_chroma_weight - 2048.0) / 4096.0
edgeWeight   = 1.0 + (trim_saturation_gain - 2048.0) / 4096.0
msWeight     = (ms_weight - 2048.0) / 2048.0             // CM2.9 SDR target 1 惰性
```
`field_5c=4.0`、`field_64=0.5`、`slope_min/mid/max=0`。`msWeight` 对 L8 12-bit 与 L2 13-bit signed 都按此式；因惰性，符号差异不影响 target 1 输出。

### 2.4 边界与异常规则

| 情形 | 选择结果 | warning | 报错 |
|---|---|---|---|
| 有 L2 TID1（含 neutral） | TID1 最后一块；L8 不参与 | 重复 TID1 → `L2_DUPLICATE`；可选 `L8_IGNORED_BY_L2` | 否 |
| 无 TID1，有 TID28 | TID28 最后一块 | `L2_TID_FALLBACK`（tid=28）；重复 → `L2_DUPLICATE` | 否 |
| 无 TID1/TID28，有 TID49 | TID49 最后一块 | `L2_TID_FALLBACK`（tid=49） | 否 |
| 有 L2 但 target 均未知 | 中性；L8 仍禁用 | `L2_UNKNOWN_TARGET` | 否 |
| 无 L2，有 L8（单块，TID1/28/49） | 该 L8 的 6 trim | `L8_FALLBACK`；TID28/49 另发 `L8_TID_FALLBACK` | 否 |
| 无 L2，多 L8 | 第一个 L8 TID + 该 TID 最后一块 | `L8_MULTIPLE`；同 TID 重复 → `L8_DUPLICATE`；TID28/49 → `L8_TID_FALLBACK` | 否 |
| 无 L2，多 L8，首个 TID 未知 | 中性 | `L8_MULTIPLE` + `L8_UNKNOWN_TID` | 否 |
| 无 L2，无 L8 | 中性 trim；L1/source/L5 保留 | `NEUTRAL_NO_TRIM` | 否 |
| L2 存在且 L8 也有 | L2 胜出；L8 忽略 | 可选 verbose `L8_IGNORED_BY_L2` | 否 |
| L8 选中且 extras 非中性 | 忽略 extras | 可选 verbose `L8_EXTRAS_IGNORED` | 否 |
| 短 RPU | 尾部重复最后有效帧 | `SHORT_RPU`（一次） | 否 |
| 长 RPU | 尾部忽略 | 无 | 否 |
| 首帧无 DM | — | — | 是 |
| 独立/压缩 DM 缺 L1 | — | — | 是 |
| 压缩 DM 无上一帧 base | — | — | 是 |
| 空 NAL | — | — | 是（带帧号） |
| 解析/CRC 失败 | — | — | 是（带帧号） |
| 独立 DM 无 L2（但 L8 有） | L8 fallback | `L8_FALLBACK` | 否（1.1.0 曾中性，1.2.0 改变） |
| 独立 DM 无 L2 且无 L8 | 中性 | `NEUTRAL_NO_TRIM` | 否（1.1.0 曾因整片无 2081 报错） |
| no-DM 帧 | 继承上一帧完整有效元数据（含 L2/L8 选择、L5） | 可选 verbose `NO_DM_INHERIT` | 首帧无 DM 时报错 |
| compressed DM | base 继承上一帧；L1/L2/L5/L8 本帧本地 | 按本帧选择 | 缺 L1/无上一帧时报错 |

**关于 1.1.0 的 `trim_offset` 无 L5 夹取**：
- 1.1.0 的 `select_trims` 在 `has_l5==false` 时把 `trim_offset>2048` 夹到 2048（DEE 策略）。
- cm_offline 的 L2 直接公式（P0-2）没有这个夹取；P0-2 用例都有 L5。offline 路径应使用原始 `trim_offset`。
- 需要新增用例：RPU L2 `trim_offset>2048`（如 2500）且无 L5，与“参考 XML 无 L5”的 cm_offline 输出对照；确认是否夹取。`[尚未确认]`
- 在确认前，offline 参数 builder **不**复用 `select_trims`。

**关于 `ms_weight`**：L2 13-bit signed 与 L8 12-bit 的差异在 target 1 惰性；但 `OfflineCm29Params.ms_weight` 字段应保留（供调试/未来）。若未来支持其他 target，需要重新审视 L8 ms 的符号/范围。`[尚未确认]`

### 2.5 C++ 数据结构（草案）

> 详细头文件草案见同目录 `interface_draft.hpp`。以下为要点。

```cpp
namespace dvtrim::offline {

struct OfflineL2Block {
    std::uint16_t target_max_pq = 0;
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    std::int32_t ms_weight = 2048;       // 13-bit signed (L2)
};

struct OfflineL8Block {
    std::uint8_t target_display_index = 0; // TID
    std::uint8_t length = 0;               // 10/12/13/19/25
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    std::uint16_t ms_weight = 2048;        // 12-bit unsigned
    std::uint16_t target_mid_contrast = 2048; // neutral; absent when length<=10
    std::uint16_t clip_trim = 2048;           // neutral; absent when length<=12
    std::array<std::uint8_t, 6> saturation_vector_field{128,128,128,128,128,128};
    std::array<std::uint8_t, 6> hue_vector_field{128,128,128,128,128,128};
};

struct OfflineRawFrame {
    std::uint32_t frame_index = 0;
    bool has_dm = false;
    bool dm_compressed = false;
    bool has_v29 = false, has_v40 = false;
    bool has_l1 = false;
    std::uint16_t l1_min_pq = 0, l1_avg_pq = 0, l1_max_pq = 0;
    bool has_l5 = false;
    std::uint16_t l5_top = 0, l5_bottom = 0, l5_left = 0, l5_right = 0; // 或复用 cm29::L5ActiveArea
    std::uint16_t source_min_pq = 7, source_max_pq = 3079, source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{};
    std::array<std::int16_t, 9> rgb_to_lms_coef{}; // DEE 用；offline 不消费
    std::vector<OfflineL2Block> l2;        // RPU order
    std::vector<OfflineL8Block> l8;        // RPU order
    std::uint32_t affected_dm_metadata_id = 0;
    std::uint32_t current_dm_metadata_id = 0;
    std::uint32_t scene_refresh_flag = 0;
};

struct OfflineTrim {                      // effective 12-bit codes
    std::uint16_t slope = 2048;
    std::uint16_t offset = 2048;
    std::uint16_t power = 2048;
    std::uint16_t chroma_weight = 2048;
    std::uint16_t saturation_gain = 2048;
    std::int32_t ms_weight = 2048;
};

enum class OfflineTrimSource : std::uint8_t { Neutral = 0, L2 = 1, L8 = 2 };

struct OfflineFrameMeta {
    std::uint32_t frame_index = 0;
    bool has_l1 = false;
    std::uint16_t l1_min_pq = 0, l1_avg_pq = 0, l1_max_pq = 0;
    bool has_l5 = false;
    std::uint16_t l5_top = 0, l5_bottom = 0, l5_left = 0, l5_right = 0;
    std::uint16_t source_min_pq = 7, source_max_pq = 3079, source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{};
    std::array<std::int16_t, 9> rgb_to_lms_coef{};
    OfflineTrimSource trim_source = OfflineTrimSource::Neutral;
    OfflineTrim trim{};
    std::uint8_t selected_tid = 0;            // 1/28/49 or 0
    std::uint32_t selected_block_index = UINT32_MAX;
    std::uint32_t l2_block_count = 0;
    std::uint32_t l8_block_count = 0;
    std::uint32_t selected_block_count = 0;
    std::uint32_t warning_mask = 0;           // per-frame bits
};

} // namespace dvtrim::offline
```

说明：
- `OfflineRawFrame` 只在解析/选择阶段存在；解析完可逐帧释放，不长期保存。
- `OfflineFrameMeta` 是每帧长期保存的紧凑结构（约 100 字节），不保存 L2/L8 向量。
- L5 字段在接口草案中用 flat fields（`l5_top/bottom/left/right`），避免 offline 头依赖 DEE 的 `cm29_types.hpp`；若希望复用 `dvtrim::cm29::L5ActiveArea`（POD，不改）也可以，二者布局等价。offline 类型对 DEE 类型只做只读依赖，不复制 DEE 逻辑。
- `warning_mask` 与 `selected_*` 供 per-frame 查询/测试；渲染只读 `trim`/L1/source/matrices/L5。

### 2.6 缓存 / 预计算 / 线程安全

- **RPU 解析一次**：`dvt_create_ex` 在 create 时解析全部 active NAL，完成继承、选择、warning 聚合；`OfflineTimeline` 不可变。
- **每帧有效元数据**：`std::vector<OfflineFrameMeta>`，长度 = `video_frames`；短 RPU 尾部复制最后一帧；帧号零基。
- **CM29Params**：per-clip `OfflineParamsCache`（LRU，线程安全），key = `{l1_min,l1_avg,l1_max,source_min,source_max,trim_slope,trim_offset,trim_power,trim_chroma_weight,trim_saturation_gain,ms_weight}`；不包含 L5（offline 参数与 L5 无关，除非后续确认 L5 夹取）；不包含 target（固定 target 1）；不包含 selected TID（trim 相同即参数相同）。返回 `shared_ptr<const OfflineCm29Params>`；同 key 并发共享一次构建；构建失败不留条目。默认预算可沿用 32 MiB，但条目只有 ~128 B，建议同时限制最大条目数（例如 65536）以免 key/节点开销。`[设计选择]`
- **LUT**：`OfflineLut::instance()` 全局常量，首次调用加载（或静态初始化），线程安全；不逐帧重建。
- **帧渲染**：`dvt_render` 只读 `timeline.frames[frame_index]`，从 cache 取 params，调用 `offline_render_frame_12to16`；不修改 timeline/params。多个 VapourSynth 线程可并发渲染同一 clip（与 1.1.0 相同）。
- **warning**：create 时计算并回调；render 不产生 warning，不读 warning 状态；因此 warning 不影响渲染、不会因并发 render 重复触发。
- **预计算 vs 懒构建**：推荐懒构建 + LRU（与 1.1.0 一致，内存有界）。若 lead 希望 create 时暴露参数错误，可在 create 时预构建唯一 key；但这会把参数错误从 render 提前到 create，改变 1.1.0 错误时序。本设计默认懒构建。
- **帧对齐**：与 1.1.0 相同：`rpu_frames=min(nals,video_frames)`；短 RPU 补尾；长 RPU 忽略尾；空 NAL 报错。短 RPU 补出的帧继承最后一帧的有效元数据，不重新选择、不新增元数据 warning（只发 `SHORT_RPU`）。`[设计选择]`

### 2.7 Warning 机制设计

#### 2.7.1 设计选择

- **create 时事件回调**，而不是 render 时每帧回调：
  - RPU 只解析一次，选择是确定性的，warning 与渲染无关；
  - render 可能被多个线程并发调用；在 render 里回调会引入线程安全/重复触发/回调异常影响渲染的问题；
  - “每帧 warning”通过事件的 `frame_index/frame_end` 字段表达；如需逐帧事件，`DVT_WARN_PER_FRAME` 模式在 create 内按帧回调。
- **不修改旧 `dvt_warning`/`dvt_warning_fn`**：旧结构是短 RPU 专用（video/rpu/padded + message），扩展会破坏 1.1.0 C ABI；新增 `dvt_warning_event` + `dvt_warning_fn2` + `dvt_create_ex`。
- **旧 `dvt_create`**：继续只发短 RPU warning（旧回调一次）；元数据 warning 只在 `dvt_create_ex` 提供。这样 1.1.0 C 调用方行为可预测。
- **Python**：`dvt_create_ex` 回调只收集事件；create 返回后逐条 `warnings.warn`（避免 warning filter 抛异常穿过 C ABI）。短 RPU 消息保持 1.1.0 文案；元数据 warning 用清晰中文/英文消息（建议英文，与现有库消息一致；Python 可前缀 `DVTrim:`）。
- **VS log/stderr**：不作为主通道；Python 可选择 `warnings.warn`；需要日志的调用方可用 `dvt_create_ex` 回调自己写日志。结构化 code 比字符串可靠。

#### 2.7.2 Warning 代码与触发条件

| code | 名称 | 触发 | 字段 | 默认 |
|---|---|---|---|---|
| 1 | `DVT_WARN_SHORT_RPU` | `video_frames > rpu_frames` | `frame_index=rpu_frames`, `frame_end=video_frames-1`, `count=padded_frames`, `value0=video_frames`, `value1=rpu_frames`, `value2=padded_frames` | 是（旧 `dvt_create` 也发旧结构） |
| 2 | `DVT_WARN_L2_TID_FALLBACK` | target 1 选中的 L2 TID ∈ {28,49} | `tid`, `count`, `block_count` | 是 |
| 3 | `DVT_WARN_L8_TID_FALLBACK` | target 1 选中的 L8 TID ∈ {28,49} | `tid`, `count`, `block_count` | 是 |
| 4 | `DVT_WARN_L2_DUPLICATE` | 选中 TID 的 L2 出现 >1 次，取后者 | `tid`, `block_count`, `count` | 是 |
| 5 | `DVT_WARN_L8_DUPLICATE` | 选中 TID 的 L8 出现 >1 次，取后者 | `tid`, `block_count`, `count` | 是 |
| 6 | `DVT_WARN_L8_FALLBACK` | 该帧无任何 L2 且有 L8，L8 被使用 | `tid`, `count` | 是 |
| 7 | `DVT_WARN_NEUTRAL_NO_TRIM` | 该帧无 L2 且无 L8 | `count` | 是 |
| 8 | `DVT_WARN_L8_MULTIPLE` | 该帧 L8 块数 >1 | `tid`=第一个 L8 TID, `block_count`=L8 总数, `count` | 是 |
| 9 | `DVT_WARN_L8_EXTRAS_IGNORED` | 选中的 L8 的 mid/clip/vectors 非中性且被忽略 | `flags` 位 0=mid,1=clip,2=satvec,3=huevec, `count` | 可选（verbose） |
| 10 | `DVT_WARN_L2_UNKNOWN_TARGET` | 有 L2 但无 TID1/28/49；选中中性 | `value0`=第一个未知 `target_max_pq`, `block_count`, `count` | 是 |
| 11 | `DVT_WARN_L8_UNKNOWN_TID` | 第一个 L8 TID 不在 {1,28,49}；选中中性 | `tid`=第一个 TID, `block_count`, `count` | 是 |
| 12 | `DVT_WARN_L8_IGNORED_BY_L2` | 该帧有 L8 但 L2 胜出 | `count` | 可选（verbose） |
| 13 | `DVT_WARN_NO_DM_INHERIT` | `has_dm==0`，继承上一帧 | `count` | 可选（verbose） |
| 14 | `DVT_WARN_L2_NONSELECTED_DUPLICATE` | 非选中 TID 的 L2 重复 | `tid`, `block_count` | 可选（verbose） |
| 15 | `DVT_WARN_L8_NONSELECTED_DUPLICATE` | 非选中 TID 的 L8 重复 | `tid`, `block_count` | 可选（verbose） |
| 16 | `DVT_WARN_TRUNCATED` | per-frame 模式事件数超过上限 | `value0`=上限 | 是（仅 per-frame 模式） |

说明：
- `count` = 聚合的帧数；`block_count` = 该帧/该 TID 的块数；`frame_index/frame_end` = 首/末受影响帧。
- 同一帧可能同时触发多个 code（例如无 L2 + L8 T28：`L8_FALLBACK` + `L8_TID_FALLBACK`；多 L8 同 TID：`L8_MULTIPLE` + `L8_DUPLICATE`）。聚合按 `(code, tid, flags, block_count, value0)` 分组。
- 默认模式只发“标准”code（1–8,10–11）；`verbose` 才发 9,12–15；`none` 全不发（包括 1）。`per-frame` 模式仍可叠加 verbose。
- 短 RPU 的 metadata warning 只统计实际 RPU 帧（0..rpu_frames-1），补出的帧不重复计数；`SHORT_RPU` 单独说明。
- `L8_EXTRAS_IGNORED` 的 `flags` 用位掩码，避免为每种 extras 单独开 code。
- `per-frame` 模式下每个事件 `count=1`、`frame_index==frame_end`；`aggregate` 模式下 `count` 为受影响帧数。

**消息模板（建议，英文与现有库消息风格一致；聚合事件用首/末帧，per-frame 事件用单帧）**：

| code | message 模板 |
|---|---|
| 1 | `RPU shorter than video: video frames=%llu, RPU frames=%llu, padded frames=%llu`（保持 1.1.0 原文） |
| 2 | `target 1: no L2 TID1 block; using L2 TID%u trim in %llu frame(s) (frames %llu..%llu)` |
| 3 | `target 1: using L8 TID%u fallback trim in %llu frame(s) (frames %llu..%llu)` |
| 4 | `target 1: duplicate L2 TID%u blocks (%u); last block wins in %llu frame(s) (frames %llu..%llu)` |
| 5 | `target 1: duplicate L8 TID%u blocks (%u); last block wins in %llu frame(s) (frames %llu..%llu)` |
| 6 | `target 1: frame(s) have no L2 block; using L8 TID%u fallback in %llu frame(s) (frames %llu..%llu)` |
| 7 | `target 1: frame(s) have no L2 or L8 block; using neutral trim in %llu frame(s) (frames %llu..%llu)` |
| 8 | `target 1: multiple L8 blocks (%u); first L8 TID%u locks the selection in %llu frame(s) (frames %llu..%llu)` |
| 9 | `target 1: L8 mid/clip/vectors are ignored in CM2.9 fallback (flags=0x%x) in %llu frame(s) (frames %llu..%llu)` |
| 10 | `target 1: L2 block(s) with unknown target_max_pq=%u; no usable L2 TID1/28/49; using neutral trim in %llu frame(s) (frames %llu..%llu)` |
| 11 | `target 1: first L8 block has unknown TID=%u; using neutral trim in %llu frame(s) (frames %llu..%llu)` |
| 12 | `target 1: L8 blocks ignored because L2 is present in %llu frame(s) (frames %llu..%llu)` |
| 13 | `RPU frame(s) without DM metadata inherit the previous frame in %llu frame(s) (frames %llu..%llu)` |
| 14 | `target 1: non-selected L2 TID%u has duplicate blocks (%u) in %llu frame(s) (frames %llu..%llu)` |
| 15 | `target 1: non-selected L8 TID%u has duplicate blocks (%u) in %llu frame(s) (frames %llu..%llu)` |
| 16 | `warning event limit reached (%llu); further per-frame warnings suppressed` |

> 说明：`message` 是辅助信息；调用方应优先按 `code/tid/frame_index/count` 处理。Python 在 `warnings.warn` 前加 `DVTrim: ` 前缀。聚合消息中的 `frame(s)` 用首/末帧 + count；非连续帧也能通过 count 看出规模。`[设计选择]`

#### 2.7.3 C ABI 草案

```c
typedef enum dvt_engine {
  DVT_ENGINE_CM_OFFLINE = 0,  /* default 1.2.0 path */
  DVT_ENGINE_DEE = 1          /* legacy 1.1.0 DEE path */
} dvt_engine;

typedef enum dvt_warning_code { /* values above */ } dvt_warning_code;

typedef struct dvt_warning_event {
  uint32_t code;          /* dvt_warning_code */
  uint32_t flags;         /* code-specific bits (e.g. L8 extras) */
  uint64_t frame_index;   /* first affected frame; UINT64_MAX = clip-wide */
  uint64_t frame_end;     /* last affected frame; == frame_index for single */
  uint32_t tid;           /* 1/28/49 or 0 */
  uint32_t block_count;   /* 0 if not applicable */
  uint64_t count;         /* number of frames/occurrences aggregated */
  uint64_t value0;        /* code-specific (short RPU video_frames; unknown target) */
  uint64_t value1;        /* code-specific (short RPU rpu_frames) */
  uint64_t value2;        /* code-specific (short RPU padded_frames) */
  const char *message;    /* valid only during the callback; NUL-terminated */
} dvt_warning_event;

typedef void (*dvt_warning_fn2)(void *user, const dvt_warning_event *event);

typedef struct dvt_create_opts {
  uint32_t struct_size;   /* sizeof(dvt_create_opts); for forward compatibility */
  uint32_t engine;        /* dvt_engine; 0 = cm_offline */
  uint32_t warning_mode;  /* bitmask: 0 aggregate, 1 per-frame, 2 verbose, 4 none */
  uint32_t reserved[5];   /* must be zero */
} dvt_create_opts;

/* Returns DVT_OK and stores clip, or error status/message. */
DVT_API int dvt_create_ex(const char *rpu_path_utf8, uint64_t video_frames,
                          const dvt_create_opts *opts,
                          dvt_warning_fn2 warn, void *warn_user,
                          dvt_clip **out_clip, char *err_buf, size_t err_cap);
```

- `opts==NULL`：engine=cm_offline，warning_mode=0（aggregate）。
- `struct_size` 必须等于或大于当前已知字段大小；`reserved` 必须为 0；未知 warning_mode 位 → `DVT_E_ARG`。
- `warning_mode`：bit0=per-frame；bit1=verbose；bit2=none；bit0 与 bit2 互斥；其余位 0。
- 回调在 create 内同步调用；`message` 只在回调期间有效；回调抛异常被 `catch(...)` 吞掉；`warn==NULL` 跳过。
- `dvt_create` 旧入口：等价 `engine=cm_offline`、旧 warning 回调（仅 `SHORT_RPU`）；元数据 warning 不通过旧回调发送。
- `dvt_version()` 返回 `"1.2.0"`。
- 导出符号：`dvt_version`, `dvt_create`, `dvt_create_ex`, `dvt_destroy`, `dvt_render`（`cm29_exports.map` 增加 `dvt_create_ex`）。

**为什么不用 `dvt_warning` 扩展**：旧结构没有 code/frame/count 字段，且旧 Python 只解析 4 个字段；扩展会改变 ABI 语义。新结构更清晰，旧符号不动。

**为什么不在 render 时回调**：见 §2.7.1；另外 `dvt_render` 的 `opts` 目前没有 warning 回调字段，增加会改变调用约定；create-time 足够覆盖所有元数据 warning（它们只依赖 RPU）。

#### 2.7.4 与短 RPU warning 的兼容

- 旧 `dvt_create` 的 `dvt_warning` 回调：保持 1.1.0 行为，create 内一次，字段 video/rpu/padded + message。
- 新 `dvt_create_ex`：发 `DVT_WARN_SHORT_RPU` 事件；Python 1.2.0 用事件生成与 1.1.0 相同文案的 `warnings.warn`。
- 若同时使用旧 `dvt_create` 和新事件？不会；一个入口一个回调。
- 短 RPU 的 message 文案保持：`RPU shorter than video: video frames=..., RPU frames=..., padded frames=...`（1.1.0 原文），便于回归。

---

## 3. 模块架构与文件布局

### 3.1 建议新增文件

> 全部新增，不改 1.1.0 的 DEE 文件；`cm29_api.cpp`/`cm29_api.h`/`DVTrim.py`/`CMakeLists.txt` 做最小改动。

| 文件 | 职责 |
|---|---|
| `src/cm_offline_types.hpp` | `OfflineL2Block`/`OfflineL8Block`/`OfflineRawFrame`/`OfflineTrim`/`OfflineFrameMeta`/`OfflineWarningEvent`/`OfflineTimeline`/`OfflineCm29Params` 等纯数据 |
| `src/cm_offline_select.hpp/.cpp` | 纯选择算法（§2.2），输入 `OfflineRawFrame`，输出 `OfflineFrameMeta` + warning；不依赖 bridge/RPU 文件，便于单测 |
| `src/cm_offline_rpu.hpp/.cpp` | Annex B 读取（复用 `split_annexb_nals`）、bridge v2 调用、DM 继承、帧数/短 RPU、调用 select；构建 `OfflineTimeline` |
| `src/cm_offline_params.hpp/.cpp` | `OfflineCm29Params` builder（L1/source/trim；sourceMid clamp；double 求解；float32 输出）；`OfflineParamsCache` |
| `src/cm_offline_fastmath.hpp/.cpp` | kernel A/B 的 fast_ln/fast_exp/fast_pow/fast_cbrt/FMA 辅助；常量 |
| `src/cm_offline_input.hpp/.cpp` | kernel A：RGB16→pre-tone IPT；LUT0/1/2 数据与 `_decode_pq`/nonlinearity；矩阵/顺序 |
| `src/cm_offline_tone.hpp/.cpp` | kernel B：pre-tone IPT→LUT 坐标（I/P/T）；chroma gain/scale/clamp；LUT domain 常量 |
| `src/cm_offline_lut.hpp/.cpp` | 65³ LUT 存储/加载/精确三线性采样/输出量化；全局 `OfflineLut::instance()` |
| `src/cm_offline_color.hpp/.cpp` | scalar row：YUV→RGB16、kernel A、kernel B、LUT→RGB16；full/bypass 入口（bypass 语义由 P0-5 定） |
| `src/cm_offline_frame.hpp/.cpp` | offline 帧循环：整数升采样、L5 分段、RGB16→YUV10（P0-5 接口）、色度降采样、`<<6`；`offline_render_frame_12to16` |
| `src/cm_offline_avx2.hpp/.cpp` | offline AVX2 row（8 像素 + scalar tail）；与 scalar 位一致；CPUID/OS 检测 |
| `src/cm_offline_data.cpp`（生成） | 65³ LUT uint16 + PQ 表 float32 + 输出常量（由脚本生成） |
| `src/cm_offline_data.hpp`（生成或手写） | 数据访问声明/尺寸/SHA |
| `scripts/gen_offline_data.py` | 从 `cm29_data/lut_a.u16`（或 cm_offline 二进制）生成 `cm_offline_data.cpp`，校验长度/SHA |
| `cm29_data/lut_a.u16` | 65³ LUT 原始 uint16（1,647,750 字节）；是否提交由 lead/分发权限决定 |
| `tests/native/test_offline_meta.cpp` | 选择算法单测（合成 `OfflineRawFrame`） |
| `tests/native/test_offline_params.cpp` | CM29Params 单测（对照 Python/GDB） |
| `tests/native/test_offline_kernel.cpp` | kernel A/B/LUT 单测（对照 Python 中间量/0 ULP） |
| `tests/native/test_offline_frame.cpp` | 帧循环/L5/输出阶段/RGB16 端到端 |
| `tests/native/test_offline_api.cpp` | C ABI/engine/warning/线程/错误 |
| `tests/native/test_offline_rpu.cpp` | bridge v2/RPU 解析/继承/短 RPU/CRC |
| `tests/native/test_offline_avx2.cpp` | AVX2 vs scalar 位一致 |
| `tests/test_vs.py`（修改） | Python 1.2.0/engine/warnings/props 回归 |
| `tests/native/test_offline_e2e.cpp`（可选） | 链接内部模块，RGB16→RGB16 与 cm_offline 参考 0 LSB |

**可选拆分**：`cm_offline_input.cpp` + `cm_offline_tone.cpp` 可合并为 `cm_offline_kernel.cpp`；`cm_offline_color.cpp` + `cm_offline_frame.cpp` 可合并。建议先按上表分，便于单测和 AVX2 隔离。

### 3.2 引擎 dispatch

- 编译期：两个引擎都编译；DEE 四表仍生成（`cm29_data/`）；offline 数据生成。
- 运行期：`dvt_create_ex` 的 `engine` 决定 clip 内部路径；`dvt_create` 固定 offline。
- `dvt_clip` 扩展（草案）：
  ```cpp
  struct dvt_clip {
      dvtrim::cm29::RpuTimeline dee_timeline;                 // legacy
      std::unique_ptr<dvtrim::cm29::ToneCache> dee_cache;     // legacy
      dvtrim::offline::OfflineTimeline offline_timeline;      // new
      std::unique_ptr<dvtrim::offline::OfflineParamsCache> offline_cache; // new
      dvt_engine engine = DVT_ENGINE_CM_OFFLINE;
  };
  ```
  只构建所选引擎的 timeline/cache；另一个为空。`dvt_destroy` 正常析构。
- `dvt_render`：
  - `engine==DEE`：完全走 1.1.0 分支（`cm29::ToneCache::get` + `render_frame_12to16`）。
  - `engine==CM_OFFLINE`：取 `offline_timeline.frames[frame_index]`；`offline_cache->get(frame)`；`offline::render_frame_12to16`；row 函数选择规则与 1.1.0 相同（`opts==NULL` → AVX2；`kernel==0` → scalar）。
  - 帧号越界/参数错误/异常映射保持 1.1.0 的 status 和帧号前缀。
- `dvt_create`/`dvt_create_ex` 共享内部 `create_impl`；错误处理（`bad_alloc`/`runtime_error`/`exception`）保持 1.1.0 的 status 映射。offline parse 错误 → `DVT_E_RPU`；参数错误 → `DVT_E_ARG`。

### 3.3 最小改动点

1. `src/cm29_api.h`：
   - 保留现有类型/函数/注释（更新版本说明）；
   - 新增 `dvt_engine`、`dvt_warning_code`、`dvt_warning_event`、`dvt_warning_fn2`、`dvt_create_opts`、`dvt_create_ex`；
   - `dvt_version` 注释改为 `"1.2.0"`。
2. `src/cm29_api.cpp`：
   - include 新头；
   - `dvt_clip` 扩展；
   - `dvt_create` 改为 offline 默认（内部 `create_impl`），旧 warning 只发短 RPU；
   - 新增 `dvt_create_ex`；
   - `dvt_render` 加 engine 分支；
   - 其余错误/参数校验复用。
3. `src/cm29_exports.map`：加 `dvt_create_ex`。
4. `DVTrim.py`：
   - `__version__`/`EXPECTED_VERSION` → `"1.2.0"`；
   - 新 `_DvtWarningEvent`、`_WARN2_FN`；`_NativeClip` 用 `dvt_create_ex`；
   - `DVTrim(clip, rpu="RPU.bin", engine="cm_offline")`（可选 keyword；旧调用兼容）；`engine="dee"` 走 legacy；
   - 回调只收集事件；create 后 `warnings.warn`；短 RPU 文案保持；错误映射保持；
   - `dvt_render` 调用不变；props 不变；
   - 版本检查：`dvt_version()=="1.2.0"`；缺 `dvt_create_ex` 报错（提示库版本不匹配）。
5. `CMakeLists.txt`：
   - `DVTRIM_CM29_SOURCES` 加 `cm_offline_*.cpp`（或新 `DVTRIM_OFFLINE_SOURCES` 对象库）；
   - 新数据生成 custom command（`scripts/gen_offline_data.py`），输出 `cm_offline_data.cpp`；
   - 新测试目标（`test_offline_*`）与 CTest；
   - `DVTRIM_CORE_TESTS_ONLY`：offline 数据/测试需要真实数据；建议新增 `DVTRIM_OFFLINE_CORE_TESTS_ONLY` 或让 core 模式包含 offline 数据（改变“data-free”语义需 lead 确认）；
   - 保持 DEE 四表生成/`dvtrim_fixed` 不变。
6. `rpu_bridge/src/lib.rs`：
   - 保留 `DvtRpuInfo`/`dvt_rpu_parse_nal`；
   - 新增 `DvtL2BlockV2`/`DvtL8BlockV2`/`DvtRpuInfoV2`/`dvt_rpu_parse_nal_v2`（见 §3.4）；
   - `Cargo.toml` 版本不变（libdovi 仍 =3.3.2）；`Cargo.lock` 不变。
7. `DVTrim/docs/V1_2_PLAN.md`、`CHANGELOG.md`、`README*`：记录 1.2.0 行为、版本、LUT 来源/分发、已知未确认项。
8. 旧测试：`tests/native/test_rpu.cpp` 等保持不变（DEE legacy）；新增 offline 测试。`tests/test_vs.py` 需同时覆盖 1.2.0 默认和 DEE legacy。

### 3.4 Bridge v2 字段（建议）

```rust
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DvtL2BlockV2 {
    pub target_max_pq: u16,
    pub trim_slope: u16,
    pub trim_offset: u16,
    pub trim_power: u16,
    pub trim_chroma_weight: u16,
    pub trim_saturation_gain: u16,
    pub ms_weight: i32,
    pub reserved: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DvtL8BlockV2 {
    pub target_display_index: u8,
    pub length: u8,
    pub reserved0: u16,
    pub trim_slope: u16,
    pub trim_offset: u16,
    pub trim_power: u16,
    pub trim_chroma_weight: u16,
    pub trim_saturation_gain: u16,
    pub ms_weight: u16,
    pub target_mid_contrast: u16,
    pub clip_trim: u16,
    pub saturation_vector_field: [u8; 6],
    pub hue_vector_field: [u8; 6],
    pub reserved1: [u8; 4],
}

pub const DVT_RPU_MAX_L2: usize = 16;
pub const DVT_RPU_MAX_L8: usize = 16;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct DvtRpuInfoV2 {
    pub has_dm: u8,
    pub dm_compressed: u8,
    pub has_v29: u8,
    pub has_v40: u8,
    pub has_l1: u8,
    pub l1_count: u8,
    pub has_l5: u8,
    pub l5_count: u8,
    pub source_min_pq: u16,
    pub source_max_pq: u16,
    pub source_diagonal: u16,
    pub l1_min_pq: u16,
    pub l1_max_pq: u16,
    pub l1_avg_pq: u16,
    pub ycc_to_rgb_coef: [i16; 9],
    pub ycc_to_rgb_offset: [u32; 3],
    pub rgb_to_lms_coef: [i16; 9],
    pub l5_top: u16,
    pub l5_bottom: u16,
    pub l5_left: u16,
    pub l5_right: u16,
    pub l2_count: u32,
    pub l8_count: u32,
    pub l2_overflow: u8,
    pub l8_overflow: u8,
    pub affected_dm_metadata_id: u32,
    pub current_dm_metadata_id: u32,
    pub scene_refresh_flag: u32,
    pub l2: [DvtL2BlockV2; DVT_RPU_MAX_L2],
    pub l8: [DvtL8BlockV2; DVT_RPU_MAX_L8],
}
```

- `DvtRpuInfoV2` 的 C++ 镜像放 `cm_offline_rpu.hpp`，用 `static_assert` 校验大小/偏移。
- `l2` 来自 `cmv29_metadata` 的 `Level2`，保持 `blocks_ref()` 顺序；`l8` 来自 `cmv40_metadata` 的 `Level8`，保持 `blocks_ref()` 顺序。
- `l1_count`/`l5_count`：检测重复；当前选择取第一个（与 1.1.0 一致）；可选 warning。`l1`/`l5` 字段仍取第一个。
- `l2_overflow`/`l8_overflow`：超过 16 个块时置位；C++ 侧抛 `RPU frame k: too many L2/L8 blocks`（或返回 `DVT_E_RPU`）。上限 16 是设计选择；实际 target 数量通常 ≤3。`[尚未确认]` 是否需要更高/动态。
- 保留旧 `dvt_rpu_parse_nal` 不动；新 C++ offline parser 调 `dvt_rpu_parse_nal_v2`。DEE 继续调旧函数。
- 新增 `dvt_rpu_parse_nal_v2` 的 Rust 实现复用 `describe()` 的解析逻辑，或新写 `describe_v2`；注意 `DoviRpu::parse_unspec62_nalu` 已校验 CRC。

### 3.5 版本与兼容性策略

| 场景 | 行为 |
|---|---|
| 1.1.0 C 调用方（旧符号） | `dvt_version()` 返回 `"1.2.0"`；`dvt_create` 默认 cm_offline（行为改变，需看版本）；旧 `dvt_warning` 只发短 RPU；`dvt_render` 兼容 |
| 1.1.0 Python 包装 + 1.2.0 库 | Python 检查 `EXPECTED_VERSION="1.1.0"`，拒绝（明确错误）；避免静默输出变化 |
| 1.2.0 Python + 1.1.0 库 | 缺 `dvt_create_ex`/版本不符，明确报错 |
| 1.2.0 Python + 1.2.0 库 | 默认 cm_offline；`engine="dee"` 可选 legacy |
| DEE legacy | `dvt_create_ex` `engine=1`；旧 `cm29_*` 代码/四表/策略不变；1.1.0 原生测试应全通过 |
| C ABI 兼容 | 旧符号/结构不变；新符号/结构新增；`dvt_render_opts` 不变 |
| 构建 | `cm29_data/` 四表仍需要（DEE）；offline 数据新增；`DVTRIM_CORE_TESTS_ONLY` 需明确是否包含 offline 数据 |

**版本字符串**：`kVersion="1.2.0"`、CMake `project(DVTrim VERSION 1.2.0)`、Python `__version__`/`EXPECTED_VERSION`、`CHANGELOG`。旧 1.1.0 分支保留在 `main`；`v1.2.0` 分支保留 DEE 代码但默认切 offline。

---

## 4. C++/AVX2 数学移植接口（只设计）

### 4.1 CM29Params builder

#### 4.1.1 结构

```cpp
struct OfflineCm29Params {          // 32 float32, cm_offline CM29Params layout
    float target_min, target_mid, target_max;        // idx 0..2
    float target_min_pq, target_max_pq;              // idx 3..4
    float source_min, source_mid, source_max;        // idx 5..7
    float source_min2, source_mid2, source_max2;     // idx 8..10 (raw L1)
    float slope_min, slope_mid, slope_max;           // idx 11..13 (0)
    float sor, c1, c2, c3;                           // idx 14..17
    float slope, offset, power;                      // idx 18..20
    float chroma_weight, edge_weight;                // idx 21..22
    float field_5c;                                  // idx 23 = 4.0
    float ms_weight;                                 // idx 24
    float field_64;                                  // idx 25 = 0.5
    float reserved[6];                               // idx 26..31
};
static_assert(sizeof(OfflineCm29Params) == 128);
```
- 字段顺序/偏移按 P0-2 的 GDB 布局（idx 0–25 已确认；26–31 未用）。
- `build_cm29_params(l1_min_pq, l1_avg_pq, l1_max_pq, source_min_pq, source_max_pq, OfflineTrim)`；另有 `build_cm29_params(const OfflineFrameMeta&)` 便利重载。
- 返回 `OfflineCm29Params`（值类型）；校验失败抛 `std::invalid_argument`，消息带帧号/字段（由调用方加帧前缀）。

#### 4.1.2 精度与顺序（对齐 `cm_offline_reverse/python/cm29_params.py`）

1. **L1**：先做 **double 除法再转 float32**：`float l1f = static_cast<float>(static_cast<double>(code) / 4095.0);`（对齐 Python `np.float32(x / 4095.0)`）；转 double 参与后续。`raw_min/raw_mid/raw_max` 是 double 持有的 float32 值。不要用 `float(code)/4095.0f`（可能差 1 ULP）。
2. **sourceMid**：`rng = raw_max - raw_min`；`smid = min(max(raw_mid, raw_min + 0.25*rng), raw_min + 0.75*rng)`；`smin=raw_min`, `smax=raw_max`；均 double。`[官方实测]`（P0-2 review 闭合）
3. **source PQ**：`spq0 = double(static_cast<float>(double(source_min_pq)/4095.0))`，`spq1` 同理（等价于 inverse-PQ nits）。`target PQ`：`tpq0 = pq_oetf_nits(0.005)`，`tpq1 = pq_oetf_nits(100.0)`，double；最后写 float32。
4. **r/sor/delta/target**：
   ```
   r = sqrt((tpq0 + tpq1) / (spq0 + spq1))
   slope_base = sqrt(1/r) if r < 1 else 1
   sor = slope_base * 3.0
   delta = 2*((smid-spq0)/(spq1-spq0))*(1-r)*smid if r < 1 else 0
   tmin = max(tpq0, smin - delta)
   tmax = max(tpq0, min(tpq1, smax - delta))
   tmid = min(max(smid - delta, tmin), tmax)
   ```
5. **base curve solve**：`S=[smin,smid,smax]`，`T=[tmin,tmid,tmax]`，`X=[S^sor]`，`Y=[T^3]`；解 `(c1+c2X)/(1+c3X)=Y`，即 `c1 + c2*X - c3*X*Y = Y`。Python 用 `np.linalg.solve(A,Y)`（double）。C++ 用 double 3×3 高斯消元/部分主元；**必须与 Python 结果在 float32 舍入后一致**。建议实现后做 L1/source 网格对照，若有 1 ULP 差异再调整消元顺序或改用等价算法。`[尚未确认]`（c3 条件数 260–1120；P0-2 review 残差 ≤1.33e-6；Python 参考在已验证域 0 LSB）
6. **L2/L8 trim**：按 §2.3 直接公式（double 计算，float32 写回）。不要用 XML lift/gain 公式重算。
7. **字段**：`slope_min/mid/max=0`；`field_5c=4.0`；`field_64=0.5`；`source_*2` = raw L1；`target_min_pq/max_pq` = tpq0/tpq1；`target_*` = tmin/tmid/tmax。
8. **常量**：`target_min_pq` f32 = `0x3c770300`（0.0150763988），`target_max_pq` f32 = `0x3f02116d`（0.508078396）；可用 `std::pow` 计算后转 float32，并加静态断言/测试固定位模式。
9. **验证**：`0 <= source_min < source_max <= 4095`；L1 三点有限；target nits 固定；所有输出有限。失败抛 `invalid_argument`（不静默中性）。

**重要区分**：CM29Params 的 `target_max`（0.508078396）**不是** tone kernel 的 P/T 缩放阈值；后者用 LUT domain 的 `targetMax = 0.5080721378326416`（`cm_offline_tone_exact.py` 的 `TARGET_MAX_DEFAULT`）。见 §4.3。`[源码推导]`

### 4.2 Kernel A（输入 stage）

接口：
```cpp
struct OfflineIpt { float I, P, T; };
OfflineIpt offline_rgb16_to_ipt(const std::uint16_t rgb[3]);
```
- 输入 RGB16（0..65535）；`r = float(code)/65535.0f`（f32）；LUT0 解码。
- 常量（`cm_offline_input_exact.py`）：`LUT0[932]`, `LUT1[944]`, `LUT2[1025]`, `SCALE930=930.909058`, `FLOOR_V=7.3095589e-07`, `S_IPT=0.00107421877`, `INV65535=1/65535`, 矩阵 `RGB2XYZ/XYZ2LMS/IPT`（float32 位模式来自 `mats_f32.json`）。
- `_decode_pq(v)`：`idx = v*SCALE930`；`if v > 1.1 idx=1024`；`if v <= FLOOR_V idx=0`；`i=trunc(idx)`；`frac=idx-i`；`i=clamp(i,0,1023)`；`fma(LUT0[i+1]-LUT0[i], frac, LUT0[i])`。
- `nonlinearity(c)`：`c=clamp(c,0,10000)`；`x=fma(8,c,1)`；`u=fast_ln(x)*83.4796219`；`j0=trunc(u)`；`frac=u-j0`；`z0=fma(LUT1[j0+1]-LUT1[j0], frac, LUT1[j0])`；`j=trunc(z0)`；按 `c` 与 `LUT2[j]/LUT2[j+1]` 比较选 `idx=j-1/j/j+1`；**回退 `frac(u) <= f32(1e-4) OR frac(u) >= f32(0.9999)` → z0**；否则 `z=idx+(c-lo)/(hi-lo)`（`den==0`/`idx==1024` 的 frac=0）；clamp z 0..1024。
- `fast_ln`：kernel-A 专用求值顺序（even/odd 多项式，`t^8` 系数 **-0.117939234**；常量与 FMA 顺序见 `cm_offline_input_exact.py`）；不要用 kernel-B 的 `fast_ln` 替代。`[源码推导]`
- 矩阵：RGB→XYZ（BT.2020）→Dolby LMS；**M 通道不融合**：`M = fma(M_Y, Y, (X*M_X)+(Z*M_Z))`；S/L 按 JIT 顺序；IPT 矩阵预乘 `S_IPT`；累加顺序 **S→L→M**；`P/T/I` 的 FMA 顺序按参考。`[源码推导]`（P0-3b 已闭合）
- 输出 pre-tone IPT（f32），不做 clamp（clamp 在 tone/LUT 阶段）。
- 标量/AVX2：必须逐位一致；AVX2 用 `_mm256_fmadd_ps`/`_mm256_mul_ps` 复刻 FMA 顺序；`frac(u)` 用比较+blend；LUT1/LUT2 索引用 gather（注意越界 clamp）；`t^8` 符号/常量与 scalar 一致。

### 4.3 Kernel B（tone/chroma）

接口：
```cpp
struct OfflineLutCoord { float I, P, T; }; // I = post-tone If (or LUT-clamped), P/T = scaled
OfflineLutCoord offline_tone(const OfflineIpt& in, const OfflineCm29Params& p,
                             const OfflineLut& lut);
```
- 常量：`LN2`, `LOG2E`, `INV3`, `INV3LN2`, `PT_SCALE=62.983181`, `CHROMA_EPS=0.00024420025874860585`；LUT domain `i_min=0.015076143681142613`, `i_max=0.5080721457564012`, `pt_max=0.5080721378326416`（f32）。`[源码推导]`
- `rad = sqrt(fma(T,T,P*P))`；`I_adj = fma(chromaWeight, rad, I)`。
- **tone base 输入** `tone_in = clamp(I_adj,0,1)`；`x = fast_pow(tone_in, sor)`；`rat = fma(c2,x,c1)/fma(c3,x,1)`；`rat=max(rat,0)`；`z=fast_cbrt(rat)`；`y=fma(z,slope,offset)`；`y=max(y,0)`；**无条件** `If=fast_pow(y,power)`（即使 power==1）。`[官方实测]`
- **chroma gain 用未 clamp 的 `I_adj`**：`num_s=fma(0.5*I_adj, If, If)`；`den_s=fma(0.5*If, I_adj, I_adj)`；`den_s=max(den_s,CHROMA_EPS)`；`s=clamp(num_s/den_s,0.5,2.0)*edgeWeight`；`Pg=s*P`, `Tg=s*T`。
- `m=max(|Pg|,|Tg|)`；`scale = PT_SCALE if m <= pt_max else 32/max(m,CHROMA_EPS)`；`P/T = clamp(Pg*scale, -32, 32)`。
- `Il = clamp(If, i_min, i_max)`（tone 阶段）；LUT 采样器还会再 clamp（见 §4.4）。
- **`targetMax` 用 LUT domain `pt_max`（0.50807214），不是 `params.target_max`（0.508078396）**。`[源码推导]`（`cm_offline_tone_exact.py` 的 `TARGET_MAX_DEFAULT`；`cm_offline_lut_verified.py`）
- fast math：kernel-B `fast_ln`/`fast_exp`/`fast_pow`/`fast_cbrt` 按 `cm_offline_tone_exact.py`；`fast_pow` 为 `exp(p*ln(x))`，`x<=0` 返回 0；`fast_cbrt` 为 `exp(ln(x)/3)`；`n=floor(...)`、`r=fma(...)`、`_two_n(n)` 的位操作要按参考；`fast_pow(y,1)` 仍走 `fast_pow`，不要优化成 `y`。
- 标量/AVX2：同 FMA 顺序；`floor` 用 `_mm256_floor_ps`；`_two_n` 用 int 位操作；`fast_ln` range reduction 用位操作；`x<=0` 的 mask；`power==1` 不能短路；`clamp(I_adj,0,1)` 与未 clamp 的 `I_adj` 分别保留。`[源码推导]`

### 4.4 65³ LUT

#### 4.4.1 数据

- 来源：cm_offline 6.0.0-alpha1 内置 target 1 block 4，文件偏移 `0x11c44a0`；31 字节头；`3×65³` uint16；原始 1,647,750 字节；sha256 `c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3`（本报告核对）。
- 布局：`[channel][T][P][I]`，`channel=R,G,B`；axis0=T stride 4225，axis1=P stride 65，axis2=I stride 1。`[源码推导]`
- 运行时 float32：`float32(u16)/65535.0f`（3.29 MiB）。建议 embed uint16（1.57 MiB），首次加载转 float32；`OfflineLut::instance()` 全局只读。
- PQ 表：`LUT0[932]`、`LUT1[944]`、`LUT2[1025]` float32；共 2901 floats ≈ 11.3 KiB；来源 `cm_offline_reverse/assets/*.npy`，sha256 见 §7 证据。计划文档的“932+943 ≈ 7.5 KiB”应更正为 932+944+1025 ≈ 11.3 KiB。
- 分发：与现有四表相同，需项目所有者确认授权；`NOTICE.md` 增加说明；`scripts/gen_offline_data.py` 校验长度/SHA；不要把 cm_offline 二进制本身作为构建依赖分发。

#### 4.4.2 采样接口

```cpp
class OfflineLut {
public:
    static const OfflineLut& instance();
    static constexpr int kSize = 65;
    float i_min, i_max, pt_max, scale, idiff;
    void sample(float I, float P, float T, std::uint16_t rgb16[3]) const;
private:
    std::array<float, 3*65*65*65> data_;
};
```
- 坐标：
  ```
  tc = clamp(T, -32, 32); tidx = int(tc + 32); t_fm32 = tc - tidx;
  pc = clamp(P, -32, 32); pidx = int(pc + 32); p_fm32 = pc - pidx;
  s = clamp(I*scale, i_min, i_max); c = s - i_min; iI = int(c);
  fracI_p = s - iI; wI_lo = idiff - fracI_p; wI_hi = -i_min + fracI_p;
  wP_lo = -31 - p_fm32; wP_hi = 32 + p_fm32;
  wT_lo = -31 - t_fm32; wT_hi = 32 + t_fm32;
  ```
- 三线性顺序：T→P→I；R/G 与 B 的 FMA 操作数顺序不同（见 `cm29_lut.py`）：R/G `fma(lo,1-frac, hi*frac)`，B `fma(hi,frac, lo*(1-frac))`。必须逐通道按参考顺序。
- 输出：`v=max(0,v)`；`q=fma(v,65535,0.5)`；`trunc(q)`；写 uint16。**注意两份 Python 参考在此处不一致**：`cm_offline_lut_verified.py` 的 `quantize_rgb_u16` 明确按 JIT 的 `vfmadd213ps` 用单次 FMA（`trunc(fma(x,65535,0.5))`），而 `cm29_lut.py` 用 `F32(F32(v*65535)+0.5)` 两次舍入；P0-3c 的端到端 0 LSB 用的是后者，但两者在 823,875 个 LUT 值、2,000,000 个随机 f32 值上未发现差异（本报告快速扫描），仍应以 JIT 证据为准采用 **FMA**，并加针对性测试。`[源码推导]`/`[尚未确认]`（最终以哪个参考为准需 lead 确认）
  - LUT 值 ≤1、权重和为 1，正常不会 >65535；参考未做上 clamp，C++ 建议加安全饱和（若参考边界出现 >65535 需再确认）。`[尚未确认]`
- 采样器输入 `I` 是 tone 阶段的 `If`（已 clamp 到 LUT domain），`P/T` 是 scaled 后的 [-32,32]；LUT 采样器会再 clamp。
- AVX2：gather 8 个角；按 R/G/B 顺序；输出量化 `trunc(fma(v,65535,0.5))`；`_mm256_cvttps_epi32` 截断；注意 NaN/负值。

### 4.5 Row/Frame 管线与边界

#### 4.5.1 建议的接口分层

```cpp
// 1) 颜色 row：输入 16-bit 左对齐 4:4:4 YUV；输出 RGB16 row（每像素 3×uint16）
using OfflineColorRowFn = void (*)(const OfflineRowContext& ctx,
                                   const std::uint16_t* y, const std::uint16_t* u,
                                   const std::uint16_t* v, std::uint16_t* rgb16,
                                   std::size_t width, OfflineRowMode mode);

// 2) 输出阶段 row：RGB16 -> 10-bit YUV 4:4:4（P0-5 规范）
using OfflineRgbToYuvRowFn = void (*)(const OfflineOutputContext& ctx,
                                      const std::uint16_t* rgb16,
                                      std::uint16_t* yo, std::uint16_t* uo,
                                      std::uint16_t* vo, std::size_t width);

// 3) 帧循环：整数升采样/L5 分段/RGB16->YUV10/色度降采样/<<6
void offline_render_frame_12to16(std::size_t width, std::size_t height,
                                 const FrameInput& in, const FrameOutput& out,
                                 const OfflineFrameMeta& frame,
                                 const OfflineCm29Params& params,
                                 const OfflineLut& lut,
                                 OfflineColorRowFn row_full,
                                 OfflineColorRowFn row_bypass,
                                 OfflineRgbToYuvRowFn rgb_to_yuv);
```
- `OfflineRowContext`：`params`、`lut`、`ycc_to_rgb` 矩阵、`y_off/u_off/v_off`；`OfflineOutputContext`：BT.709 limited RGB→YUV 常量（来自 P0-5/1.1.0 输出阶段）。
- `OfflineRowMode::Full` / `Bypass`：Full 走完整 CM；Bypass 的数学由 P0-5 定义（当前不实现）。帧循环只负责按 L5 矩形切段；margin 用 bypass，interior 用 full。
- 颜色 row 内部：YUV→RGB（1.1.0 的 RPU `ycc_to_rgb` + `norm_scale/off`，复用/复制）→ RGB16（量化规则见 §4.5.3）→ kernel A → kernel B → LUT → RGB16。
- 输出阶段：`RGB16 → BT.709 limited YUV420P10`（10-bit 量化）→ 4:2:0 下采样 → `<<6`；复用 1.1.0 的整数升/降采样与 L5 边缘规则，但由 P0-5 审计确认。**注意**：1.1.0 的 `ColorTransform`/`color_row` 输出 10-bit YUV 4:4:4；offline 的 row 输出 RGB16，输出转换单独一层，便于 RGB 0 LSB 验收与 YUV 允许偏差分离。
- 内存：RGB16 row buffer `width*3*2` 字节（1920 → 11.5 KiB）；其余行缓冲与 1.1.0 相同；无全帧中间量。
- `offline_render_frame_12to16` 的输入/输出指针/步长/尺寸校验可复制 1.1.0 的 `check_plane`/`validate_plane_values` 逻辑；错误消息前缀改为 `offline_render_frame_12to16:`，`dvt_render` 再统一加 `frame N:`。

#### 4.5.2 L5 边界

- 本设计只提供 `Full`/`Bypass` 两个 row 函数入口与帧循环切段；**Bypass 的数学不在这里定义**。P0-5 报告后：
  - 若 P0-5 结论是“旁路 L2 trim、保留 base/LUT”，则 `Bypass` 用 neutral trim + 相同 base/LUT；
  - 若结论是“旁路整个 CM、只做颜色转换”，则 `Bypass` 用另一套 row；
  - 无论哪种，帧循环/色度下采样/L5 几何不变。
- L5 几何（top/bottom/left/right、右边缘 R07、空有效区报错）沿用 1.1.0；offline 路径不得自动裁剪或取偶。`[源码推导]`/待 P0-5 确认。

#### 4.5.3 输入 `YUV420P12 → RGB16`（未决）

- 1.1.0 的 YUV→RGB 路径：`ycc_to_rgb` 系数 /8192、offset /4096；`norm_scale=0x37800080` = **1/65535**（不是 1/65536），`norm_off=0`；`rgb_min=0`, `rgb_max=1.5`。`[源码推导]`
- cm_offline kernel A 的输入是 RGB16，`r = code/65535`。`[源码推导]`
- 刻度已对齐：`norm_scale=1/65535` 意味着 1.1.0 的 R 是 `raw/65535`，与 cm_offline 的 `code/65535` 一致。剩余问题是：YUV→RGB 的矩阵/offset/整数升采样是否能让 R 精确落在 `code/65535`；以及是直接用 float R（等价于非整数 code）还是先 `round(R*65535)` 量化成 RGB16 再进 kernel A。若测试 YUV 由 RGB16 的精确逆变换生成，两种做法应一致；否则 0 LSB 不可保证。
- 建议：在颜色 row 中先把 R/G/B clamp 到 [0,1]（cm_offline 的 RGB16 输入范围；1.1.0 的 `rgb_max=1.5` 是 DEE 用），再显式量化 `R,G,B → RGB16`，并让 lead 指定测试夹具（YUV 如何从 RGB16 生成）。候选：
  1. `code = clamp(trunc(clamp(R,0,1)*65535 + 0.5), 0, 65535)`（推荐；与 cm_offline 的 RGB16 输入对齐）；
  2. 直接把 float R 传给 kernel A（`r = R`；需确认参考是否允许非整数 code）；
  3. 若发现 YUV 夹具用了别的满量程，再调整；不要假设 65536。
- 本设计不擅自选定；接口上把 `OfflineYuvToRgb16` 做成独立适配器，便于切换。**在确认前，RGB 0 LSB 验收应使用 test-only RGB16→RGB16 路径**（绕过 YUV 输入），把输入路径作为单独验收项。`[尚未确认]`

#### 4.5.4 输出 `RGB16 → YUV420P16`（P0-5）

- 1.1.0 输出阶段（`cm29_color.cpp:300-340`）：BT.1886 编码后 `*1023`，RGB→YUV BT.709 narrow，加 offsets，clamp，`+0.5` 截断，量化到 10-bit；然后 4:2:0 降采样，`<<6`。
- cm_offline LUT 输出已是 gamma-encoded target RGB（BT.709 BT.1886），1.2.0 不再做 BT.1886 编码；RGB→YUV 的矩阵/offset/scale 沿用 1.1.0 输出约定（P0-5 确认）。
- 本设计把 `OfflineRgbToYuvRowFn` 作为接口；P0-5 报告后实现。RGB16→YUV 允许与 cm_offline YUV 输出有偏差；验收以内部 RGB16 为准。`[官方实测]`/计划 §5。

### 4.6 标量/AVX2 一致性

- 先实现 scalar；用 Python 参考逐中间量 0 ULP / RGB16 0 LSB 验证；再写 AVX2。
- AVX2 要求：
  - 8 像素/迭代 + scalar tail（宽度 % 8）；非 8 倍数宽度不越界；
  - 每个 lane 的操作顺序与 scalar 完全一致；只用显式 FMA（`_mm256_fmadd_ps`）复刻 `std::fma`；禁止编译器重排/融合（`-ffp-contract=off -fno-fast-math`；MSVC `/fp:precise`）；
  - `fast_ln`/`fast_exp`/`fast_pow`/`fast_cbrt` 的 `floor`、位操作、`x<=0` mask、`frac(u)` 回退、`clamp(I_adj,0,1)`、未 clamp 的 `I_adj`、`power==1` 无条件 `fast_pow` 都要保留；
  - LUT gather 的索引 clamp（0..64）；LUT0/1/2 索引 clamp；
  - M 非融合：`M = fma(M_Y,Y, (X*M_X)+(Z*M_Z))`，AVX2 不能把 `(X*M_X)+(Z*M_Z)` 融成 FMA；
  - 输出量化 `trunc(fma(v,65535,0.5))`；10-bit YUV 量化按 P0-5。
- 测试：随机 RGB16 图、边界码值（0/1/65535/65534/4095/4096/…）、1080 ramp、高饱和 field_6、L5 边缘/非 8 宽度；AVX2 与 scalar 的 RGB16/YUV 逐样本 0 差。
- 运行时 dispatch：与 1.1.0 相同，`opts==NULL` → AVX2（CPU/OS 支持时），否则 scalar；`opts->kernel==0` → scalar。CPUID/XGETBV 检测缓存。
- 编译：offline AVX2 独立 TU，`-mavx2 -mfma -mno-avx512f -fno-fast-math -ffp-contract=off`；MSVC `/arch:AVX2 /fp:precise`。不引入 AVX-512。

### 4.7 内存预算

| 项 | 大小 | 说明 |
|---|---:|---|
| 65³ LUT 文件（uint16） | 1,647,750 B ≈ 1.57 MiB | embed/分发 |
| 65³ LUT 运行时 float32 | 3,295,500 B ≈ 3.14 MiB（3×65³×4） | 全局只读 |
| PQ 表 LUT0/1/2 | 2901×4 = 11,604 B ≈ 11.3 KiB | 全局只读 |
| 输出常量 | <1 KiB | P0-5 |
| OfflineParamsCache | 每条约 128 B + key/节点；32 MiB 预算可容纳 >10 万条 | 可按需缩小 |
| 每帧 OfflineFrameMeta | ~100 B × video_frames | 100k 帧 ~10 MB |
| 行缓冲 | RGB16 row ~11.5 KiB（1920）；YUV 行缓冲同 1.1.0 | 无全帧中间量 |
| 1.1.0 DEE 四表 | 仍保留（约 320 KiB + 代码） | legacy |

- 1.2.0 总增量：~1.57 MiB 文件/镜像 + ~3.15 MiB 运行时 + 每帧元数据。需在 P2 实测。
- 可选优化：若内存紧张，保留 uint16 LUT（1.57 MiB）并在采样时转换 8 个角；但每像素 24 次转换，性能代价高。建议 float32 运行时。

---

## 5. 测试矩阵

### 5.1 元数据选择单测（纯 `OfflineRawFrame`，不依赖 bridge）

| # | 用例 | 期望 |
|---|---|---|
| M1 | L2 T1/T28/T49 各种顺序组合 | TID1>TID28>TID49；与顺序无关 |
| M2 | L2 T1 neutral + T28 lift | 选 T1 neutral；L8 不参与 |
| M3 | L2 T28 neutral + L8 T1 lift | 选 L2 T28 neutral；`L2_TID_FALLBACK`；L8 不参与 |
| M4 | L2 T49 lift + L8 T1 lift | 选 L2 T49；`L2_TID_FALLBACK` |
| M5 | 仅 L2 T28 / 仅 L2 T49 | 选中；`L2_TID_FALLBACK` |
| M6 | 无 L2，仅 L8 T1/T28/T49（单块） | 选中；`L8_FALLBACK`；T28/49 加 `L8_TID_FALLBACK` |
| M7 | 无 L2，多 L8：T1=0.2,T28=0.4（两种顺序） | 第一个 TID 锁定；同 TID 后者；`L8_MULTIPLE` |
| M8 | 无 L2，多 L8：T28=0.4,T1=0.2 | 第一个 TID=28 → 0.4（按 RPU 顺序） |
| M9 | 无 L2，多 L8 同 TID 重复 | 最后一个；`L8_DUPLICATE` + `L8_MULTIPLE` |
| M10 | 无 L2，L8 T1=0.4 + extras 非中性 | trim 仍 0.4；extras 忽略；verbose `L8_EXTRAS_IGNORED` |
| M11 | 无 L2，无 L8 | neutral；`NEUTRAL_NO_TRIM` |
| M12 | 仅 L2 未知 target（如 2672） | neutral；`L2_UNKNOWN_TARGET`；L8 仍禁用 |
| M13 | 仅 L8 未知 TID（如 20） | neutral；`L8_UNKNOWN_TID` |
| M14 | L2 T1 重复（0.4,0） | 后者 neutral；`L2_DUPLICATE` |
| M15 | L2 T28 重复 + 无 T1 | 后者；`L2_DUPLICATE` + `L2_TID_FALLBACK` |
| M16 | 多帧：f0 L2、f1 L8、f2 无 | 逐帧独立；f1 L8 仍生效 |
| M17 | 短 RPU：2 帧 RPU、4 帧视频 | 尾部复制最后有效帧；`SHORT_RPU` |
| M18 | 长 RPU：4 帧 RPU、2 帧视频 | 尾部忽略；无 warning |
| M19 | no-DM 帧（中间/末尾） | 继承上一帧有效元数据；verbose `NO_DM_INHERIT` |
| M20 | compressed DM | base 继承；L1/L2/L5/L8 本地；缺 L1 报错 |
| M21 | 独立 DM 无 L2 + L8 | L8 fallback（1.1.0 会中性；1.2.0 改变） |
| M22 | L2 T1 neutral + L8 | L2 胜出；L8 忽略；verbose `L8_IGNORED_BY_L2` |
| M23 | L2 offset>2048 + 无 L5 | 不夹取（offline）；与 cm_offline 对照确认 |
| M24 | 未知 target 与已知 target 并存 | 已知 target 胜出；未知不影响；verbose 可警告 |

### 5.2 CM29Params 单测

| # | 用例 | 期望 |
|---|---|---|
| P1 | 中性 L1（0,1229,3079）+ source 7/3079 + neutral trim | 与 P0-2 GDB/`cm29_params.py` 一致；sourceMid=raw avg |
| P2 | 非中性 L1：sourceMid 在 25–75% 带内 | sourceMid=raw avg；raw L1 字段保留 |
| P3 | 非中性 L1：avg 低于 25% / 高于 75% | sourceMid 夹到 min+0.25·range / min+0.75·range；`[官方实测]` |
| P4 | 非中性 L1 的 target/c1/c2/c3 | 与 Python double 求解在 f32 舍入后一致；c3 残差记录（不设 2e-7 硬阈值） |
| P5 | L2 直接公式：slope/offset/power/chroma/edge/ms 各单独非中性 | 逐字段 0 差（P0-2） |
| P6 | L8 trim 直接映射：L8Trim lift/gain/gamma/chroma/sat/ms | 与 L2 同公式；mid/clip/vectors 不影响 |
| P7 | L1 全精度 vs 6 位小数 | 全精度；6 位仅用于说明差异，不作为实现 |
| P8 | source_min/source_max 边界（0/4095、min>=max、非有限） | 合法边界通过；非法抛 `invalid_argument` |
| P9 | target_min_pq/max_pq 位模式 | 0x3c770300 / 0x3f02116d |
| P10 | field_5c/field_64/slope_min/mid/max | 4.0 / 0.5 / 0 |
| P11 | ms_weight L2 负值（13-bit signed） | 公式；target 1 惰性；不崩溃 |
| P12 | 参数缓存 key 等价/不同 | 同 key 共享；L5 变化不重建；trim 变化重建 |
| P13 | C++ 求解 vs Python 网格 | 大网格（L1/source）f32 结果一致；记录差异 |

### 5.3 Kernel A/B/LUT 单测

| # | 用例 | 期望 |
|---|---|---|
| K1 | P0-3b 64 case + review 3×64 | kernel A pre-tone IPT 0.0（逐位/0 ULP） |
| K2 | P0-3b cross-review 65536 中性码×3 + 64×64 混色 | 0 反例 |
| K3 | `frac(u)` 边界：f32(1e-4)、f32(0.9999)、两端闭区间、近整数 | 与 Python 一致；回退 z0 |
| K4 | LUT2 反演 `idx=j-1/j/j+1`、`den==0`、`idx==1024` | 与 Python 一致 |
| K5 | M 非融合、IPT 预乘、累加 S→L→M | 0 ULP（P0-3b） |
| K6 | kernel B：P0-3c 12 case × 28 中间量 | 0 ULP |
| K7 | 1080 行 ramp `If`（含奇数行） | 0 ULP（P0-3c review） |
| K8 | `clamp(I_adj,0,1)` + `I_adj>1`（field_6） | 加 clamp 后 0 ULP / 0 LSB |
| K9 | `power==1` 仍走 `fast_pow` | 与 Python 一致；不能短路 |
| K10 | fast_ln/exp/pow/cbrt 边界（0、负数、大值、近 1） | 与 Python 一致；`x<=0` 返回 0 |
| K11 | LUT 坐标：I min/max、P/T ±32、0；三线性顺序；R/G vs B | 与 `cm29_lut.py` 0 差 |
| K12 | 输出量化：FMA `trunc(fma(max(0,v),65535,0.5))` vs `cm29_lut.py` 的两步舍入 | 以 JIT/FMA 为准；扫描差异；边界 v≈1；若 lead 确认以 `cm29_lut.py` 为准则改回两步 |
| K13 | 中性线采样 | 与参考一致 |
| K14 | LUT 数据 SHA/长度 | 与 §7 一致；加载失败报错 |

### 5.4 端到端 RGB16（test-only RGB16→RGB16 或内部 RGB 捕获）

| # | 用例 | 期望 |
|---|---|---|
| E1 | neutral 1080 ramp | 0 LSB vs cm_offline RGB16 |
| E2 | 16 色 patch ×4 XML（neutral/field_6/7/3） | 0 LSB |
| E3 | 16 高饱和 patch / satcolors | 0 LSB |
| E4 | L2 lift=0.4 / gain=0.4 / gamma=0.4 / lift+gamma=0.4 / lift+gamma=0.25 / gain=0.25 / gamma=0.25 | 0 LSB（已验证域） |
| E5 | P0-3b 4096 像素 neutral/L2 | 0 LSB |
| E6 | 高饱和 field_6 `(65535,65535,0)`/`(0,65535,65535)` | 0 LSB（I_adj>1 clamp） |
| E7 | 非中性 L1（revL1A–F） | 与 cm_offline(RPU 重建 XML) 对照；记录最大 LSB；已知量化/条件数影响 |
| E8 | L8 fallback：单 TID1/28/49、多 L8、L8Trim 非零、extras 非零 | 与参考 XML 对照；mid/clip/vectors 忽略 |
| E9 | 重复 L2（RPU 合成/参考 XML 取后者） | 后者生效 |
| E10 | 无 L2/L8 | 中性 |
| E11 | 短 RPU 尾部 | 重复最后有效帧 |
| E12 | 非 8 倍数宽度（1918/640×362 等） | 与参考/1.1.0 输出阶段规则一致；边缘像素 |
| E13 | 1080 ramp 全行 | 0 LSB（若输入路径已闭合） |

### 5.5 输出阶段 / L5 / API / 线程 / 回归

| # | 用例 | 期望 |
|---|---|---|
| O1 | RGB→YUV420P16 输出（P0-5 规范） | 与 1.1.0 输出约定一致；记录与 cm_offline YUV 的最大/平均差 |
| O2 | L5 动态/无 L5/全零/奇数边距/右边缘 | 几何与 1.1.0 一致；空有效区报错；旁路语义按 P0-5 |
| O3 | 非 8 倍数宽度 + L5 组合 | 不越界；输出约定 |
| O4 | 2×2 最小尺寸 | 可用；无越界 |
| A1 | `dvt_create_ex` 默认/engine=dee/engine=offline | 默认 offline；DEE legacy 输出与 1.1.0 一致 |
| A2 | 旧 `dvt_create` 短 RPU warning | 旧回调一次、字段正确；元数据 warning 不发 |
| A3 | 新 warning：每个 code 的触发/字段/聚合/去重 | 与 §2.7 表一致；不改变输出（hash 前后相同） |
| A4 | warning callback NULL / 抛异常 / 每帧模式上限 | 不崩溃；不改变渲染 |
| A5 | 多线程并发 render 同一 clip | 结果确定；cache 线程安全；无 warning 回调 |
| A6 | 帧号越界/错误消息 | `DVT_E_FRAME_INDEX`；消息带 `video_frames` |
| A7 | CRC/空 NAL/缺 L1/首帧无 DM/压缩无 base | 正确 status/帧号 |
| A8 | Python 1.2.0：默认 offline、engine=dee、warnings、props、版本检查 | 与 1.1.0 props 约定一致；旧库明确报错 |
| A9 | 1.1.0 DEE 原生测试 + `tests/test_vs.py` | 全部通过；输出不变 |
| A10 | 长 RPU 尾部损坏/重复 | 忽略；不报错 |
| A11 | 元数据 warning 不影响渲染 | 同帧有/无 warning 的 RGB16/YUV hash 相同 |

### 5.6 AVX2 vs 标量

| # | 用例 | 期望 |
|---|---|---|
| V1 | 随机 RGB16 图 | RGB16 逐样本 0 差 |
| V2 | 边界码值（0,1,2,4095,4096,65534,65535 等） | 0 差 |
| V3 | 1080 ramp / field_6 / 高饱和 | 0 差 |
| V4 | 非 8 倍数宽度、2×2、L5 边缘 | 0 差；无越界 |
| V5 | `frac(u)` 回退、`I_adj>1`、`power==1` | 0 差 |
| V6 | 无 AVX2 CPU / 禁用路径 | 自动回退 scalar；结果一致 |

### 5.7 1.1.0 legacy 回归

- `test_tables`、`test_cache`、`test_rpu`、`test_avx2`、`test_frame` 全部保持通过（DEE 代码不改）。
- `tests/test_vs.py` 的 1.1.0 用例在 `engine="dee"` 下保持通过；默认 `engine="cm_offline"` 用新期望。
- 1.1.0 输出与 1.2.0 DEE 输出逐字节一致（固定 RPU/输入）。
- 1.1.0 Python 包装 + 1.2.0 库：明确版本错误；不静默。

---

## 6. 风险与未确认项（实施前必须解决/确认）

### 6.1 高优先级

1. **L8 多块顺序 / 参考 XML 顺序** `[尚未确认]`
   - 事实：dovi_tool 生成 RPU 时按 TID 排序 L8；XML 文档顺序丢失。`[源码推导]`（探针）
   - 影响：P0-1b 的 L8 多块规则（“第一个 L8 块 TID”）在 RPU 上只能按 RPU 顺序；若验收参考 XML 按原始 XML 顺序重建，DVTrim 与 cm_offline 会不一致。
   - 需要：lead 确认 (a) 参考 XML 重建保留 RPU 顺序（推荐），或 (b) 产品规则改为“RPU 中最低 TID 的 L8 优先”（对 dovi_tool RPU 等价，但偏离 XML 文档顺序）。建议 (a)，并在文档中把“文档顺序”改写为“RPU 位流顺序”。
2. **L2/L8 重复、未知 target/TID 的官方语义** `[尚未确认]`
   - dovi_tool 会折叠重复 L2；原始 RPU 重复的 cm_offline 行为未测。未知 target（400 nit 2672）和未知 L8 TID 的官方行为未测。
   - 当前设计：重复后者；未知 target 使 L8 禁用并中性；未知 L8 首 TID 中性。需 lead 确认或补实验。
3. **输入 `YUV420P12 → RGB16` 的量化/缩放** `[尚未确认]`
   - 1.1.0 `norm_scale=1/65535` 与 cm_offline 刻度一致；剩余是 YUV 夹具/量化（float vs RGB16）、无 L5 时 offset 夹取。
   - 影响：RGB 0 LSB 验收可能被输入路径破坏；必须明确。建议先做 test-only RGB16→RGB16 验收，再单独验收 YUV 输入路径。
4. **L5 bypass 语义（cm_offline 路径）** `[尚未确认]`
   - P0-5 尚未交付；本设计只留接口。旁路是“只跳 L2 trim”“跳 base+L2”“跳整个 CM”还是其他，直接影响边缘像素。
   - 需要 P0-5 报告后对接；不要先实现。
5. **`CM29Params` 求解器的位级一致性** `[尚未确认]`
   - Python `np.linalg.solve` vs C++ 高斯消元；c3 条件数 260–1120；P0-2 残差 ≤1.33e-6。若 f32 结果不同，可能 1 LSB。
   - 需要：C++ 实现后对 L1/source 网格与 Python 对照；必要时调整消元顺序/改用 LAPACK 等价算法；记录差异。
6. **L8 多块 + 非 8 倍数宽度 / L5 / 输出阶段** `[尚未确认]`
   - P0-5 未完成；输出阶段/边缘规则需对接。

### 6.2 中优先级

7. **`ms_weight` 语义/符号**：L2 13-bit signed vs L8 12-bit unsigned；target 1 惰性；其他 target 未确认。
8. **`sourceMid` clamp / 非中性 L1 的 c3 精度**：P0-2 review 已确认公式，但 c3 残差/求解器未完全逆向；非中性 L1 的端到端 0 LSB 未验证（P0-3c 只在已验证域）。
9. **L8 extras 的合法范围/极端值**：P0-1b 只测有限值；当前忽略策略在测试值下 confirmed；极端值未测。
10. **多 L1 / 多 L5**：libdovi 允许解析多个；1.1.0 取第一个；官方行为未测。新 bridge 可暴露 count，选择仍取第一个。
11. **CM4.0-only RPU / 无 L1 的 L8**：当前要求 L1；官方 cm_offline 是否可用上一帧 L1 未确认。
11b. **CM4.0 L3（L1 offsets）等非 L8 块**：本设计只读 v29 的 L1/L2/L5 和 v40 的 L8；v40 的 L3/L9/L10/L11/L254 全部忽略。CM2.9 target 1 下 L3 是否会影响 L1（尤其非中性 L3）未测；P0-1b 的 L8-only RPU 中 L3 为中性。需补一个 L3 非中性的用例，或确认 CM2.9 忽略 L3。`[尚未确认]`
12. **compressed DM 的 `affected_dm_metadata_id` 语义**：1.1.0 继承上一帧，未必符合规范/官方；保留 1.1.0 规则，但需确认。
13. **no-DM 继承**：1.1.0 继承上一帧完整元数据；官方 cm_offline 对 RPU 无 DM 的处理未确认。
14. **L2 `target_max_pq` 与 TID 的映射**：TID1=2081、TID28=2851、TID49=3079 来自 XML 定义；若生产 XML 的 TargetDisplay 峰值不同，映射会变。RPU 本身无 TID；需在文档中说明。
15. **L8 `target_display_index` 未知 TID**：当前中性；官方未测。
16. **LUT/PQ 数据来源与分发**：cm_offline 6.0.0-alpha1 内置数据；需所有者确认与现有四表同等的分发权限；未来 cm_offline 版本可能改变 LUT。
17. **65³ LUT 的数值稳定性**：三线性/FMA/输出量化在边界（I=0/1、P/T=±32、v≈1）需测试；输出 >65535 的行为未确认。
18. **AVX2 精度/性能**：gather 性能、3.29 MiB LUT 的 cache 行为、`fast_pow` 向量化；先 scalar 后 AVX2。
19. **`DVTRIM_CORE_TESTS_ONLY` 与 offline 数据**：当前 core 模式“data-free”；offline 测试需要真实 LUT；需新增模式或改变语义。
20. **warning API 兼容/噪声**：聚合 vs 每帧；旧 `dvt_create` 不提供元数据 warning；Python 1.2.0 需处理大量 warning 的噪声；`warnings.warn` 可能被用户 filter 成异常（在 create 后调用，不能影响 native 生命周期）。
21. **版本/ABI**：旧 1.1.0 Python 会拒绝 1.2.0 库；旧 C 调用方 `dvt_create` 默认行为改变；需在 CHANGELOG/README 明确。
22. **构建/打包**：1.57 MiB 数据嵌入；Windows/Linux；Cargo 静态库新增 v2 符号；`cm29_exports.map`。
23. **L5 与输出阶段的 1.1.0 复用**：1.1.0 输出阶段的 BT.1886 编码在 1.2.0 不再需要；RGB→YUV 常量是否完全复用需 P0-5 确认。
24. **1.1.0 `trim_offset` 无 L5 夹取**：offline 不采用；需无 L5 + offset>2048 的官方用例确认。
25. **`scene_refresh_flag`/DM ID**：1.1.0 忽略；官方是否用于继承/选择未确认；新 bridge 可暴露但不消费。
26. **L8 `length` 缺省字段**：libdovi 对 length=10 的 `target_mid_contrast/clip_trim/vectors` 由 `Default` 填为 2048/128（中性）；文件顶部注释“default to zero”与实现不一致，应以 `Default` 实现为准。extras 检测建议按 `length` 判断存在性后再比较 2048/128，避免依赖默认值。
27. **L2/L8 数量上限 16**：畸形 RPU 可能超过；需确认上限/错误策略。
28. **短 RPU 的 warning 聚合**：补出的帧不重复计 metadata warning；是否需要在补出帧上重复发 `L8_FALLBACK` 等，需产品确认。
29. **`dvt_create_ex` warning 回调时机**：create 时一次性回调；若调用方希望 render 时按帧日志，需要自己缓存事件；是否要提供 `dvt_clip_warning_count/get` 查询 API，待定。
30. **性能**：每帧 LUT 采样 8 角×3 通道；1080p 性能未测；P2。

### 6.3 建议的 lead 决策点（按顺序）

1. **L8 多块顺序**：确认“RPU 位流顺序”作为规则，并要求参考 XML 重建保留 RPU 顺序。
2. **输入 RGB16 边界**：指定 YUV→RGB16 的量化规则/测试夹具；确认先做 test-only RGB16 验收。
3. **L5 bypass**：等 P0-5 报告后确认；在此之前不实现 bypass 数学。
4. **未知 target/TID**：确认当前“中性 + warning”策略，或补实验/改为 TID 回退。
5. **warning API**：确认 `dvt_create_ex`/`dvt_warning_event` 方案；是否需要 per-frame 查询 API。
6. **LUT 分发**：确认 65³ LUT + PQ 表的分发权限；确认是否提交 `cm29_data/lut_a.u16`。
7. **DEE legacy 入口**：确认 `engine=1` 的命名/默认；旧 `dvt_create` 默认 offline 是否符合预期。
8. **构建模式**：确认 `DVTRIM_CORE_TESTS_ONLY` 如何处理 offline 数据。

---

## 7. 证据与材料清单

### 7.1 本报告新增（`/mnt/data/DV/work/v1_2/p1_design/`）

- `REPORT_p1_design.md`（本文）
- `results_p1_design.json`（机器可读摘要）
- `interface_draft.hpp`（C ABI/C++ 类型与接口草案，不编译）
- `probe/`：dovi_tool 2.3.4 从 P0-1b XML 生成的 RPU/JSON（说明见 `probe/README.md`）：
  - `l8.rpu`、`json=l8.json`（L8-only：v29 无 L2，v40 L8 T1）
  - `lEightFrameOrderB.rpu`、`json=lEightFrameOrderB.json`（XML T28→T1，RPU T1→T28）
  - `lEightShotTwentyEightFrameOne.rpu`、`json=lEightShotTwentyEightFrameOne.json`
  - `twentyEightLiftLEightOneTwo.rpu`、`json=twentyEightLiftLEightOneTwo.json`
  - `tidOneLiftTwentyEightNeutral.rpu`、`json=tidOneLiftTwentyEightNeutral.json`
  - `dupLiftNeutralShot.rpu`、`json=dupLiftNeutralShot.json`（重复 L2 折叠）
  - `fortyNineLiftLEightOneTwo.rpu`、`json=fortyNineLiftLEightOneTwo.json`（TID49→3079）
- 说明：这些是工具输出，不是源码修改；XML 来自 `DVTrim/experiments/v1_2/p0_1b_review/xml/`。

### 7.2 现有证据（仓库/阶段 0）

- `DVTrim/docs/V1_2_PLAN.md` §3.2、§4、§10（决策 C）。
- `DVTrim/docs/v1_2/experiments/P0_1b_review.md`：TID 优先级、按帧作用域、重复 L2、无 L2/L8、L8 多块、L8 extras。
- `DVTrim/docs/v1_2/experiments/P0_2_review.md`：L1/L2/source 映射、sourceMid clamp、c3 残差。
- `DVTrim/docs/v1_2/experiments/P0_3b_review.md`、`P0_3c_review.md`：kernel A/B 精确模型、0 ULP/0 LSB。
- `DVTrim/docs/V1_1_DECISIONS.md`：R04/R05/R06/R07/R08 等 1.1.0 策略。
- 源码：`DVTrim/src/cm29_api.*`、`cm29_rpu.*`、`cm29_tables.*`、`cm29_frame.*`、`cm29_color.*`、`cm29_cache.*`、`cm29_types.hpp`、`cm29_fixed.hpp`、`DVTrim.py`、`CMakeLists.txt`、`cm29_exports.map`、`rpu_bridge/src/lib.rs`。
- libdovi 3.3.2：`rpu/vdr_dm_data.rs`、`rpu/extension_metadata/{mod,cmv29,cmv40}.rs`、`rpu/extension_metadata/blocks/{level1,level2,level5,level8}.rs`、`rpu/generate.rs`、`xml/parser.rs`、`utils.rs`。
- 参考实现：`/mnt/data/DV/cm_offline_reverse/python/{cm29_params,cm_offline_input_exact,cm_offline_tone_exact,cm29_lut,cm29_tone,cm_offline_ref}.py`。
- 65³ LUT 校验（本报告）：
  - 文件：`/mnt/data/DV/extracted/cm_offline`，偏移 `0x11c44a0`；
  - 长度 1,647,750；sha256 `c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3`；
  - 头：`30 30 36 36 6c 69 70 74 32 72 67 62 20 41 00 41 00 41 00 ee 01 08 41 f8 be 08 41 f8 be 08 41`；dims `(65,65,65)`；domain six `(494,16648,-16648,16648,-16648,16648)`。
  - PQ 表：`LUT0[932]` sha256 `2ed6038be923b0161239b107e5f5d30f52d2bcd766682b5c3fffb14730b99f80`；`LUT1[944]` `032a09f62ab2f00ad3bf47614daca0d5321860528ae7f3cb02c1a088fee3e1c5`；`LUT2[1025]` `9131c0977435b5cff16a14337a954e6476cf011d692387b8ee60f8b443099274`。

### 7.3 未完成/不在本报告范围

- P0-5 输出阶段（RGB→YUV420P16）与 L5 集成审计：等待其报告；本设计只定义接口。
- 实际 C++/AVX2 实现、构建、测试运行：本报告不实现。
- 真实素材/其他 target（28/49）/CM4.0 插值/multiscale：不在 1.2.0 范围。
- 1.1.0 DEE 性能/内存回归：保留，不在本报告深入。

---

## 8. 建议的实施顺序（P1 → P2）

1. **先定规则/参考 XML**：确认 L8 顺序、输入 RGB16 边界、未知 target/TID、L5 bypass（等 P0-5）。
2. **Bridge v2**：新增 `dvt_rpu_parse_nal_v2`，先用 P0-1b/P0-2 RPU/JSON 做单元测试；旧 bridge 不动。
3. **纯选择层**：`cm_offline_select` + 单测 M1–M24；不依赖 bridge。
4. **Offline RPU/timeline**：继承/短 RPU/帧数/CRC；对照 1.1.0 的 `test_rpu` 风格。
5. **Params builder**：P1–P13；先与 Python/GDB 对照，再进端到端。
6. **Kernel A/B/LUT scalar**：K1–K14；用 test-only RGB16→RGB16 做 0 LSB。
7. **Frame loop + 输出接口**：等 P0-5；先接 RGB16→RGB16 捕获，再接 YUV 输出。
8. **C ABI/API/Python**：`dvt_create_ex`/warning/engine；旧 `dvt_create` 兼容。
9. **AVX2**：V1–V6；最后做性能。
10. **回归**：DEE legacy 全测 + 1.2.0 全测；Windows/Linux。

---

*本报告为设计文档；所有“应/建议”均待 lead 确认后进入实现。*
