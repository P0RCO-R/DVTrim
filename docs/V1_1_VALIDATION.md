# DVTrim 1.1.0 验证评审草案（均未实施）

正式原生路径：待执行。以下参考路径结果不代表原生库已通过。

## 参考实现：逐帧更新与输入偏置

仓库内 `tests/reference/dee_renderer_cm29.py` 为修订副本，外部研究原件保留。以仓库同级 `dee_renderer_cm29/assets` 为本地测试数据，运行 `python3 -B tests/reference/test_reference_cm29.py`：9 项通过；没有素材的跳过不算通过。独立会话核对实际导入路径，直接调用 `render_file` 对比已保存的官方输出：R04 的 13 个三帧样本，R11 的 6 组偏置（二进制和 JSON 两路），中性与 P3 色块，均逐字节一致。显式捕获参数覆盖仅用于研究，不是正式接口。

## 参考实现：Offset 第一阶段

T1 上端改用 `trimmed(1)` 而非 `trimmed(L1.max)`。R03 的 0、2047、2048 已独立全帧核对官方零差异，额外 L1 和非中性 L2 基准未退化。`python3 -B tests/reference/test_offset.py` 的 8 项通过，R12 的 12 组可生成有限表，零源黑位合法。**尚未通过**：3061 有 590238 个样本差异，最大 627；4095 暂时显式拒绝而官方可输出；高 L1 最小值的压力样本亦未对齐。有限性测试不能替代像素一致性验收。

## 参考实现：12 位入口

`python3 -B tests/reference/test_native12.py` 独立验收 12 项通过。色度渐变的 10 位样本扩位后从 `render_frame_12bit` 输入，与官方 10 位输出零差异。仅在扩位后的 U 加 1，604800 个样本变化（最大 8），与 R02 实验一致。支持偶数尺寸并不意味着 R07 的右缘差异已解决。

## C++ 动态表（独立模块，尚未接入 VS）

从仓库根目录构建：`g++ -std=c++20 -O3 -mavx2 -ffp-contract=off -fno-fast-math -Isrc tests/native/test_tables.cpp src/cm29_tables.cpp -o /tmp/test_tables`。159 项通过，独立探针另验 50 项（含多目标乱序、局部无 2081、重复目标、非有限输入与转换溢出）。

与 Python 逐表和常量对照 5045 例：4452 例逐位一致、582 例双方拒绝、8 例 Python 产生非有限系数而 C++ 拒绝、3 例病态线性系统存在有限数值差异。已测常规 RPU、R12 和可计算的 Offset 扫描对齐参考，**不表示官方高 Offset 差异已解决**。保留非有限值拒绝；近奇异解须继续用官方输出裁定，不为追随某一 LAPACK 版本而放宽误差。

## libdovi 与 RPU 时间线（独立模块）

使用锁定的 `dolby_vision` 3.3.2 crate 构建 Rust 静态库，C++ 逐 NAL 调用扁平接口，不要求安装 dovi_tool。独立重建 `cargo build --offline --locked --release`，直链 `test_rpu.cpp`，配置 `DVTRIM_RPU_ASSETS_DIR`、`DVTRIM_R04_RPU_DIR` 和 `DVTRIM_R05_RPU_DIR` 后 141 项通过。合成测试包括 CRC、重复目标、动态 L5、空 NAL、尾帧补齐。

初版另以两份真实 RPU 各取 191201 帧，与导出记录逐帧核对 L1/L2/L5 零差异，各 190 帧缺 2081。后续修订仅验证视频使用的前缀：被忽略尾部既不触发解析错误，也不能满足整片 2081 要求。独立与压缩 DM 缺 L1 均报帧号，避免以全零 L1 建表。无 DM 时使用前帧完整状态；压缩 DM 仅继承基础矩阵、偏置和源字段。空 NAL 不视作视频末尾，避免后续错位。

## 按 clip 隔离的动态表缓存

只缓存 ToneTables，按 L1、源 PQ、实际选中 L2 的 slope/offset/power/saturation 区分。矩阵、偏置和 L5 不在表中，必须由像素路径逐帧取用。LRU 默认限制 32 MiB 表净载荷，不含索引、在途任务和仍被使用的引用。相同键共享在途构建，失败唤醒等待者且可重试。浮点环境在构建结束或异常时恢复。

`test_cache.cpp` 独立验收 80 项通过。真实 RPU 的 191201 帧全部成功取表，1074 个键共 13253160 字节。8 线程随机访问 200000 次与顺序表指纹零差异。这是参数表验证，不是整片渲染或吞吐测试。

## 固定表（仅本地构建）

`python3 -I -B tests/native/test_fixed.py` 独立复测 6 项通过。`scripts/gen_cm29_fixed.py --kobj <本地对象> --output <构建目录>/cm29_fixed_data.cpp` 对五份对象生成相同代码，验证 R08 四表及固定矩阵、标量和目标标志。篡改、缺失和截断会失败。C++ 编译后复核位模式（含 OETF 表中的特殊值）。生成物不入库，输入矩阵、偏置、T1/T2/T3 和动态常量不从固定数据读取。

## C++ 标量颜色行

`python3 -B tests/native/test_color.py <cm29_fixed_data.o>` 编译独立驱动并与仓库参考 `color_kernel_row` 对照。11 例逐样本一致，含 5 组各 50000 个随机左对齐 4:4:4 像素、非默认偏置与源 PQ、P3、非中性 L2 和黑白边界。颜色行接收 16 位左对齐输入，输出 10 位 4:4:4，显式 FMA、软件半精度最近偶数舍入。这里只验颜色核，未覆盖 L5、采样、整帧封装及 SIMD。

## 标量整帧链路（尚未接入 VS）

`test_frame` 覆盖 60 组尺寸与图案、行填充、输入保护、浮点状态及异常。中间色度使用 12 行环形缓冲。L5 后续独立对照：动态四帧 MD5 `1422f50f7d161a30d5c3136387b7990d` 与官方相同，七个奇数边距、零边距和无 L5 的 C++ 渲染与官方逐字节相同。`python3 -B tests/reference/test_l5.py <cm29_fixed_data.o>` 可复核小图与非法边距；无 dovi_tool 时明确跳过额外二进制生成测试。

`render_probe input.yuv rpu.bin output.yuv width height frames [10|12]` 贯通 libdovi、缓存、标量色彩与采样。探针检查全部低 6 位为零后还原 10 位。两组三帧缺失 L2、三个小数偏置用例和中性色块与官方逐字节一致，P3 色块 MD5 一致。单线程标量 1080p 色块约 319–340 ms/帧，作为优化前基线。探针的 10 位输入仅用于对照，不改变 VS 仅收 12 位的约定。

## 共享库接口

Linux 全新 Release 构建通过；`CARGO_NET_OFFLINE=true` 使用已缓存依赖。CMake 参数 `DVTRIM_KOBJ` 指定本地对象，`DVTRIM_OUTPUT_DIR` 指定库输出位置。Linux 限定四个导出 `dvt_version/create/destroy/render`。`tests/native/test_api.py` 10 项通过，包括逐帧错误、CRC、一次补齐警告、越界、8 线程请求、四个 clip 隔离和中性色块官方摘要。编译产物仅本地使用；本次未运行 Windows。

## VapourSynth R82（Linux x86-64）

`python3 -B tests/test_vs.py --lib build/v110-runtime/libdvtrim.so --assets ../dee_renderer_cm29/assets`：10 / 10 项通过。验证无 NumPy 导入与渲染、仅收 YUV420P12、PathLike、官方色块摘要、帧属性、短 RPU 警告、逐帧错误、步幅及低位、生命周期与版本，以及 8 线程乱序访问 4 个 clip。VS 调度帧级并行，回调不嵌套请求帧。封装与原生库须放在同一目录，不能混用 1.0 库。

## AVX2 与帧级调度

默认接口使用 AVX2 颜色核和 L5 旁路核。仅该编译单元允许显式 FMA/F16C，检查可用性；缺扩展或剩余不足 8 像素时用精确标量。VS 负责帧级并发，不额外创建线程池。`test_avx2` 比较 2464 行、全路径 2546920 像素及旁路 2544940 像素，零差异。动态 L5、17 种尾宽与标量一致（并非官方尾宽对照）。VS 和 C ABI 各 10 项通过。

Linux i7-1165G7、GCC 16.2.1，非平坦原生 12 位合成画面，同一共享库 `dvt_render` 单线程同步调用 3 次中位数：1080p 默认 87.121 ms、标量 371.471 ms（4.26 倍）；3840×2160 默认 347.486 ms、标量 1523.679 ms（4.38 倍）。重复及跨模式均逐字节一致。不是整片编码吞吐。

## 原生路径验收清单

- 接口：仅接受 `(clip, rpu="RPU.bin")`，旧调用报错。
- 官方 10bit 测试端：输入 `<<2`，输出 `>>6`，逐样本与参考一致且低 6 位为零。
- 宽高：任意合法偶数宽高。
- 帧长：RPU 长则忽略尾部；短则警告一次，警告列视频帧数、RPU 帧数、补齐数，尾部重复最后一帧完整解析后的有效元数据（含 L5）；零起始无偏移。
- 尾帧中性：RPU 尾帧为中性时，补齐重复该尾帧完整解析后的中性有效元数据（含 L5），不回退到最后一次非中性 L2。
- 动态 L5：逐帧动态 L5 按帧生效，不自动裁剪或修正。
- 元数据：继承与局部中性；整片无有效 2081、同帧重复 2081 报错；CRC 报帧号；损坏不可补；忽略 L8。
- 空文件报错：空 RPU 文件明确报错，不补齐、不静默。
- 属性：BT.709 三属性、Limited、Chroma Left；清 HDR/DV，留时序、SAR。
- 性能：标量基线先验；4K；乱序并发。
- 乱序请求：乱序帧请求与顺序请求结果一致，不串帧、不误用缓存。
