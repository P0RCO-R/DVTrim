# P0-5 REPRODUCE — 审计的静态部分与轻量本地检查

本审计以**静态源码审计**为主。下面是本次实际运行过的最小本地检查，以及为什么这些检查
不构成生产实现或 bit-exact 声称。

所有命令在 `/mnt/data/DV/DVTrim` 下执行（除非注明），只读源码；输出只写
`/mnt/data/DV/work/p0_5_output_l5_audit/logs/`（`umask 0077`）与 `/tmp` 的临时产物。
**不要**把本文件当作 1.2.0 生产验收命令；这里没有 1.2.0 的代码。

## 0. 审计时的仓库状态

```
cd /mnt/data/DV/DVTrim
git rev-parse HEAD        # 开始时 35b8ad6；之后 lead 另有 docs commits (328be29, 1e33c10)
git diff --stat v1.1.0 -- src DVTrim.py
# (空: 被审计的 1.1.0 输出链源码与 v1.1.0 逐字节相同)
sha256sum src/cm29_frame.cpp src/cm29_frame.hpp src/cm29_color.cpp src/cm29_color.hpp \
          src/cm29_avx2.cpp src/cm29_fixed.hpp src/cm29_api.h src/cm29_api.cpp \
          DVTrim.py docs/V1_1_DECISIONS.md docs/V1_2_PLAN.md
```

快照见 `logs/static_symbols.txt`、`logs/unchanged_since_110.txt`、`logs/session_config_probe.txt`。
其中 `logs/session_config_probe.txt` 记录本次会话可核验配置（见 §7）。

## 1. 纯 Python 的算术/滤波检查

这些脚本只使用 numpy，不导入或修改 DVTrim 生产源；`check_output_math.py` 通过
`importlib` 读 `tests/reference/dee_renderer_cm29.py` 的 `downsample_chroma_444_to_420`
做交叉校验（不做生产执行）。

```
cd /mnt/data/DV/DVTrim
python3 -B /mnt/data/DV/work/p0_5_output_l5_audit/scripts/check_output_math.py \
  > /mnt/data/DV/work/p0_5_output_l5_audit/logs/check_output_math.log 2>&1

python3 -B /mnt/data/DV/work/p0_5_output_l5_audit/scripts/output_math_probe.py \
  > /mnt/data/DV/work/p0_5_output_l5_audit/logs/output_math_probe.log 2>&1

python3 -B /mnt/data/DV/work/p0_5_output_l5_audit/scripts/scaling_variants.py \
  > /mnt/data/DV/work/p0_5_output_l5_audit/logs/scaling_variants.log 2>&1

python3 -B /mnt/data/DV/work/p0_5_output_l5_audit/scripts/check_rgb_scaling_roundtrip.py \
  > /mnt/data/DV/work/p0_5_output_l5_audit/logs/rgb_scaling_roundtrip.log 2>&1

python3 -B /mnt/data/DV/work/p0_5_output_l5_audit/scripts/probe_downsample_clamp.py \
  > /mnt/data/DV/work/p0_5_output_l5_audit/logs/chroma_clamp_binding.log 2>&1
```

- `check_output_math.py`：从 generator 的 hex 位模式解码 `rgb_to_yuv` 与输出标量；用
  BT.709 primaries+D65 推导的权重和 10-bit limited scale 与存储值比较
  （max 1.16e-8）；与 4 位小数权重的差异（3.34e-5）；四舍五入后的差异（rint 演示）；
  `>>12` 的算术移位表；`downsample` 复现与 repo reference 0 差；`right_eff` 表；
  常数精度敏感性。
- `output_math_probe.py`：转写 step 12-13 的 float32 运算（**未用 FMA**、numpy）对
  200k 随机 RGB16 计算 4 种归一化顺序的差异（2–3 / 600k，max=1）。
  这是**顺序敏感性演示**，不是 production oracle。
- `scaling_variants.py`：另一组 1,000,000 随机 RGB16 样本（20–29 / 3,000,000 差 1）。
- `check_rgb_scaling_roundtrip.py`：4 种归一化都给出 65536 个唯一 0..1023 值。
- `probe_downsample_clamp.py`：水平 9-tap 的 `>>12` clamp 在随机/脉冲输入上会 bind。

## 2. 预编译 native 测试（没有重新编译，避免改工作区）

使用的是仓库 `build/v110-full/` 里 2026-12-22 留下的可执行文件：
`build/v110-full/test_frame` sha256 `bdd71c4d...`、`test_avx2` sha256 `175082be...`
（见 `logs/prebuilt_native_tests.txt`）。它们链接的是当时同一份 1.1.0 源；
本审计只把它们当作**1.1.0 基线回归存在**的证据，不当作 1.2.0 输出阶段的验证。

```
cd /mnt/data/DV/DVTrim
./build/v110-full/test_frame
./build/v110-full/test_avx2
```

结果（`logs/prebuilt_native_tests.txt`）：

```
PASS: test_frame (60 size/pattern cases + validation + L5 + fp env + injectable row)
rows=2464 pixels_full=2546920 pixels_bypass=2544940 mismatches=0
PASS
```

## 3. repo 的 L5 参考测试（它自己会在 /tmp 建临时目录）

```
cd /mnt/data/DV/DVTrim
python3 -B tests/reference/test_l5.py build/v110-full/generated/cm29_fixed_data.cpp
# 该脚本的 compile harness 会自行把给定路径编译到 /tmp 的临时目录（不需要预先生成 .o）
```

`logs/test_l5_attempt.log` 的实际结果：

```
PASS: binary RPU L5 parse via dovi_tool
PASS: native vs Python L5 12x8 (7 dynamic frames)
PASS: native vs Python L5 18x10 (7 dynamic frames)
PASS: native vs Python L5 10x6 (7 dynamic frames)
PASS: R07 tail widths 130/132/134/136, R=0/1/3/7/8/12, narrow and no-L5 neutral
PASS: invalid L5 rejected (Python ValueError, native invalid_argument, input unchanged)
PASS: test_l5 (JSON parse, binary parse, odd/dynamic native parity, invalid margins)
```

它只在 `tempfile.mkdtemp(prefix="dvt-l5impl-")` 下写，不写仓库。本审计未删它
（保留原样，非本次任务的清理对象）。

## 4. 固定矩阵探针（一次性编译 C++）

```
cd /mnt/data/DV/DVTrim
g++ -std=c++20 -O2 -Isrc \
  /mnt/data/DV/work/p0_5_output_l5_audit/scripts/probe_fixed_matrix.cpp \
  build/v110-full/generated/cm29_fixed_data.cpp -o /tmp/p05_probe_fixed
/tmp/p05_probe_fixed
```

输出（`logs/probe_fixed_matrix.log`）：

```
rgb_to_yuv:
  0.1820838451 0.6124024987 0.06181864068
  -0.1003661677 -0.3375614882 0.4379276633
  0.4379276633 -0.3977745175 -0.04015313461
out_scale=1023 out_off=0 y_off_out=64 u_off_out=512 v_off_out=512 out_min=0 out_max=1023
bt1886_scale=163.828 bt1886_off=0.005 rgb_lo=0.005 rgb_hi=100
max|matrix - BT.709 limited(10-bit)| = 1.16e-08
```

**没有留存** `--kobj` 覆盖测试，也没有做 AVX2/scalar 的新比对（已有基线 `test_avx2`
只在上面复跑）。

## 5. 不运行/不可复现的部分

- 本审计**没有**运行 `cm_offline`，没有做 RGB16 0 LSB 或 YUV 对照的端到端验证
  （这是 lead 的 P0-3/P1 工作，不在 P0-5 范围）。
- 本审计**没有**重跑 VapourSynth 套件（需要 VS 环境与构建好的库）；props 行为引用
  `tests/test_vs.py` 源码与 `docs/V1_1_VALIDATION.md` 的既有记录。
- 本审计**没有**重编译 `DVTrim/src`（避免任何工作区写入）；预编译二进制只作基线证据。
- 本审计**没有**改 `DVTrim/` 下任何文件、没有 commit/push。

## 6. 本审计写入的产物

```
work/p0_5_output_l5_audit/
  REPORT.md
  REPRODUCE.md
  DATAFLOW.md
  TEST_MATRIX.md
  ROOT_REVIEW_NOTES.md     (root 的 review prompt；未改，保留)
  scripts/
    check_output_math.py
    output_math_probe.py
    scaling_variants.py
    check_rgb_scaling_roundtrip.py
    probe_downsample_clamp.py
    probe_fixed_matrix.cpp
  logs/
    session_config_probe.txt
    static_symbols.txt
    unchanged_since_110.txt
    check_output_math.log
    output_math_probe.log
    scaling_variants.log
    rgb_scaling_roundtrip.log
    chroma_clamp_binding.log
    prebuilt_native_tests.txt
    test_l5_attempt.log
    probe_fixed_matrix.log
```

（`ROOT_REVIEW_NOTES.md` 是 root 在我审计期间写入的 review prompt，非我写；未修改。）

## 7. 本次会话可核验的配置（环境事实）

`logs/session_config_probe.txt` 记录了 2026-12-23T11:14:18Z 的只读检查：

- `ANTHROPIC_MODEL=cn:deepseek-v4.1-flash`
- `ANTHROPIC_DEFAULT_OPUS_MODEL=global:deepseek-v4.1-flash`
  `ANTHROPIC_DEFAULT_SONNET_MODEL=global:deepseek-v4.1-flash`
  `ANTHROPIC_DEFAULT_HAIKU_MODEL=cn:deepseek-v4.1-flash`
  `ANTHROPIC_DEFAULT_FABLE_MODEL=cn:deepseek-v4.1-flash`
- `CLAUDE_EFFORT=high`
- `CLAUDE_CODE_ENTRYPOINT=sdk-ts`, `CLAUDE_CODE_CHILD_SESSION=1`
- 祖先进程 argv 含 `--permission-mode bypassPermissions --allow-dangerously-skip-permissions`
- `~/.claude/settings.json` 有 `"model": "sonnet"`

**可确认**：上面这些 env/argv 值。
**不能确认**：“本次实际选中了哪个模型路由”以及 “Max 思考强度”是否生效——
`CLAUDE_EFFORT` 只写了 `high`，不能当 Max。本审计不冒充配置断言。
