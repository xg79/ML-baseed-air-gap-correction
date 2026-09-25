# 单方向扫描批次准备结果

## 一眼看结论

- 本轮没有训练或调参 GP kernel，只完成数据质检与训练输入准备。
- 本批预期 air gap 方向是 THz `+x`（右为 `+X`，上为 `+Y`）。
- 使用的 bag topic 是 `/cartesian_wrench_tool_biased`。
- 控制器记录的接触状态与连续 1 N 规则一致：确认时间减去记录状态的中位数为
  `-9.0 ms`，最大绝对误差
  `15.5 ms`。
- 首次触碰由小幅、持续的 Fz 偏离定位，平均比 1 N 接触状态更早；XY 方向只取
  首触后 `0.02-0.15 s` 相对局部接触前基线的变化，避免机器人慢漂移或 PID
  后续过冲污染方向。
- 最高两个可用非零角度与预期方向的平均余弦一致度，在 force-Y 翻转时为
  `+0.857`，不翻转时为 `+0.857`。
  因此下一轮应保留 Y 翻转，但最终仍需四个真实方向做标定。
- 按当前 live 质量门控，可启用 prior 的角度为 `[0, 2, 4, 6, 10, 12, 14, 16]`，被拒绝的角度为
  `[8, 18, 20]`。方向符号正确并不等于 prior 足够稳定，仍需同时通过 XY SNR
  和方向集中度。
- 离线拟合 force mean 时，再利用已知实验标签做物理方向门控，可用角度为
  `[10, 12, 14, 16]`；这个标签门控不会进入实机 client。
- 未来双 GP 只使用 outer-in 路线观测：完整预测域
  `(-11.0, 11.0, -11.0, 11.0)`，实际路线域
  `(-7.0, 7.0, -7.0, 7.0)`，pitch `4 mm`，
  共 `161` 个 `0.5 mm` 间隔点，路线长
  `80.0 mm`。最外圈不参与采样。

## 输出

- `../full_surfaces/`：每组 amplitude、phase 和 original-client mask 的 2D surface。
- `force_contact_comparison.csv/json`：接触时序、force 方向、坐标检查结果。
- `force_figures/`：每个角度的 force/contact/surface 诊断图。
- `route_only_inputs/`：仅含 inset 路线上的 amplitude、phase、stage/THz 坐标、
  累积距离和相对 force profile；这些不是训练好的模型。
- 本轮不导出 severity feature，也不使用 severity 训练 GP。

## 后续训练方式

对每个 surface 只抽取同一条 inset outer-in 路线，分别拟合 amplitude GP 和
phase GP。若使用 force mean prior，应对
`feature - force_mean` residual 调 covariance 参数，不能在完整 2D grid 或
severity map 上训练。
