# P0-5 root review notes

审阅结论：报告证据边界清楚，纯静态审计+轻量复算，未声称新 RGB16/YUV 端到端通过。建议 lead 重点吸收以下 4 项：

1. **可直接复用的输出契约**：1.1.0 的 10-bit 4:4:4 矩阵/量化顺序、H 9-tap→clamp→V 12-tap→clamp、12 行 ring、`code10<<6`、stride/padding/props 形成可独立拆出的 output-stage spec。测试矩阵 B1/B2/C1/C2 很适合作为后续实现的 oracle，但当前不能称为 1.2.0 实现已通过。
2. **阻塞性未决：RGB16 scale**。已有演示没有 FMA，不能决定生产公式；必须在 P1 output context 中写死 RGB16→float32→10-bit 的单一公式，并让 scalar/AVX2 共用，避免一位漂移。
3. **阻塞性未决：新数学下 L5 bypass**。旧 bypass 只跳 DEE step 7；cm_offline 是 base rational/L2/65³ LUT，不能自动把旧 step 映射过来。输出阶段应保持与 L5 无关，接收已由上游决定 full/bypass 的 RGB 行；bypass 定义需另开官方/设计小点。
4. **R07/right_eff 与 no-L5 trim_offset clamp** 是旧 DEE 语义，报告正确标为未确认；不要从 1.1.0 复用清单直接升级为 cm_offline 官方事实。

建议交接给 lead：优先在 `P1_design` 中补“output-stage integration contract + RGB16 scale oracle + L5 unresolved gate”，再进行生产 C++；不要把 P0-5 report 中的静态结果作为新路径 bit-exact 验收。
