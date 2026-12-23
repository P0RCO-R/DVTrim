# CM 2.9 target 1：YUV420 对照点审查（2026-12-23）

仅记录实验，不变更产品规格。参考 cm_offline 6.0.0-alpha1 build 3f9c4cea，CPU、禁用 GPU、L2。以下路径相对 DVTrim 的父目录；实验材料在本地，未随本记录提交。

## 官方实测与独立复核

- 首轮 `work/yuv420_baseline/REPORT.md` 提出 TIFF 半幅现象。输出名数字可能被替换为帧号，不能依赖初次运行的文件名区分格式。
- `work/tiff_independent/REPORT.md` §2–3：96×64 非周期配对图只改右半幅。独立无数字输出名，RGB16 正控改变 3070 像素，420p/444p 两组各两份 u16 YCbCr TIFF 全部同一 SHA-256：`f10ba359d341ea1183565d7dae006c2b9b0ab550ecbff4c772516c16c401c0c4`。唯一 strip 为 18432 字节，恰等于完整 16-bit 420 的预期大小。判据是内容与右半幅差分，不是文件大小或缺省标签。
- `work/rgb16_yuv420_reference/REPORT.md` §5：32×32 测试中请求 420p，MXF/J2K 分量采样为 444，MOV ProRes 422 实为 422，独立 J2K 声明 444。该组调用未得到可信的官方原生 420。

## 推导、假设与未确认项

实测 TIFF 载荷与左半幅 444 三元组相符，不可用于全幅 420 验收。写出器缺陷只是假设；未排除其他调用方式，也未据此判定 10-bit TIFF 布局。外部转换的 Y4M/FFV1 逐平面无损往返只证明保存无损，不证明外部转换等于官方下采样。输入 12-bit、输出 10-bit 的官方 420 端到端一致性尚未验证。

## 本地复现索引

在工作区根目录，独立配对图生成与解析见 `work/tiff_independent/scripts/` 及同级报告复现章节。容器与外部参考的完整复现命令：

```sh
bash work/rgb16_yuv420_reference/scripts/reproduce.sh
```

对照 `work/rgb16_yuv420_reference/analysis/` 和 `logs/`，检查实际写出路径、格式、解码值及散列，不能仅凭返回码或输出格式请求判定成功。
