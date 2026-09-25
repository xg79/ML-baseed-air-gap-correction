# Predictive-Loss v3 代表性回放

## 一眼结论

这里用最新的 amplitude/phase predictive-loss kernel 回放了 5 个已见扫描。每次 GP
只输入当前已经走过的 outer-in 路线 prefix，并在 `20/40/60/80 mm` 更新；完整 dense
surface 只作为 retrospective original-client reference，完全没有真正提前停止。

三个明显的方向性 gap 在路线末端基本可以重建；小面积 `+Y 4 deg` 和困难的
`-X 8 deg` 则清楚展示了汇总实验已经发现的失败模式：连续 amplitude/phase RMSE
可以改善，但平滑后的数值可能跨不过固定 `-1.5` threshold，从而漏掉小 gap。由于这
5 组数据都参与过 kernel tuning，所以这里只是诊断，不是独立验证。

## 80 mm 最终结果

| case | 方向 | 角度 | force prior | mask F1 | centroid offset (mm) | 已覆盖区域不确定度 | client 输出 |
|---|---|---:|---|---:|---:|---:|---|
| small_gap_boundary_pos_y_04deg | +Y | 4 | active | 0.000 | n/a | 3.0% | good |
| strong_gap_pos_y_18deg | +Y | 18 | active | 0.920 | 0.65 | 28.2% | gap |
| strong_gap_neg_y_14deg | -Y | 14 | active | 0.898 | 0.88 | 30.2% | gap |
| moderate_gap_pos_x_10deg | +X | 10 | active | 0.912 | 0.47 | 61.5% | gap |
| challenging_gap_neg_x_08deg | -X | 8 | fallback | 0.000 | n/a | 56.4% | good |

## 每张图怎么看

- 第 1 列是完整 dense reference 和 original-client mask。
- 第 2-5 列依次是同一条连续 outer-in 路线走到 `20/40/60/80 mm` 时的 GP。
- Amplitude/phase 图中，白色虚线是 dense reference 的 `-1.5` 边界，红线是 GP mean
  的边界。
- 决策图中蓝色表示确定 good，橙色表示确定 air，黑色表示两个 GP 根据
  `mean +/- beta*latent_std` 仍然不能确定。
- 青色 `+` 是 dense-reference centroid；只有当前 client gate 确认 gap 时才画红色
  `x`，否则标题显示 `Client=good`。
- `covered U` 只计算当前路线 1.5 mm spot footprint 内的不确定比例，只用于监控，
  不会在这次回放中停止扫描。

## 输出

- `figures/*_replay.png`：每个代表扫描一张四阶段分析图。
- `figures/representative_replay_summary.png`：F1、centroid offset 和已覆盖区域
  uncertainty 随路程变化。
- `tables/representative_replay_metrics.csv`：每个案例、每个 checkpoint 的数值。
