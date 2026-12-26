# DVTrim 1.2.2：原生 VapourSynth 滤镜

**状态：** 已实现，并在 Linux x86-64、VapourSynth R82 上验证；Windows 构建配置保留，尚未在本机实测。

## 背景

此前的 Python 封装通过 ctypes 调用 `dvt_render`，再用 `core.std.ModifyFrame` 把结果写回 VapourSynth。每帧都要进入 Python 回调；虽然 ctypes 调用会释放 GIL，且 `dvt_clip` 本身支持并发渲染，VapourSynth 仍只能看到一个 Python 滤镜。

1.2.2 把滤镜适配层直接编译进同一个共享库，让 VapourSynth 按原生滤镜调度帧。Python 接口、C ABI 和输出格式不变。

## 组成

- `src/dvtrim_vs.cpp`：VapourSynth 4 滤镜适配层。使用 `third_party/vapoursynth/` 中的 `VapourSynth4.h`、`VSConstants4.h` 和 `VSHelper4.h`，按默认 API 4.0 目标编译（不定义 `VS_USE_LATEST_API`），导出 `VapourSynthPluginInit2`。
- 插件标识 `com.dvtrim`，命名空间 `dvtrim`，函数名 `DVTrim`。插件版本字段为 `VS_MAKE_VERSION(1, 2)`；该宏只编码主、次版本。兼容性判断仍以 `dvt_version()` 为准，1.2.2 返回 `"1.2.2"`。
- 适配层只复用现有 `dvt_create_ex`、`dvt_render`、`dvt_destroy` 等 C ABI，没有新增 C 导出；共享库在 Linux 上仍由 `src/cm29_exports.map` 只导出 C ABI 与 `VapourSynthPluginInit2`。
- 构建不链接 VapourSynth，也不引入新的运行时依赖。插件头文件只用于编译，按 `NOTICE.md` 中的 LGPL-2.1 / WTFPL-2.0 条款分发；VapourSynth 运行时由用户环境单独提供。

## 插件 API

```text
core.dvtrim.DVTrim(clip=..., rpu=..., engine=...)
```

注册签名：

```text
clip:vnode;rpu:data;engine:data:opt;
```

返回类型：

```text
clip:vnode;
```

- `clip` 为固定分辨率、偶数尺寸（至少 2x2）、帧数大于 0 的 `YUV420P12` 视频节点；其他格式报错。
- `rpu` 为非空 UTF-8 路径数据，不允许内嵌 NUL。
- `engine` 可省略，默认 `cm_offline`；也可为 `dee`。
- VapourSynth 4 的视频节点参数类型是 `vnode`，不是 VapourSynth 3 的 `clip`。

适配层的输入校验、错误文本和帧属性策略与 Python 封装保持一致；`dvt_create_ex` 以 aggregate 警告模式创建 clip。

## 线程模型

- 滤镜以 `fmParallel` 注册，依赖输入节点（`rpStrictSpatial`）。`getFrame` 在 `arInitial` 只请求输入第 `n` 帧；在 `arAllFramesReady` 取输入帧、分配 `YUV420P16` 输出帧，并用各平面的读/写指针和字节跨度填充 `dvt_frame_input` / `dvt_frame_output`，然后直接调用 `dvt_render`。
- `getFrame` 不调用 Python、不持有全局锁。`dvt_clip` 在创建后不可变，每帧按自己的帧号独立渲染，因此 VapourSynth 可以在任意多个工作线程上并发调度同一 clip 的不同帧。
- 警告只在创建阶段产生：适配层把 `dvt_create_ex` 的事件写入 VapourSynth 日志（`logMessage(mtWarning, "DVTrim: ...")`）。渲染阶段不产生警告。

## 属性与生命周期

- 输出帧为 `YUV420P16`。适配层复制源帧属性，移除 HDR、HDR10/HDR10+、Dolby Vision、MasteringDisplay、ContentLightLevel、`MaxCLL`、`MaxFALL` 和旧式 `_ColorRange` 键，然后写入 BT.709 矩阵/传递/原色、有限范围与左定位色度。匹配规则与 Python 封装一致（最多去掉一个前导下划线、前缀锚定），因此无关属性、时序和像素宽高比保留。
- 有限范围的枚举值随运行时的 VapourSynth API 版本选择：API 4.2 起有限范围为 0，之前为 1。适配层从 `getAPIVersion()` 读取，不使用编译期常量。
- `mapGetNode` 返回的输入节点引用由滤镜实例持有，并在 `free` 回调中恰好释放一次；`createVideoFilter` 成功后实例数据归滤镜所有，提前失败时释放节点和 clip。`dvt_clip` 在 `free` 中销毁。
- `getFrame` 渲染失败时释放输入/输出帧，并通过 `setFilterError` 返回原生错误文本。

## Python 封装的接入与回退

- 默认路径：封装从 ctypes 已加载的库路径调用 `core.std.LoadPlugin`，再调用 `core.dvtrim.DVTrim(clip=..., rpu=<UTF-8 bytes>, engine=<bytes>)`。
- 插件警告经 `core.add_log_handler` 捕获：封装只收集以 `DVTrim: ` 开头的消息，在创建返回、日志处理器移除、模块级 `_create_lock` 释放之后，用 `warnings.warn` 逐条发出。`_create_lock` 只串行化节点创建与日志捕获，因为 VapourSynth 的日志处理器是全局的。
- 插件创建阶段的 `vs.Error` 被转换为 `RuntimeError`，不会触发回退；真实错误（例如 RPU 无法读取）直接报出。
- 仅在插件无法加载，或当前 VapourSynth 没有 `add_log_handler` 时，才回退到旧的 ctypes + `ModifyFrame` 路径。回退路径输出相同的帧和警告，但每帧会回调 Python。回退只用于兼容。

## 验证

- Linux x86-64、GCC 16.2.1、VapourSynth R82：`tests/test_vs.py` 19/19 通过。测试覆盖插件注册与直接调用、插件与回退在两种引擎下的逐帧等价、插件错误路径、警告捕获（含 warning-as-error）、输入校验、PathLike、两行调用冒烟、并发与生命周期、帧属性、短 RPU、逐帧错误、尺寸/跨度/低 6 位、引擎选择以及版本检查。
- `tests/native/test_api.py` 与 `tests/native/test_offline_api.cpp` 断言 `dvt_version()` 为 `"1.2.2"`；CTest 12/12 通过。
- `tests/bench_plugin.py`（手动基准，不参与 CTest，也不做速度断言）在 1920x1080 合成片段、第 0 帧预热、1 到 8 个调用线程下测得：插件 6.19 → 30.96 fps，回退约 6.2 fps。这是单机本地测量，不构成对其他硬件或片源的性能承诺。
- Windows 的构建配置保留，但本机没有运行 Windows 验证；上述结果不能代替 Windows 实测。

## 非目标与限制

- VapourSynth 无法注销已注册的插件；`tests/bench_plugin.py` 因此先测回退，再测插件。
- 没有 `add_log_handler` 的旧核心仍走回退路径，警告语义保持一致。
- 适配层不改变渲染数学、元数据选择或输出格式；这些仍由既有的 cm_offline 与 DEE 实现决定。
