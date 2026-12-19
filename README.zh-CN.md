本项目由 AI 开发。建议先用短片验证输出，再处理整片。

# DVTrim

**DVTrim v1.0.0 暂不支持 Dolby Vision CM 4.0 或 L8 元数据。**

DVTrim 将已经完成 FEL 合成的 YUV420P12 BT.2020/PQ limited 视频，依据 Dolby Vision
CM 2.9 的 L1/L2 元数据转换为 YUV420P16 BT.709 SDR limited。Python 负责元数据解析与
VapourSynth 调用，C++20 原生内核负责像素处理。

- 英文说明：[README.md](README.md)
- 构建、打包与发布限制：[docs/BUILD.md](docs/BUILD.md)
- 算法说明：[docs/ALGORITHM.md](docs/ALGORITHM.md)
- 变更与项目状态：[CHANGELOG.md](CHANGELOG.md)
- LUT 授权与打包声明：[NOTICE.md](NOTICE.md)
- 许可证：[LICENSE](LICENSE)，MIT License（适用于源码、脚本与文档；不含 LUT 数据）

DVTrim 是非官方独立项目，未经官方参考输出一致性验证，不宣称任何认证。

## 目录结构

```text
DVTrim/
├── DVTrim.py            # 唯一模块入口：DVTrim.DVTrim(clip, l1_path, l2_path=None, ...)
├── dv_cm29.py           # CM 2.9 元数据解析与 Python 参考实现
├── src/
│   ├── planes.cpp       # C++20 像素内核（导出 convert）
│   ├── embedded.cpp     # 内嵌 LUT 访问接口与 SHA-256 校验
│   ├── color.hpp        # 颜色辅助函数
│   ├── export.hpp       # C ABI 导出宏
│   └── kernel.hpp       # C ABI 声明
├── dv_cm29_data/        # 两份受 git 跟踪的固定 LUT 输入（仅有的受跟踪 .bin 文件）
├── scripts/
│   ├── gen_embedded_data.py  # 生成可移植只读 C++ 数组
│   ├── build-linux.sh   # Linux 下 GCC/Clang 的一键 CMake 构建
│   ├── build-msvc.bat   # MSVC 的一键 CMake 构建
│   ├── build-mingw.bat  # MinGW-w64 的一键 CMake 构建
│   └── package.py       # 生成源码/二进制发布包与 SHA256SUMS
├── docs/BUILD.md        # 构建、打包、CI 与发布说明
├── docs/ALGORITHM.md    # 算法说明
├── .github/workflows/
│   ├── ci.yml           # Ubuntu GCC + Windows MSVC 矩阵（push/PR）
│   └── release.yml      # v* 标签：先跑 CI，再发布发布包与 SHA256SUMS
├── CMakeLists.txt       # 统一的 C++20 AVX2 严格浮点 CMake 配置
├── Makefile
├── NOTICE.md            # 项目状态、LUT 授权与打包声明
├── LICENSE              # MIT License（项目源码、脚本与文档；不含 LUT 数据）
├── CHANGELOG.md
├── README.zh-CN.md
└── requirements.txt     # numpy、vapoursynth
```

## 入口

| 入口 | 说明 |
| --- | --- |
| `import DVTrim; DVTrim.DVTrim(clip, l1_path, l2_path=None, ...)` | 唯一公开模块入口 |
| `dv_cm29.hdr_to_sdr(clip, ...)` | 底层函数，使用 Python 参考实现，可传 `_renderer` |
| `libdvtrim.so` / `dvtrim.dll` | 放在 `DVTrim.py` 同目录、由 `ctypes` 加载的原生库（`DVTrim.py` 与 `dv_cm29.py` 共用），导出 `convert`、`dvtrim_verify_embedded`、`dvtrim_lut65_data`、`dvtrim_ranges_data` |
| `DVTRIM_THREADS`、`OMP_NUM_THREADS` | 线程数限制变量（同时设置时优先 `DVTRIM_THREADS`） |

原生库必须在目标平台重新编译，仓库中不提交预编译库。

## 依赖

运行时依赖（`requirements.txt`）：Python 3、`numpy` 和 `vapoursynth`（包含 Python
绑定与原生核心）。`requirements.txt` 不锁定版本；CI 使用 Python 3.12，本地验证使用
Python 3.14、NumPy 2.5.5、VapourSynth R82。

构建 C++ 内核需要支持 C++20 的编译器（GCC 11+ 或 Clang、MSVC 2022、MinGW-w64），
一键脚本需要 CMake 3.20+（简单路径只需要 GNU Make），以及支持 AVX2 的 x86-64
CPU；不需要 AVX-512。编译 C++ 不依赖 VapourSynth 头文件、OpenMP 或任何 Python 包。

```sh
python3 -m pip install -r requirements.txt   # 仅在缺少 NumPy/VapourSynth 时执行
```

## 构建与自测

```sh
scripts/build-linux.sh [构建目录]      # CMake，默认 build/linux
scripts\build-msvc.bat [构建目录]      # CMake，默认 build\msvc
scripts\build-mingw.bat [构建目录]     # CMake，默认 build\mingw
make                                  # Linux 简单路径，不经过 CMake
```

CMake 脚本把 `libdvtrim.so` 或 `dvtrim.dll` 写到项目根目录、与 `DVTrim.py` 同级；
导入库、PDB、目标文件等留在构建目录。编译固定使用 C++20、AVX2，禁用 AVX-512，并使
用严格浮点（GCC/MinGW 为 `-fno-fast-math -ffp-contract=off`，MSVC 为
`/fp:precise`）。不要启用 fast-math 或浮点收缩，否则舍入结果会与参考实现不同。
加载器在 Windows 上查找 `dvtrim.dll`/`libdvtrim.dll`，其他平台查找
`libdvtrim.so`。完整构建步骤与编译选项见 [docs/BUILD.md](docs/BUILD.md)。

项目不附带测试套件。编译后可运行快速自测，检查原生库能否加载、是否导出 `convert`
以及内嵌 LUT 数据是否可读：

```sh
python3 -c "import ctypes, pathlib, DVTrim; lib = ctypes.CDLL(str(pathlib.Path('libdvtrim.so').resolve())); assert hasattr(lib, 'convert'); lut, ranges = DVTrim.cm.get_lut(); print('convert ok, LUT', lut.shape, len(ranges))"
```

## LUT 数据内嵌与授权

两个**固定 LUT 文件**是构建期输入，放在 `dv_cm29.py` 同级的 `dv_cm29_data/`
目录。它们是仅有的受 git 跟踪的二进制文件，也是 `.gitignore` 唯一放行的 `.bin`
文件；该目录中的其他任何文件以及其他 `.bin` 文件都只保留在本地：

```text
dv_cm29_data/
├── builtin_lut_65.bin   # 3 x 65 x 65 x 65 小端 float32 立方体（3,295,500 字节）
└── lutobj_0x300.bin     # 偏移 0x80 处有 9 个小端 float32 范围值的文件头
```

构建时由 `scripts/gen_embedded_data.py`（仅使用 Python 标准库）把两个文件逐字节转换为
构建目录中的可移植只读 C++ 字节数组，并附带字节长度与 SHA-256 摘要。共享库把数组放入
只读内存；原生运行时只校验一次长度和摘要，`DVTrim.py` 与 `dv_cm29.py` 通过同一个已
加载的动态库及 C ABI（`dvtrim_lut65_data`、`dvtrim_ranges_data`、
`dvtrim_verify_embedded`）读取数据。运行时不会从磁盘读取任何 LUT 文件，因此只需复制
Python 模块、原生库等文件，无需 `dv_cm29_data/`。输入文件缺失或格式错误会导致构建
失败。编译项目以及 L1/L2 元数据都**无法生成**这两个固定文件；原始文件随源码包分发。

**动态 tone LUT** 是另一回事：它是运行时根据 L1/L2 元数据在内存中动态生成的 4096 项
表（`dv_cm29.py` 中的 `build_tone_lut`），不是文件，不需要任何外部数据。

分发方式：**源码包**逐字节包含原始的 `dv_cm29_data/builtin_lut_65.bin` 和
`dv_cm29_data/lutobj_0x300.bin`，以及 `scripts/gen_embedded_data.py` 和构建脚本。
**平台包**不包含任何外置 `.bin` 文件，也没有 `dv_cm29_data/` 目录：只包含三个运行时
文件（`DVTrim.py`、`dv_cm29.py`，以及 `libdvtrim.so` 或 `dvtrim.dll`）和必要的说明
与许可文件，LUT 字节内嵌在原生库中。两份文件及其内嵌副本是项目所有者依据自身对该 LUT
数据的分发权随项目分发的。**本项目不因此授予你对 LUT 数据的任何额外权利或许可；
`LICENSE` 中的 MIT License 也不涵盖 LUT 数据。** 对 LUT 数据的使用、复制、转发或再分发
取决于其自身来源及权利人的授权；详见 [NOTICE.md](NOTICE.md)。

## 使用

```python
from pathlib import Path
import sys
sys.path.insert(0, '/path/to/DVTrim')

import DVTrim

base = Path(__file__).resolve().parent
sdr = DVTrim.DVTrim(hdr, base / 'L1.json', base / 'L2.json')
sdr.set_output()
```

`hdr` 必须是已经与元数据帧号对齐的 YUV420P12 VideoNode。不需要 L2 调色时省略
`l2_path`，使用中性 trim。`md_min`、`md_peak`、`tgt_min`、`tgt_peak` 单位为 nit，
`diag_m`、`diag_t` 单位为英寸。不读取 L6；修改目标峰值也不会更换固定色域 LUT 文件。
元数据规则见 [docs/ALGORITHM.md](docs/ALGORITHM.md)。

可选环境变量 `DVTRIM_THREADS`（未设置时为 `OMP_NUM_THREADS`）可限制工作线程数；
在 VapourSynth 下默认不额外创建工作线程。

## CI 与发布

`.github/workflows/ci.yml` 在 push（`v*` 标签除外）、pull request 和手动触发时运行，
矩阵为 Ubuntu 24.04 GCC 与 Windows Server 2022 MSVC（使用真实 Visual Studio C++
工具链）。它用 CMake + Ninja 编译原生内核，核对编译器身份、严格浮点选项与导出的
`convert` 符号，检查原生库能够加载并暴露 `convert`，并对 `scripts/package.py` 做
冒烟测试，不上传或发布任何产物。两个平台任务都会核对生成的嵌入元数据与受跟踪的 LUT
输入（大小与 SHA-256）一致、导出的内嵌数据访问接口返回的两个镜像长度与摘要均匹配，
并确认原生库中包含输入文件的原始字节。CI 不执行转换。

`.github/workflows/release.yml` 仅在推送 `v*` 标签（例如 `v1.0.0`）时运行。它先通过
`workflow_call` 运行完整 CI 矩阵，只有两个平台都通过后，才校验并生成源码包、检查
矩阵构建出的 Linux/Windows 包、写入 `SHA256SUMS` 并创建 GitHub Release。标签版本
必须与 `CMakeLists.txt` 中的 `project(DVTrim VERSION ...)`（当前为 `1.0.0`）一致。

发布包均包含文档集合（`README.md`、`README.zh-CN.md`、`NOTICE.md`、`LICENSE`、
`CHANGELOG.md`、`docs/BUILD.md`、`docs/ALGORITHM.md`）、`DVTrim.py`、`dv_cm29.py`
和 `requirements.txt`：

```text
DVTrim-<version>-linux-x86_64.zip   # 三个运行时文件 + 文档：DVTrim.py、dv_cm29.py、libdvtrim.so（内嵌 LUT）
DVTrim-<version>-windows-x64.zip    # 三个运行时文件 + 文档：DVTrim.py、dv_cm29.py、dvtrim.dll（内嵌 LUT）
DVTrim-<version>-source.zip         # 完整源码树、构建脚本与两份原始 LUT .bin 文件
SHA256SUMS                          # 上述三个压缩包的 SHA-256
```

平台包没有 `dv_cm29_data/` 目录，也没有任何 `.bin` 文件。`scripts/package.py` 在创建
每个压缩包后重新打开校验：所有包都拒绝缓存和构建产物；平台包拒绝任何 `.bin` 文件或
`dv_cm29_data/` 条目；源码包必须逐字节包含两份 LUT 输入。对平台包还会核对生成的嵌入
元数据（大小与 SHA-256）与 LUT 输入一致，并确认原生库中包含输入字节；同时确认
`LICENSE` 仍为 MIT License 且 LUT 单独授权说明仍在。本地发布包生成命令：

```sh
scripts/build-linux.sh
python3 scripts/package.py --platform source  --out dist
python3 scripts/package.py --platform linux   --out dist
python3 scripts/package.py --checksums --out dist
```

发布限制：

- **LUT 数据仅按上述方式、依据单独授权随包分发。** 源码包包含两份原始 LUT 文件；平台包
  只在原生库中内嵌其副本。`LICENSE` 中的 MIT License 不涵盖 LUT 文件及其内嵌副本。不包含
  其他 LUT 文件，也不授予任何额外的 LUT 数据权利。
- 本项目为非官方独立项目，未经官方参考输出一致性验证，不宣称认证；发布与使用请自行
  评估，并建议先用短片验证输出。
- Windows 包需要 Windows 构建产物（由 MSVC CI 或本地 Windows 构建产生），不能在
  Linux 上生成；Linux 包内的 `libdvtrim.so` 为 Linux x86-64、AVX2 构建。
- 工作流只在项目所有者推送 `v*` 标签时由 GitHub 发布，开发者本机不会上传任何内容，
  且标签版本必须与 `CMakeLists.txt` 一致。
- 不支持 macOS、ARM 和非 AVX2 CPU。

详见 [docs/BUILD.md](docs/BUILD.md)。

## 许可证

DVTrim 源码、脚本与文档采用 MIT License（Copyright (c) 2026 P0RCO-R），详见
`LICENSE`。第三方运行时依赖仍遵循各自许可证（VapourSynth 为 LGPL-2.1-or-later，NumPy
为 BSD-3-Clause）。两份固定 LUT 文件及其在原生库中的内嵌副本属于第三方 LUT 数据，依据
单独授权分发，不在 `LICENSE` 的 MIT License 覆盖范围内，也不因此授予任何额外权利；详见
[NOTICE.md](NOTICE.md)。
