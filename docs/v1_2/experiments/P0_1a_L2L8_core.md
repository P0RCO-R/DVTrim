> **仓库记录说明**：本报告来自 `/mnt/data/DV/work/v1_2/p0_1_l2l8/REPORT_core.md`。可复现脚本、XML、结果和日志已提交在 `experiments/v1_2/p0_1a/`；输入/输出 TIFF 留在工作目录（sha256 见 `results_core.json`，输入与 `/mnt/data/DV/work/reverse_meta/meta/assets/small.tif` 相同）。
>
> 结论标签：`[官方实测]` = cm_offline 实际运行；`[源码推导]`；`[实验假设]`；`[尚未确认]`。

# P0-1a：cm_offline CM2.9 target 1 的 L2/L8 核心 fallback 行为实测

日期：2026-12-23　工作目录：`/mnt/data/DV/work/v1_2/p0_1_l2l8/`
范围：仅官方 `cm_offline`，不使用 DEE / dee_dv_renderer / dvcmrenderer；未修改 DVTrim 源码与 git。

标签说明：
- **[官方实测]**：本次对官方 `cm_offline` 实际运行得到的结果（逐样本数组 + sha256）。
- **[源码推导]**：本次未直接测，来自既有逆向材料/机制推断。
- **[实验假设]**：本实验的设计条件/假设。
- **[尚未确认]**：证据不足，需其他用例或后续阶段确认。

---

## 1. 目标与范围

回答 1.2.0 阶段 0 的问题：cm_offline 在 CM2.9（v5.1.0 XML + `<L254><CMVersion>2 2</CMVersion>`）target 1 下，L2/L8 的官方实际 fallback 边界是什么，与已确认的“方案 A”产品规则是否一致。

- 11 个**单帧**用例 `alpha`–`kilo`（定义见 `cases.json`），均为 64x64 RGB16 输入、target 1、TID1。
- 不在本次范围：多帧序列、跨 target（TID28/49）、“任意 L2”的全局作用域、CM4.0、L8 插值、L1 变化、DVTrim 源码行为。这些由其他子用例覆盖。

## 2. 环境、命令、flags

- 工具：`/mnt/data/DV/extracted/cm_offline`，`cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da) built Dec 11 2026 06:22:09`（官方 Dolby 工具）。
- 主机：Linux 7.3.8-200.fc44.x86_64 x86_64，8 CPU；CPU 管线（`--disable-gpu`）。
- 输入：`input/small.tif`，64x64 RGB16，sha256 `5d252c9cd3894d937941626bca95db0c81a1267c53fb457d138991ef69ab8afd`；像素范围 0–65520，R/G/B 分别 112/96/112 个不同值。
- 统一 flags（下表记作 **F1**）：

```
cm_offline -m xml/<case>.xml input/small.tif out/<case>.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
  --targ 1 --disable-gpu --disable-validation
```

- 每个日志第一行由 `run_core.py` 写入完整命令，可直接复现。
- `--disable-validation` 的必要性已单独验证：对 `kilo/juliet/foxtrot/delta` 去掉该 flag 重跑，输出与主运行 **bit-identical**；验证器只报 `level 9 is not supported`、`level 11 is not supported`（v5.1.0 验证器不认识 L9/L11），**未对 L2/L8 报错**。因此该 flag 不会掩盖 L2/L8 相关问题。补充日志：`logs/noval_<case>.log`。
- flags 重建可信度：用 F1 重跑 `alpha` 得到的 sha256 与前一子智能体遗留的 `out/alpha.tif` 完全一致（`0aa7f6dd…`），说明命令与 flags 复现正确。

## 3. 材料核对（未盲信前序材料）

- 11 个 XML 的 `<Version>=5.1.0`、`<CMVersion>=2 2`、`<Level2>/<Level8>` 数量、`<TID>`、`<Trim>`、`<L8Trim>`、`<MidContrastBias>`、`<HighlightClipping>`、`<SaturationVectorField>`、`<HueVectorField>` 均已逐项核对，与 `cases.json` 定义一致（机器可读见 `results_core.json` 的 `runs[].xml_fields`）。
- 结构说明 **[实验假设]**：L2/L8 均同时写在 **shot 级和 frame 级**（每个用例内部两级值相同，因此 L2/L8 计数为 2）。同一用例内一致，故成对比较的结论不受影响；但“仅 frame 级”或“两级值不同”的情形本次未测。
- 未发现需要修正的 XML 字段错误；未重建 XML。遗留 `out/alpha.tif`、`logs/alpha*.log` 与本轮 `alpha` 结果一致（`out/alpha_nodv.tif` 与 `out/alpha.tif` 同 sha256）。

### 3.1 XML 关键字段核对表

| case | L2（shot+frame 各一份） | L8（shot+frame 各一份） | 与用例定义 |
|---|---|---|---|
| alpha | TID1 `0 0 0 0 0 0 0 0 0` | 无 | 一致 |
| bravo | TID1 `0 0 0 0.4 0 0 0 0 0` | 无 | 一致 |
| charlie | TID1 `0 0 0 0.4 0.2 0.3 0.4 0.5 0.6` | 无 | 一致 |
| delta | TID1 neutral | TID1 L8Trim `0.4 0 0 0 0 0`，mid/clip/vec=0 | 一致 |
| echo | TID1 lift=0.4 | TID1 L8Trim `0.2 0 0 0 0 0`，mid/clip/vec=0 | 一致 |
| foxtrot | 无 | TID1 L8Trim `0.4 0 0 0 0 0`，mid/clip/vec=0 | 一致 |
| golf | 无 | TID1 L8Trim `0.4 0.2 0.3 0.4 0.5 0.6`，mid/clip/vec=0 | 一致 |
| hotel | 无 | TID1 L8Trim `0 0 0 0 0 0`，mid=0.07，clip=0.08 | 一致 |
| india | 无 | TID1 L8Trim `0 0 0 0 0 0`，sat/hue=`0.5 0 0 0 0 0` | 一致 |
| juliet | 无 | TID1 L8Trim `0 0 0 0 0 0`，mid=0.07，clip=0.08，sat/hue=`0.5 0 0 0 0 0` | 一致 |
| kilo | 无 | 无 | 一致 |

## 4. 运行结果

11 个用例全部 `exit code = 0`、输出文件均存在、均写出 1 帧；全部日志的算法行均为 `Content Mapping Algorithm: CM 2.9`，target 行为 `Target: 1 (100-nit, BT.709, BT.1886, Full (HOME))`，均无 `ERROR`/`FAIL`。

### 4.1 用例结果表（flags 均为 F1）

| case | 用例含义 | XML | 输出存在 | sha256（前16） | 与参考比较（max / mean abs diff） | 日志算法 | 结论 | 标签 |
|---|---|---|---|---|---|---|---|---|
| alpha | L2 neutral，无 L8 | `xml/alpha.xml` | 是 | `0aa7f6dd1874ab0d` | 基线；vs input 30334 / 7789.12（≠输入）；vs bravo 47956 / 12684.34 | CM 2.9 | L2 neutral 基准；基础映射仍生效 | [官方实测] |
| bravo | L2 lift=0.4 | `xml/bravo.xml` | 是 | `23ddfecbc9e1742c` | vs alpha 47956 / 12684.34（不同） | CM 2.9 | L2 lift 确实改变输出，比较基准有效 | [官方实测] |
| charlie | L2 full | `xml/charlie.xml` | 是 | `fef2c2ffca0f8e4d` | vs alpha 58363 / 18515.09（不同） | CM 2.9 | L2 full 参考 | [官方实测] |
| delta | L2 neutral + L8 lift=0.4 | `xml/delta.xml` | 是 | `0aa7f6dd1874ab0d` | vs alpha **bit-identical** 0 / 0 | CM 2.9 | L2 存在时 L8 被忽略 | [官方实测] |
| echo | L2 lift=0.4 + L8 lift=0.2 | `xml/echo.xml` | 是 | `23ddfecbc9e1742c` | vs bravo **bit-identical** 0 / 0 | CM 2.9 | L2 存在时 L8 被忽略（L8 值不同也不影响） | [官方实测] |
| foxtrot | 无 L2 + L8 lift=0.4 | `xml/foxtrot.xml` | 是 | `23ddfecbc9e1742c` | vs bravo **bit-identical**；vs alpha 47956 / 12684.34 | CM 2.9 | 无 L2 时 L8 fallback 生效，等价于 L2 lift=0.4 | [官方实测] |
| golf | 无 L2 + L8 full | `xml/golf.xml` | 是 | `fef2c2ffca0f8e4d` | vs charlie **bit-identical**；vs alpha 58363 / 18515.09 | CM 2.9 | L8 full fallback 等价于 L2 full | [官方实测] |
| hotel | 无 L2 + L8 mid/clip（L8Trim=0） | `xml/hotel.xml` | 是 | `0aa7f6dd1874ab0d` | vs alpha **bit-identical** | CM 2.9 | mid/clip 在 CM2.9 fallback 未影响输出 | [官方实测] |
| india | 无 L2 + L8 vectors（L8Trim=0） | `xml/india.xml` | 是 | `0aa7f6dd1874ab0d` | vs alpha **bit-identical** | CM 2.9 | vectors 在 CM2.9 fallback 未影响输出 | [官方实测] |
| juliet | 无 L2 + L8 mid/clip/vectors（L8Trim=0） | `xml/juliet.xml` | 是 | `0aa7f6dd1874ab0d` | vs alpha **bit-identical** | CM 2.9 | mid/clip/vectors 组合也未影响输出 | [官方实测] |
| kilo | 无 L2、无 L8 | `xml/kilo.xml` | 是 | `0aa7f6dd1874ab0d` | vs alpha **bit-identical**；vs input 30334 / 7789.12 | CM 2.9 | 不报错，产出与 L2 neutral 相同的中性 trim 结果 | [官方实测] |

完整 sha256：

```
alpha    0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093
bravo    23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125
charlie  fef2c2ffca0f8e4d5366c65319a56e3a83824a8fe113a80c717116e89ab78556
delta    0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093
echo     23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125
foxtrot  23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125
golf     fef2c2ffca0f8e4d5366c65319a56e3a83824a8fe113a80c717116e89ab78556
hotel    0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093
india    0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093
juliet   0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093
kilo     0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093
```

（`results_core.json` 的 `runs[]` 还记录了完整命令、xml/input sha256、退出码、耗时、日志关键行、shape/dtype。）

### 4.2 日志关键行核对

- 11 例均含：`Metadata ingested from …`、`Target: 1 (100-nit, BT.709, BT.1886, Full (HOME)) from the metadata (--targ)`、`Content Mapping Algorithm: CM 2.9`、`DynamicDolbyVision: Apply Content Mapping 2.2`、`Wrote frame 0`、`Finished writing frames to …`。
- 11 例主运行日志均无 `ERROR`、无 `FAIL`。仅有以下 WARN（每例相同）：
  - `Metadata Validation has been disabled. Verify the output is correct.`（由 `--disable-validation` 产生）
  - 8 条 `SchedulerCM40: scheduleCPU: Couldn't find CM40/...`（CM2.9 SDR target 跳过 multiscale 的预期噪声；日志另有 `CM 2.9 SDR target: skipping the multiscale stage.`）
  - 2 条 `TIFFFetchNormalTag: Warning, ASCII value for tag "Software" does not end in null byte.`（来自输入 TIFF，每例 2 条）
- 日志中**没有** L2/L8 选择/fallback 的显式声明行；以上结论来自逐样本输出等价性，而非日志声明。这一点在解读时需注意。
- 补充（validation 开启）4 例：`FAIL cm_offline/validate: level 9 is not supported`、`level 11 is not supported` 各 1 次，随后 `Metadata validation reported errors; continuing anyway`；输出与主运行同 sha256。

## 5. 核心结论

1. **L2 存在时 L8 是否被忽略：是。** `delta`（L2 neutral + L8 lift=0.4）与 `alpha`（仅 L2 neutral）逐样本 bit-identical；`echo`（L2 lift=0.4 + L8 lift=0.2）与 `bravo`（仅 L2 lift=0.4）bit-identical。两个 L8 值不同（0.4/0.2），结论一致。**[官方实测]**
2. **无 L2 时 L8 是否 fallback：是，且确实生效。** `foxtrot`（仅 L8 lift=0.4）与 `bravo`（仅 L2 lift=0.4）bit-identical；`golf`（仅 L8 full）与 `charlie`（仅 L2 full）bit-identical；同时 `foxtrot`/`golf` 都显著不同于 `alpha`，排除“L8 被整体忽略”的解释。**[官方实测]**
3. **L8Trim 映射：** `L8Trim` 的 6 个值按顺序等价于 L2 的 pos3–pos8（1-based 第 4–9 个）：`[lift, gain, gamma, chroma_weight, saturation_gain, ms_weight]`。`foxtrot↔bravo`、`golf↔charlie` 的 bit-identical 直接支持该等价性。**[官方实测]**（等价性）；字段语义命名 **[源码推导]**（既有逆向报告）。
4. **L8 mid/clip/vectors 是否忽略：在 CM2.9 target 1 fallback 中未参与输出。** `hotel`（mid=0.07、clip=0.08）、`india`（sat/hue vectors=0.5）、`juliet`（三者同时）均与 `alpha` bit-identical。**[官方实测]**（条件：L8Trim=0、单帧、target 1、TID1）。
   - 本实验不能区分“解析后忽略”与“完全未解析”；但 `foxtrot/golf` 证明 L8Trim 被解析，且既有逆向材料显示同名字段在 CM4.0 生效，故“CM2.9 fallback 忽略这些字段”是行为性结论。
5. **无 L2 且无 L8 的官方行为：不报错。** `kilo` 退出码 0、正常写出输出，日志无 `ERROR`/`FAIL`，输出与 `alpha`（L2 neutral）bit-identical。即官方使用**中性 trim 默认值**继续做 CM2.9 基础映射（输出≠输入，max diff 30334），而不是报错或直通。**[官方实测]**
6. **基准有效性：** `alpha` vs `bravo` 明显不同（max 47956、mean 12684.34、8896/12288 样本变化），L2 lift 确实改变输出，比较基准未失效。**[官方实测]**

## 6. 与“方案 A”产品规则的差异

方案 A（用户已确认）：有任意 L2（全局）→ L8 不参与；整部影片完全没有 L2 才用 L8 fallback；无 L2 且无 L8 时报错。

| 规则 | 官方 cm_offline 实测 | 与方案 A |
|---|---|---|
| 有 L2 → L8 不参与 | 是（delta/echo 与仅 L2 基准 bit-identical） | **一致** |
| 无 L2 → 使用 L8 fallback | 是（foxtrot/golf 与 L2 等价） | **一致** |
| L8 仅 L8Trim 生效、mid/clip/vectors 不参与（CM2.9） | 是（hotel/india/juliet 无变化） | 若方案 A 的 L8 fallback 也按此实现则**一致**；需 DVTrim 明确按 CM2.9 语义实现 |
| 无 L2 且无 L8 → 报错 | **否**：rc=0，静默输出中性 trim 结果 | **不一致**（唯一明确差异） |

**关键实现含义：** DVTrim 1.2.0 不能把“无 L2 且无 L8 应报错”的判断交给 cm_offline —— 官方会成功返回并写出中性结果。必须在调用前由 DVTrim 自行检测并报错，否则用户会得到静默的中性输出。

**作用域提示：** 官方“任意 L2”是否按 metadata 全局（一旦任何 target 存在 L2，所有 target 的 L8 fallback 都被禁用）在 alpha–kilo 中**未覆盖**（本组只有 target 1、TID1）；既有逆向报告（`work/reverse_meta/REPORT.md` B6）称是全局。方案 A 写的是“整部影片完全没有 L2”，也是全局语义，方向一致，但本组结论不足以独立确认，需 `lima/oscar` 等用例确认。**[尚未确认]**（本实验）/ 既有报告为 [官方实测]。

## 7. 未确认 / 异常项

- 仅覆盖：单帧、target 1、TID1、64x64 合成图、CM2.9。多帧序列、跨 target、其他 TID、真实素材、CM4.0 未测。
- L2/L8 在 shot 与 frame 两级重复写入；仅 frame 级、仅 shot 级、或两级值不同的行为未测。**[实验假设]**
- L8 mid/clip/vectors 只在 `L8Trim=0` 条件下测试；`L8Trim` 非零时这些字段是否参与未在本组验证（既有逆向报告称不参与）。**[尚未确认]**
- “中性输出”是相对于 L2 neutral；输出仍应用 CM2.9 基础映射（vs input max 30334），不是直通。**[官方实测]**
- 日志无 L2/L8 决策行，所有 fallback 结论基于输出等价性。**[官方实测]**
- validation 开启时的 `level 9/11 not supported` 是 v5.1.0 验证器限制，与 L2/L8 无关；主运行用 `--disable-validation` 规避，且已证实输出不变。**[官方实测]**
- CM40 Scheduler WARN 为 CM2.9 SDR target 的预期噪声，与 L2/L8 无关。**[官方实测]**
- 无异常退出、无缺失输出、无未预期 ERROR/FAIL。

## 8. 可复现材料清单

本目录（`/mnt/data/DV/work/v1_2/p0_1_l2l8/`）：
- `run_core.py`：11 例统一运行脚本（F1；写 `out/<case>.tif`、`logs/<case>.log`、`results_core_raw.json`）。
- `compare_core.py`：逐样本数组比较 + sha256 + XML 字段核对 + 日志关键行提取，生成 `results_core.json`。
- `cases.json`：用例定义与 XML sha256。
- `xml/alpha.xml` … `xml/kilo.xml`：11 个被测 XML（另含 lima–tango 等非本组用例）。
- `input/small.tif`：64x64 RGB16 输入。
- `out/alpha.tif` … `out/kilo.tif`：11 个输出；`out/noval_{kilo,juliet,foxtrot,delta}.tif`：validation 开启的补充输出。
- `logs/alpha.log` … `logs/kilo.log`：主运行日志；`logs/noval_*.log`：补充日志；`logs/alpha_dv.log`/`alpha_nodv.log`：前序遗留日志（已核对）。
- `results_core.json`：机器可读结果（runs、pairs、xml_fields、log_summary、supplementary_validation_on）。
- `scripts/build_xml.py`、`scripts/tiffio.py`：XML 生成与 TIFF 读取脚本（本轮未改动 XML）。
- 旁证（非本实验主证据）：`/mnt/data/DV/work/reverse_meta/REPORT.md` §2.2 B1–B7（结论一致：B1/B2/B3/B4/B5 分别对应本组 delta/echo、foxtrot/golf、golf/charlie、hotel/india/juliet、kilo）。
