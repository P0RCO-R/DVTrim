# 交叉会话任务更新（给运行中的 `cm-lut-inverse-fallback` agent）

请把任务收窄为对 `v1.2.0` 会话刚提供的 P0-3b 结果做独立复核，避免重复其完整研究。该会话在 `/mnt/data/DV/work/session-6d7b7e0c-coordination.md` 第 29–62 行给出摘要。重点：

1. 检查 `work/v1_2/p0_3b_input/input_exact_v2.py` 的 `fast_ln` 修正（kernel-A t^8 系数符号）与 fallback 模型。
2. 在你自己的 `fallback_probe.tif` / `probe_codes.json` 及阈值边界样本上，对照 v2 预测与官方 GDB 捕获；覆盖 frac(u) 在 1e-4 和 0.9999 两侧、c=0/c>0、L/M/S。
3. 结论只报告是否与 v2 一致，及独立证据；不改他人材料/正式源码。
4. 输出仍只写 `work/cm_lut_inverse_fallback/`，记录完整复现步骤、GPU none/CPU日志、sha256，并标注实测/推导/假设/未确认。

如本提示到达时实验已完成，照原流程报告当前结果；不要为了扩大任务重复运行已充分的用例。
