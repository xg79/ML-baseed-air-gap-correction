# 空间高斯过程基线结果

## 核心结论

Gaussian Process（GP）对这个问题有帮助，但它最适合承担的是空间场重建和不确定性估计，而不是直接解决机器人动作或 11 分类问题。

目前最合理的用途是：

```text
稀疏实测扫描线
    -> 连续 air-gap severity 场 + 未扫描区域不确定性
    -> 停止 / 继续扫描 / 请求调整
```

GP 的主要优势是能表示“未扫描区域是否仍然不确定”。它对均值预测准确率的提升并不大。

## 评估方法

- 共 127 个医院扫描：84 个 `good_contact`，43 个 `any_gap`。
- 83 个标签经过人工核查；另外 44 个 pseudo-OK 标签部分来自相同的物理特征，因此不是完全独立的真值。
- 125 个扫描有 22 条实测线，另外两个分别有 16 和 12 条线。
- 在每个完整实测扫描中均匀选择 8 条线。
- 扫完第 `k` 条时，GP 只能读取前 `k` 条已完成的线。
- 其余实测线作为空间重建真值。
- 5 折交叉验证按完整采集日期分组留出。
- 连续回归目标为 `max(-amp_rmse, -phase_rmse)`，没有把旧算法的 `-2` 阈值写入回归目标。

这个评估比“先用完整扫描插值 surface，再从 surface 中提取 8 条线”更严格，因为 GP 输入没有使用未扫描线的信息。

## 主要结果

完成全部 8 条线后：

| 指标 | 结果 |
|---|---:|
| GP 留出实测线 RMSE | 0.221 |
| 普通线性插值 RMSE | 0.225 |
| GP gap recall | 93.0% |
| GP good-contact specificity | 71.4% |
| GP balanced accuracy | 82.2% |
| GP 均值判断的 false-safe | 3 / 43 |

仅看人工标签子集时，8 条线 GP 的 gap recall 是 91.2%，specificity 是 51.0%。这个下降很重要，因为 pseudo-OK 标签来自相同物理特征，使全部样本上的结果更容易，也存在部分循环验证。

GP 均值最好的固定 prefix 出现在第 5 条线：

```text
balanced accuracy: 84.0%
gap recall:         90.7%
specificity:        77.4%
```

这只是固定线数的二分类比较结果，还不能直接作为早停策略。

## 不确定性结果

未经校准的 Gaussian uncertainty 明显过度自信：

```text
名义区间覆盖率: 95%
8 条线后留出点实际覆盖率: 62.8%
```

因此实验增加了一个仅使用训练日期的 conformal-style 校准，用于完整扫描的 95th-percentile severity score。测试折上的 score interval 覆盖率为 93.7%。

从第 1 条线到第 8 条线顺序执行校准后的策略：

```text
成功给出结论:       111 / 127
第 8 条后仍不确定:   16 / 127
平均使用线数:       4.85 / 8
观察到的 false-safe: 0 / 43 gaps
误报需要调整:       24 / 84 good-contact scans
```

`0/43` 只是探索性交叉验证结果，不是安全保证。它的代价是更多误报警和无法确认的样本，仍然需要前瞻性、按 session 留出的独立校准数据。

## 逐线结果

| 已完成线数 | GP RMSE | 线性插值 RMSE | GP balanced accuracy | Gap recall | Specificity | 校准后不确定比例 |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.642 | 0.690 | 0.575 | 0.163 | 0.988 | 0.937 |
| 2 | 0.552 | 0.596 | 0.685 | 0.419 | 0.952 | 0.819 |
| 3 | 0.500 | 0.553 | 0.754 | 0.628 | 0.881 | 0.748 |
| 4 | 0.446 | 0.514 | 0.730 | 0.698 | 0.762 | 0.661 |
| 5 | 0.389 | 0.459 | 0.840 | 0.907 | 0.774 | 0.417 |
| 6 | 0.341 | 0.409 | 0.799 | 0.907 | 0.690 | 0.173 |
| 7 | 0.275 | 0.309 | 0.816 | 0.930 | 0.702 | 0.189 |
| 8 | 0.221 | 0.225 | 0.822 | 0.930 | 0.714 | 0.150 |

## GP 能否输出 11 类

技术上可以，但当前不能把它当作可靠的 11 分类器。

GP 输出的是连续 2D severity 场。可以通过后处理映射为：

1. severity 足够低时输出 `good_contact`；
2. 大面积区域都升高时输出 `global_gap`；
3. 根据 strongest local region 映射到 3x3 的 9 个位置之一。

当前的位置诊断结果是：

| 位置指标 | 所有非 global gap | 仅人工标签 gap |
|---|---:|---:|
| 完整实测物理场精确 3x3 位置 | 61.5% | 60.0% |
| 8 条线 GP 精确 3x3 位置 | 56.4% | 63.3% |
| 8 条线 GP 落在相邻一格以内 | 87.2% | 86.7% |

即使使用完整实测物理场和简单的位置规则，它和当前精确位置标签的一致率也只有约 60%。这不是严格的数学上限，但说明主要瓶颈已经不只是插值。学习型定位器可能改善物理场到标签的映射，不过目前的类别数量无法可靠验证这一点。另外，11 类中有两个类别没有样本，多个类别只有 1 到 4 个样本。

所以目前：

- 11 类结果只能用于探索性可视化；
- 不能直接用于机器人方向控制；
- 相比强制分成 11 个独立类别，连续 peak location 加 credible region 更符合 GP 的形式。

## 推荐的下一步标签

机器人相关标签应该采用分层结构：

```text
contact_state:
  good_contact
  actionable_gap
  non_actionable_gap
  artifact
  uncertain

只在 actionable 时记录 action_direction:
  left
  right
  top
  bottom
  reseat/global
```

scar、干燥、中心小 gap 和天然不平整皮肤都可能产生类似 air gap 的 THz 场，但旋转 probe 不一定能改善。除非标签或调整前后配对数据明确提供这种差异，否则 GP kernel 无法自己推断 actionability。

## 本次发布文件

```text
hospital_airgap/scripts/evaluate_spatial_gp.py
hospital_airgap/results/gp_baseline/gp_prefix_metrics.png
hospital_airgap/results/gp_baseline/prefix_reconstruction_metrics.csv
hospital_airgap/results/gp_baseline/prefix_classification_metrics.csv
hospital_airgap/results/gp_baseline/prefix_uncertainty_policy.csv
hospital_airgap/results/gp_baseline/early_stop_summary.csv
hospital_airgap/results/gp_baseline/full_field_binary_ceiling.csv
hospital_airgap/results/gp_baseline/location_metrics.csv
```

仓库只包含聚合指标，不包含医院原始扫描、照片、逐患者预测结果或日期级 fold 明细。
