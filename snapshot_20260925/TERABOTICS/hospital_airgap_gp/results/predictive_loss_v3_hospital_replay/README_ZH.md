# Predictive-Loss v3 医院数据回放

## 一眼结论

冻结的病床开发 v3 artifact 已回放到 `133` 个去重医院 control/ROI
raster（`71` 个编码采集组）。医院数据没有参与 kernel、feature
scale、uncertainty multiplier、decision threshold 或 gate 的拟合。历史医院扫描实际
走的是 22-line zig-zag，因此这只是 retrospective outer-in route-proxy stress
test，不是 prospective clinical validation。

在 `79` 个纯人工审核扫描上，v3 operational decision 的 binary
accuracy 为 `54.4%`，gap recall 为
`83.3%`，good-contact specificity 为
`36.7%`。同一子集上的 dense threshold detector
分别为 `41.8%`、
`100.0%` 和
`6.1%`。包含 accepted pseudo-label 的次要
all-valid 子集共有 `120` 个扫描，v3 binary accuracy 为
`68.3%`。

全部 `133` 个回放的 mean off-route normalized RMSE：amplitude
`0.744`，phase
`0.518`；mean off-route
threshold-mask F1 为 `0.475`。这说明连续
feature 场可以跨到复杂皮肤数据，但固定 threshold 后的 mask 和位置仍明显更困难。

## 评价边界

- Frozen artifact：`/home/xg/Documents/TERABOTICS/hospital_airgap_gp/results/four_direction_predictive_loss_gp_v3/amplitude_phase_predictive_loss_v3_candidate.json`。
- 输入只含去重的 22-line `control`/`ROI` raster；excised tissue 完全排除。
- 路线：完整扫描域向内缩 4 mm，按 frozen 4 mm-pitch outer-in spiral、0.5 mm
  间隔回采（nominal 80 mm / 161 点）。
- 每个规划点只匹配 1.5 mm THz spot radius 内最近的真实 waveform；距离所有 GP
  输入超过 1.5 mm 的 full-raster 点才进入 reconstruction metric。
- 历史数据没有同步 force transient，因此严格使用 THz-only constant-mean fallback。
- 人工标签来自保存的 THz review maps、内窥镜和外部相机照片，但只是 scan-level
  11-class label，不是配准后的 pixel mask 或精确 centroid。
- 继续沿用共同 T076 air reference 和原始 `-1.5` amplitude/phase rule。

## 代表案例

- `correct good`: `25.01.25__T016__ROI`
- `correct gap`: `21.02.26__T069__ROI_1771665316`
- `false positive`: `14.06.25__T038__control`
- `false negative`: `01.03.25__T023__control`

## 输出

- `per_scan_results.csv`：逐扫描 reconstruction、uncertainty、route 和分类结果。
- `classification_summary.csv`：manual-only/all-valid point estimate 与
  patient-bootstrap 95% interval。
- `paired_differences.csv`：v3 减 dense-threshold 的配对 bootstrap。
- `reconstruction_summary.json`：连续场和 mask 汇总。
- `hospital_v3_summary.png`：紧凑汇总图。
- `representative_cases.png`：成功和失败代表案例。
- `run_metadata.json`：冻结输入和局限。
