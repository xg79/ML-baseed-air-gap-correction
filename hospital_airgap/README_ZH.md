# 医院 THz Air-Gap 固定 8 条 Zigzag Pattern 实验

这个目录记录医院测量数据上的新版实验：人工核查标签、2D surface 插值、固定 8 条 zig-zag pattern，以及每扫完一条 pattern line 后做一次二分类预测。

这个仓库里**不包含**医院原始 `.npz`、实拍照片、endoscope 图片、完整 surface tensor。

## 空间 GP 后续实验

目前已经在相同的 127 个扫描上完成了一个避免未来信息泄漏的空间 Gaussian Process 基线。GP 只能读取已经完成的实测线，预测剩余实测线，并且按完整采集日期进行留出评估。

8 条线后的主要结果：

```text
GP 留出实测线 RMSE:       0.221
普通线性插值 RMSE:        0.225
gap recall:               93.0%
specificity:              71.4%
balanced accuracy:        82.2%
```

GP 最主要的价值是连续 surface 重建和基于 uncertainty 决定是否继续扫描。目前所有非 global gap 的精确 3x3 位置准确率只有 56.4%，所以 11 类输出只能作为探索结果，还不能用于机器人方向控制。

完整中英文总结：

- [Spatial GP baseline (English)](results/GP_SPATIAL_BASELINE_EN.md)
- [空间 GP 基线（中文）](results/GP_SPATIAL_BASELINE_ZH.md)

## 修正后的目标

正确的流程应该是：

1. 用完整医院 THz scan 回归/插值得到 2D feature surface。
2. 在这个 surface 上定义固定 8 条 zig-zag 扫描 pattern。
3. 提取第 1 条、第 2 条、...、第 8 条后的 prefix 输入。
4. 每扫完一条 pattern line 后预测：

```text
good_contact
any_gap
```

这和原始医院 scan 自带的 22 条 measured line 不是一回事。之前我做的 22-line measured progression 是一个诊断实验，不是你原本想要的 fixed 8-line surface pattern。

## 人工标注里的关键判断

人工核查时发现，很多 THz 特征看起来像 air gap，但不一定能通过旋转 probe 修正：

- scar 或皮肤病灶
- 皮肤干燥或局部形态异常
- 肉眼可见但尺度很小的 gap
- 皮肤接触面天然不平
- 区域内部/中心低接触区域，而不是边缘 air gap

所以这版训练里：

- `good_contact_scar` 被归为 `good_contact`
- 同时保留 `manual_artifact_type=scar`
- 你人工标成 `good_contact` 的 tiny / non-actionable gap 继续作为 `good_contact`
- `excised_ROI` 不进入训练

这个处理是有意的：如果某些情况不能通过旋转 probe 修正，机器人策略就不应该把它当成“需要旋转修正”的 air gap。

## 固定 8 条 Pattern

生成的输入 key：

```text
pattern_zigzag8_first_1_lines
pattern_zigzag8_first_2_lines
...
pattern_zigzag8_first_8_lines
```

这些输入都是从插值后的 2D surface 上，用同一个固定 8 条 zig-zag 几何 pattern 抽取出来的。真正部署时，机器人应该扫描同样的固定 pattern，并在每条线结束后评估一次。

逐线推理脚本：

```bash
python3 hospital_airgap/scripts/predict_line_progression.py \
  path/to/sample_surface_patterns.npz \
  --model-dir hospital_airgap/models/zigzag8_linear_stats_by_line
```

## 结果

评估方式是 5-fold grouped cross-validation，并按 date/patient 分组，避免同一个病人的 ROI/control 同时出现在训练和测试里。

最佳结果：

```text
prefix line count: 6 / 8
model: linear
features: stats
samples: 127
accuracy: 0.826772
balanced accuracy: 0.817968
macro F1: 0.810705
```

Confusion matrix：

```text
good_contact: 71 correct, 13 predicted as any_gap
any_gap: 34 correct, 9 predicted as good_contact
```

逐线结果：

| 已扫线数 | 最佳模型 | 特征 | 样本数 | Accuracy | Balanced accuracy | Macro F1 |
|---:|---|---|---:|---:|---:|---:|
| 1 | mlp | raw | 127 | 0.795 | 0.754 | 0.763 |
| 2 | linear | stats | 127 | 0.756 | 0.759 | 0.741 |
| 3 | linear | stats | 127 | 0.803 | 0.794 | 0.786 |
| 4 | linear | stats | 127 | 0.787 | 0.788 | 0.773 |
| 5 | mlp | stats | 127 | 0.811 | 0.795 | 0.791 |
| 6 | linear | stats | 127 | 0.827 | 0.818 | 0.811 |
| 7 | mlp | stats | 127 | 0.803 | 0.800 | 0.788 |
| 8 | linear | stats | 127 | 0.803 | 0.794 | 0.786 |

完整指标：

```text
hospital_airgap/results/surface_zigzag8_progression_best_binary.csv
hospital_airgap/results/model_runs/surface_zigzag8_progression_linear_binary/metrics_summary.csv
hospital_airgap/results/model_runs/surface_zigzag8_progression_mlp_binary/metrics_summary.csv
```

## 当前结论

目前数据支持一个 first-pass binary early-warning model：

```text
good_contact vs any_gap
```

但现在还不支持可靠的 11 类位置预测，也不适合直接做机器人旋转方向控制。

下一步最有价值的标签目标应该更接近机器人动作：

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
  evaluate_spatial_gp.py

results/
  surface_zigzag8_progression_best_binary.csv
  model_runs/*/metrics_summary.csv

models/
  zigzag8_linear_stats_by_line/model__binary__pattern_zigzag8_first_1_lines__stats.pt
  ...
  zigzag8_linear_stats_by_line/model__binary__pattern_zigzag8_first_8_lines__stats.pt
```
