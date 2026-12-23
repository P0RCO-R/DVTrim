# DVTrim 1.2.0 阶段 0 实验记录

| 点 | 主题 | 报告 | 可复现材料 | 状态 |
|---|---|---|---|---|
| P0-1a | cm_offline CM2.9 target 1 的 L2/L8 核心 fallback 行为（alpha–kilo） | [P0_1a_L2L8_core.md](P0_1a_L2L8_core.md) | `experiments/v1_2/p0_1a/` | 已完成 |
| P0-1b | L2/L8 边界、TID 回退、全局/按帧作用域、重复 L2、多帧、v2.0.5（lima–tango + supp*） | [P0_1b_L2L8_boundary.md](P0_1b_L2L8_boundary.md) | `experiments/v1_2/p0_1b/` | 已完成，**已独立复核** |
| P0-1b-review | 独立复核 P0-1b 六条结论（49 个新用例；新增 L8 多块/ L8Trim extras 发现） | [P0_1b_review.md](P0_1b_review.md) | `experiments/v1_2/p0_1b_review/` | 已完成：6/6 confirmed |
| P0-2 | RPU→参考 XML / RPU→CM29Params 映射（L1 全精度、L2 直接/反解、source endpoints、CM29Params 布局修正） | [P0_2_mapping.md](P0_2_mapping.md) | `experiments/v1_2/p0_2/` | 已完成，**已独立复核** |
| P0-2-review | 独立复核 P0-2（10 个新 case、35 次运行、29 次 GDB；闭合 sourceMid clamp；发现 dovi_tool L1 clamp） | [P0_2_review.md](P0_2_review.md) | `experiments/v1_2/p0_2_review/` | 已完成：主结论 confirmed；一般化修正；sourceMid 公式闭合 |
| P0-3a | kernel A 精确输入 stage（LUT0/LUT1/LUT2、快速数学、FMA）；LUT2 为最终 z 来源；端到端 0 LSB（64/64） | [P0_3a_input_exact.md](P0_3a_input_exact.md) | `experiments/v1_2/p0_3a/` | 已完成，**已独立复核** |
| P0-3a-review | 独立复核 P0-3a（3 组新输入、GDB、LUT/矩阵/分支/端到端）；常规域 6/6 confirmed；新增 frac(u) 回退条件与 fast_ln caveat | [P0_3a_review.md](P0_3a_review.md) | `experiments/v1_2/p0_3a_review/` | 已完成；全局位精确需 P0-3b |
| P0-3b | 输入 stage 边界闭合：kernel-A fast_ln（t^8 符号）、frac(u) 回退、L/M/S 掩码；pre-tone 320+64 case 0.0；端到端 0 LSB | [P0_3b_input_boundary.md](P0_3b_input_boundary.md) | `experiments/v1_2/p0_3b/` | 已完成，**已独立复核** |
| P0-3b-review | 独立复核 P0-3b（64 个新 case、GDB、live 常量池/kernel-B 探针）；数值结论 confirmed；kernel-B 符号叙述修正 | [P0_3b_review.md](P0_3b_review.md) | `experiments/v1_2/p0_3b_review/` | 已完成：v2 0.0/0 LSB confirmed；旧模型 + 号是 P0-3a 推导错误 |
| P0-3b-cross-review | 跨会话独立交叉复核：64×64 探针 + 65536 中性码×3 通道；v2 0 反例；f32 阈值/闭区间 | [P0_3b_cross_review.md](P0_3b_cross_review.md) | `experiments/v1_2/p0_3b_cross_review/` | 已完成：192/192、196608/196608 一致 |
| P0-3c | tone curve 精确闭合（JIT fast cbrt/pow、无条件 fast_pow、rational FMA）；tone 中间量 0 ULP；端到端 0 LSB | [P0_3c_tone.md](P0_3c_tone.md) | `experiments/v1_2/p0_3c/` | 已完成，**已独立复核** |
| P0-3c-review | 独立复核 P0-3c（新 ramp、全部 1080 行 If、新 L2）；新增 clamp(I_adj,0,1) 发现；高饱和 field_6 修复 | [P0_3c_review.md](P0_3c_review.md) | `experiments/v1_2/p0_3c_review/` | 已完成：6 条 confirmed（声明范围）；clamp 缺口已修复 |
| P1-A 设计 | 元数据选择层（决策 C）、warning ABI、模块架构、C++/AVX2 接口、测试矩阵 | [P1_design.md](../P1_design.md) | `experiments/v1_2/p1_design/` | 已完成，**已独立复核**；10 条事实 confirmed；部分决策待修订 |
| P1-A 复核 | 独立复核 P1-A 事实性声明（L8 顺序/TID/L8Trim/v40/1.1.0 冲突/LUT 等） | [P1_design_review.md](../P1_design_review.md) | `experiments/v1_2/p1_design_review/` | 已完成：10 条 confirmed；LUT 偏移/shot-frame 扁平化/未知 target 偏差等修正 |
| P0-5 | 1.1.0 输出阶段（RGB→YUV420P16）与 L5 集成 spec-only 审计 | [P0_5_output_L5.md](../P0_5_output_L5.md) | `experiments/v1_2/p0_5/` | 已完成（另一会话）；输出阶段/L5 边界与风险 |
| P1-B1 | C++ 标量核心原型（CM29Params + exact kernel A/B + 65³ LUT + RGB16→RGB16） | [P1_core_prototype.md](../P1_core_prototype.md) | `experiments/v1_2/p1_core/` | 已完成：测试集 0 ULP/0 LSB（15/15 e2e） |
| P1-B2a | Bridge v2 原型（libdovi v29+v40 全量 L2/L8，旧 ABI 保留） | [P1_bridge_v2.md](../P1_bridge_v2.md) | `experiments/v1_2/p1_bridge_v2/` | 已完成：与 JSON/block_order/旧函数 0 差异；待集成 |
| P1-B2b | 离线时间线 + 元数据选择（最终决策）+ warning 聚合/ABI 原型 | [P1_b2b_meta.md](../P1_b2b_meta.md) | `experiments/v1_2/p1_b2b_meta/` | 已完成：51 单测/语料 0 差异/31 cmlog 无 unexpected；待集成 |
| P0-6 | RPU→cm_offline 参考 XML 重建（验收夹具） | [P0_6_refxml.md](../P0_6_refxml.md) | `experiments/v1_2/p0_6/` | 已完成（另一会话）：69/69；29 个 0-LSB 夹具候选；26 个 unknown_target 排除 |
| P1-B3a | 生产集成：Bridge v2 + cm_offline 模块 + C ABI + YUV 输入/输出 + L5 + 构建/测试 | [P1_b3a_integration.md](../P1_b3a_integration.md) | `experiments/v1_2/p1_b3a/` | 已完成并合入：CTest 11/11、core-only 8/8、RGB16 43 case 0 LSB |
| P1-B3b | offline AVX2 行内核 + 标量对拍 + 性能 | [P1_b3b_avx2.md](../P1_b3b_avx2.md) | `experiments/v1_2/p1_b3b/` | 已完成并合入：CTest 12/12、core 9/9、0 ULP 对拍、2.9× 加速 |
| P1-B3c | 文档/打包/CI/Python 集成测试与收尾验证 | [P1_b3c_finalize.md](../P1_b3c_finalize.md) | `experiments/v1_2/p1_b3c/` | 已完成并合入：12/12、9/9、源码包 `--inspect` OK（P1-B3c 时点 133 文件）、test_api 13/0、test_vs 12/0 |
| P1-B3-review | 独立审计（只读）：构建/验收/元数据/代码/legacy/打包/文档 | [P1_b3_review.md](../P1_b3_review.md) | `experiments/v1_2/p1_b3_review/` | 已完成：Critical 0、Major 1（Windows CI DLL）、Minor 8；修复见 [P1-B3d](../P1_b3d_audit_fixes.md) |
| P1-B3d | 审计问题修复（R07/无 L5、Windows DLL、LUT0 上界、文档一致性）与收尾验证 | [P1_b3d_audit_fixes.md](../P1_b3d_audit_fixes.md) | `experiments/v1_2/p1_b3d/` | 已完成：CTest 12/12、core 9/9、RGB16 43×2 0 LSB、test_api 13/0、test_vs 12/0、源码包 `--inspect` OK |

说明：输入/输出 TIFF、GDB dump、LUT dump 等大文件不提交，保留在 `/mnt/data/DV/work/v1_2/`；报告和 `results_*.json` 记录路径与 sha256。
