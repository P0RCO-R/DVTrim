# P0-6 root review

审阅结论：P0-6 交付完整，69 次官方工具运行、69/69 roundtrip、31 个 acceptance-eligible case 与 Python 参考 0 LSB；报告明确排除 L5/YUV420 和 unknown target/TID，证据分类清晰。

关键可交接点：

- 参考 XML 必须来自同一 RPU：每帧扁平化为一个 Shot，保留 RPU block 顺序；原 XML 不能作为验收 oracle，因为十进制/XML→RPU 量化及 shot/frame 顺序都会改变结果。
- 1.2.0 夹具候选是 29 个：21 个 core/flatten + 3 个 crafted RPU 顺序固定点 + 5 个 CM2.9 extras。2 个 dovi_tool dedup 仅 DOC-ONLY，26 个 unknown target/TID 排除。
- `L1=float32(code/4095)`、L2/L8 cm_offline 参数化反解、mastering inverse-PQ、2081/2851/3079→TID1/28/49、v2.0.5 与 v5.1.0+L254 2 2 等价，均有本轮 roundtrip/输出证据。
- `rv_l8_shot_t28_frame_t1` 等 mixed shot/frame 必须使用重建 XML，原 XML 可差 36704 LSB；这是夹具生成规则的阻塞性注意事项。
- 仍未解决/不应扩大结论：L8 首块机制未反编译、未知 TID 官方机制未纳入验收、v5 validation 依赖 `--disable-validation`、其它 target/4K/L5/YUV 未测。
