# P0-6 复现说明（RPU → cm_offline 参考 XML 重建）

所有路径相对 `/mnt/data/DV`。只写 `work/v1_2/p0_6_refxml/`；只读其余材料。
本目录复现的是 **RGB16→RGB16**（64×64，`--targ 1`）验收夹具，不涉及 L5 / YUV420。

## 0. 环境

- cm_offline: `/mnt/data/DV/extracted/cm_offline`（6.0.0-alpha1，sha256 `9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437`）
- dovi_tool: `/home/shad/.local/bin/dovi_tool`（2.3.4，sha256 `92bd25917f33c034448690cb674eeb0d21fb3119ab54037d7f3be92873804239`）
- libdovi: 3.3.2（只读源码引用）
- Python: 3.14.x + numpy；参考模块在 `/mnt/data/DV/cm_offline_reverse/python/`（只读）
- 输入 TIFF: `work/v1_2/p0_1b_review/input/small.tif`（sha256 `5d252c9c…9ab8afd`）；2 帧输入 `work/v1_2/p0_1b_review/input/seq/frame_###.tif`
- 子进程环境: `CUDA_VISIBLE_DEVICES=""`；flags `--targ 1 --disable-gpu --disable-validation`（run_cm_offline.py 强制设置）
- 证据输入（只读，已由 P0-1b/P1-A review 产出）:
  - `work/v1_2/p1_design_review/probe/json/rv_*.json`（dovi_tool export，59 个）
  - `work/v1_2/p0_2_mapping/json/{neutral,lift,full,asym,other,wide}.json`
  - `work/v1_2/p1_design_review/probe/cmout/*.tif`（原 XML cm_offline 输出，用于差异对比）
  - `work/v1_2/p0_2_mapping/results_compare.json`（P0-2 `reffull` sha）

## 1. 一键复现（约 6–8 分钟，4 并行）

```sh
cd /mnt/data/DV/work/v1_2/p0_6_refxml
python3 scripts/build_recon.py          # 69 个重建 XML → xml/recon/
python3 scripts/run_cm_offline.py       # 69 跑 cm_offline → out/, logs/
python3 scripts/verify_roundtrip.py     # 69/69 roundtrip + 原 XML vs 重建差异
python3 scripts/analyze.py              # hashes + Python 参考 0 LSB 检查
python3 scripts/make_tables.py          # case_list.json / CASE_LIST.md / acceptance_matrix.tsv
```

（`run_cm_offline.py` 默认跑全部 69 例；也可以只跑子集：`python3 scripts/run_cm_offline.py rv_l8_order_t1_t28 rv_l2_only_t28 ...`。）

## 2. 关键命令细节

- 重建脚本 `scripts/refxml.py` 的规则和公式见 `REPORT.md` §2；它读 RPU export JSON 的 `cmv29_metadata`/`cmv40_metadata` 块列表，按原顺序写 `<Level2>` / `<Level8>`；每帧一个 `<Shot>`（无 `<Frame>`）；L1 用 `%.12g` 写的 `code/4095`；MD nits 用 `PQ_EOTF(source_code/4095)`。
- cm_offline 命令模板（run_cm_offline.py 生成，写入 `logs/<alias>.log` 头部）：
  ```
  CUDA_VISIBLE_DEVICES="" /mnt/data/DV/extracted/cm_offline \
    -m xml/recon/<case>.xml /mnt/data/DV/work/v1_2/p0_1b_review/input/small.tif out/<alias>.tif \
    --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
    --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
    --targ 1 --disable-gpu --disable-validation
  ```
  （cwd=`work/v1_2/p0_6_refxml`；多帧用例输入 `input/seq/frame_###.tif`，输出 `out/<alias>_###.tif`，另加 `-f 0..N-1`。）
- **输出名别名**：cm_offline 会把输出路径中最后一个数字串替换为帧号（P0-1b review §5.3）。本目录 out 使用全字母别名（`results/alias_map.json`），避免 `rv_l8_order_t28_t1.tif` → `rv_l8_order_t00_t1.tif` 这类改名。请勿直接用含数字的 case 名作输出 basename。
- `--disable-validation`：v5.1.0+L254 2 2 XML 在 cm_offline 6.0.0-alpha1 上 validation 报 L9/L11 不支持 / Level11 missing（P0-2 已记录）；加 `--disable-validation` 后输出与 P0-2 reffull 完全一致。本轮全部 69 例都用了它。

## 3. 结果核对（不需要重跑时应看到的值）

- 69 个重建 XML、69 次 cm_offline 运行、73 个 TIFF 输出。
- `results/cm_offline_recon_runs.json`: 69/69 `rc==0`、69/69 `outputs` 非空、69/69 log 含 `GPU: none`。
- `results/roundtrip_check.json`: `roundtrip_ok` 69/69；`gpu_none_logs` 69；`rc_bad` 空。
- `results/p0_6_analysis.json`: acceptance-eligible 31 case 的 `py_vs_cmoffline_badpix` 全 0（`py_ref_0lsb: true`）；`p02` 12 个 `matches_p02_reffull: true`。
- 参考固定点（sha256 前 12）：
  - 3 个 L8 多块/混合 T1 先重建 → `467e1fa0ced8…`；`rv_unsorted_l8_t28_then_t1` (T28 先) → `80afc6eb988f…`
  - `rv_l8_only`/`rv_l2_only_t28`/`rv_l8_ms1p0`/`rv_l8_ms_neg0p5`（L8 T1=0.4）→ `80afc6eb988f…`
  - `rv_l2_allfields`/`rv_l8_allfields` → `5c977e6bdfe8…`
  - `p02` 的 6 case v510/v205 → `bb67eb501828…`(neutral) /`80afc6eb988f…`(lift)/`5668a9333a99…`(full)/`e45a8e25a7e1…`(asym)/`d45137939852…`(other)/`328dc53ec219…`(wide)
  - `rv_dup_l2_2081` → `984379c22d31…`；`rv_dup_l8_t1` → `bbe0c881b19c…`
- 原 XML vs 重建 XML 差异：`roundtrip_check.json` 的 `diffs` 30 条；例 `rv_l8_shot_t28_frame_t1` maxdiff 36704（3072/4096 px）、`rv_l8_order_t28_t1` 36704。
- 逐 case 分类：`results/case_list.json` / `results/CASE_LIST.md` / `results/acceptance_matrix.tsv`（16 id_accept + 5 flatten_accept + 3 rpu_order_accept + 5 extras + 2 dedup_note + 26 unknown_target）。

## 4. 说明：不声称的内容

- 不声称 L5 / YUV420 bit-exact；本目录不做 YUV。
- 不实现生产 metadata bridge；不改 DVTrim 源码、构建或正式文档；不 commit/push。
- 未知 target/TID 的 26 个 case 用 research TID 代表映射只为观察官方行为；1.2.0 规则按用户决策 2 视为不可用（排除）。
- 只覆盖 64×64、target 1、RGB16→RGB16、`--disable-validation` 的有限输入；其它 target、CM4.0、4K、L5 等不在本轮。
