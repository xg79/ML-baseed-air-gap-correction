# 医院 THz Air-Gap 早期预测实验

这个目录记录医院测量数据上的新版实验：人工核查标签、固定 zigzag 扫描 pattern、2D surface 插值、以及“每扫完一条线就预测一次”的 early stopping baseline。

这个仓库里**不包含**医院原始 `.npz`、实拍照片、endoscope 图片、完整 surface tensor。

## 目标

这里真正想回答的机器人问题不是单纯：

```text
air gap 在哪里？
```

而更接近：

```text
每扫完一条线后，当前信息是否已经足够判断接触良好？
还是需要继续扫描 / 检查 / 调整？
```

目前最靠谱的训练目标是二分类：

```text
good_contact vs any_gap
```

完整 11 类位置预测现在还不稳定，因为非 good_contact 的类别太少。

## 人工标注里的重要判断

人工核查时发现，很多 THz 特征看起来像 air gap，但并不一定能通过旋转 probe 修正：

- scar 或皮肤病灶导致的误判
- 皮肤干燥或局部形态异常
- 肉眼可见但尺度很小的 air gap
- 皮肤接触面天然不平
- 区域内部/中心的低接触区域，而不是边缘 air gap

所以这版训练里：

- `good_contact_scar` 被归为 `good_contact`
- 同时保留 `manual_artifact_type=scar`
- 你人工标成 `good_contact` 的 tiny / non-actionable gap 继续作为 `good_contact`
- `excised_ROI` 不进入训练

这个处理是有意的：如果某些问题不能通过旋转 probe 修正，机器人策略不应该把它们当成“需要旋转修正的 air gap”。

## 固定 Pattern 和逐线预测

这里补做了一个关键修正：

之前 baseline 只测过 `1/2/4/8` 条线，而且有些结果来自 full surface 抽样。那适合测试“任意 pattern 提取”，但对 early stopping 会偏乐观。

现在 fixed-pattern 版本使用所有 prefix：

```text
measured_first_1_lines
measured_first_2_lines
...
measured_first_22_lines
```

这些输入只来自实际测到的前 `N` 条 zigzag 扫描线，不使用完整扫描之后的 surface 信息。因此它更接近真实的“扫到第 N 条线后是否可以停”的问题。

每个 `N` 都单独训练一个 binary model。推理时，第 `N` 条线扫完后，用第 `N` 个模型输出：

```text
P(good_contact)
P(any_gap)
confidence
```

逐线推理脚本：

```bash
python3 hospital_airgap/scripts/predict_line_progression.py \
  path/to/sample_surface_patterns.npz \
  --model-dir hospital_airgap/models/linear_stats_by_line
```

下面的逐线表展示的是每个 line prefix 上观测到的最佳模型。仓库里打包的是轻量的 `linear_stats_by_line` baseline，因为它为 1 到 22 条线都提供了一个很小、固定维度的 stats 模型，比较适合做连续逐线推理。

## Surface 和 Pattern 生成

脚本：

```text
hospital_airgap/scripts/build_surface_patterns.py
```

会生成：

- 插值得到的 2D THz feature surface
- 任意 grid pattern，例如 `pattern_grid_16`
- 固定扫描 prefix，例如 `measured_first_14_lines`

默认使用的特征：

```text
p2p
peak_amp
peak_delay
energy
amp_rmse
phase_rmse
```

默认不使用 `air_flag` 和 `air_score`，因为它们来自旧规则检测器，容易把旧算法答案泄漏给新 ML 模型。

## 严格 Fixed-Pattern 二分类结果

评估方式是 5-fold grouped cross-validation，并按 date/patient 分组，避免同一个病人的 ROI/control 同时出现在训练和测试里。

最佳逐线 binary 结果：

```text
line count: 14
model: linear
features: stats
accuracy: 0.841
balanced accuracy: 0.827
macro F1: 0.823
samples: 126
```

第 10 条线时已经比较接近：

```text
line count: 10
model: linear
features: stats
accuracy: 0.803
balanced accuracy: 0.800
macro F1: 0.788
samples: 127
```

逐线最佳结果：

| 已扫线数 | 最佳模型 | 特征 | 样本数 | Accuracy | Balanced accuracy | Macro F1 |
|---:|---|---|---:|---:|---:|---:|
| 1 | mlp | raw | 127 | 0.787 | 0.743 | 0.752 |
| 2 | mlp | raw | 127 | 0.803 | 0.766 | 0.773 |
| 3 | linear | stats | 127 | 0.803 | 0.789 | 0.784 |
| 4 | linear | stats | 127 | 0.780 | 0.777 | 0.764 |
| 5 | linear | stats | 127 | 0.772 | 0.771 | 0.756 |
| 6 | linear | stats | 127 | 0.780 | 0.777 | 0.764 |
| 7 | mlp | raw | 127 | 0.811 | 0.783 | 0.787 |
| 8 | mlp | raw | 127 | 0.811 | 0.778 | 0.784 |
| 9 | linear | stats | 127 | 0.787 | 0.794 | 0.775 |
| 10 | linear | stats | 127 | 0.803 | 0.800 | 0.788 |
| 11 | mlp | raw | 127 | 0.835 | 0.807 | 0.812 |
| 12 | linear | stats | 127 | 0.772 | 0.782 | 0.760 |
| 13 | linear | raw | 126 | 0.778 | 0.774 | 0.760 |
| 14 | linear | stats | 126 | 0.841 | 0.827 | 0.823 |
| 15 | linear | stats | 126 | 0.802 | 0.804 | 0.787 |
| 16 | linear | stats | 126 | 0.817 | 0.804 | 0.798 |
| 17 | linear | stats | 125 | 0.816 | 0.826 | 0.803 |
| 18 | mlp | stats | 125 | 0.824 | 0.825 | 0.809 |
| 19 | linear | stats | 125 | 0.816 | 0.826 | 0.803 |
| 20 | linear | stats | 125 | 0.800 | 0.807 | 0.786 |
| 21 | linear | stats | 125 | 0.792 | 0.795 | 0.776 |
| 22 | linear | stats | 125 | 0.792 | 0.789 | 0.774 |

## 当前结论

目前数据已经支持一个 first-pass binary early-warning model：

```text
good_contact vs any_gap
```

但现在还不支持可靠的 11 类位置预测，也不适合直接做机器人旋转方向控制。

下一步最有价值的标签不是简单增加 air gap 位置，而是把标签改成更贴近机器人动作：

```text
actionable edge gap
non-actionable center/artifact/tiny gap
good contact
```

这会比纯 11-class air-gap localization 更适合机器人控制。

## 文件结构

```text
scripts/
  curate_manual_grid11_labels.py
  build_surface_patterns.py
  train_surface_pattern_baselines.py
  predict_line_progression.py

results/
  measured_line_progression_best_binary.csv
  model_runs/*/metrics_summary.csv

models/
  linear_stats_by_line/model__binary__measured_first_1_lines__stats.pt
  ...
  linear_stats_by_line/model__binary__measured_first_22_lines__stats.pt
```
