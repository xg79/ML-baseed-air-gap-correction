# 连续 Stage 路线实验结果

> **更新说明：** 本文件保留较早的 GP-only 四路线分析。包含 direct baseline、
> 连续 hybrid、病人 bootstrap、paired contrast 和 Pareto 前沿的当前结果见
> [最新中英文路线报告](../route_tradeoff/ROUTE_TRADEOFF_RESULTS_ZH.md)。

## 实验问题

这次不再把“使用了多少条扫描线”直接当作节省时间，而是计算 stage
沿连续路线实际移动的毫米数。实验比较：

```text
zigzag_12       12-pass 连续蛇形，全覆盖基线
zigzag_8        8-pass 连续蛇形，约 3 mm 间距的激进方案
spiral_overlap  外圈优先向内的矩形螺旋，约 1.9 mm 圈距
spiral_3mm      外圈优先向内的矩形螺旋，3 mm 圈距
```

只使用 127 个 `control/ROI` 扫描，`excised=0`。

医院并没有真实采集螺旋路线。因此这里先用完整的约 1 mm 间距 hospital
raster 构成回放表面，再模拟传感器沿连续路线移动。3 mm spot size 用于计算
路线周围的物理覆盖范围。每累计约 50 mm stage 距离，重新计算 GP map、
质心和方向。

这是一项路线筛选实验，不是独立的临床验证。

## 路线几何

医院原始 raster 的平均 stage 路径约为 `490 mm`。

| 路线 | 平均长度 | 原始 raster 比例 | 平均间距 | 3 mm spot 覆盖 |
|---|---:|---:|---:|---:|
| `zigzag_12` | 285.4 mm | 58.4% | 1.93 mm | 100% |
| `spiral_overlap` | 287.1 mm | 58.8% | 1.93 mm | 100% |
| `zigzag_8` | 197.3 mm | 40.4% | 3.03 mm | 97.7% |
| `spiral_3mm` | 200.9 mm | 41.0% | 3.00 mm | 98.8% |

12-pass zig-zag 和 overlap spiral 的完整路径几乎一样长。螺旋并不能在保持
相同 overlap 和 100% 覆盖时显著缩短完整路线。

3 mm 圈距的矩形螺旋不能实现严格的 100% 覆盖，因为内角之间会留下对角
空隙；最差扫描中，未覆盖点到路线的最大距离为 2.11 mm，超过 1.5 mm
spot 半径。

## 相同 200 mm 距离

外圈优先路线的主要价值出现在扫描过程，而不是完整路线长度。

| 路线 | 已覆盖面积 | GP RMSE | 质心误差 | 方向一致率 | 漏掉方向动作 |
|---|---:|---:|---:|---:|---:|
| `spiral_overlap` | 73.8% | 0.253 | 1.54 mm | 85.8% | 8.3% |
| `zigzag_12` | 72.5% | 0.277 | 1.83 mm | 81.1% | 16.7% |

在相同 stage 距离下，外圈优先螺旋更早得到完整 reference 的近似方向。这与
“可通过 probe tilt 修正的 gap 更常出现在边缘”的物理预期一致，但仍需要
真实螺旋采集确认。

## 完整路线

| 路线 | 长度 | 覆盖 | GP RMSE | 质心误差 | 方向一致率 |
|---|---:|---:|---:|---:|---:|
| `spiral_overlap` | 287.1 mm | 100% | 0.166 | 0.90 mm | 89.0% |
| `zigzag_12` | 285.4 mm | 100% | 0.164 | 1.02 mm | 84.3% |
| `zigzag_8` | 197.3 mm | 97.7% | 0.191 | 1.25 mm | 83.5% |
| `spiral_3mm` | 200.9 mm | 98.8% | 0.193 | 1.38 mm | 78.7% |

GP 仍然没有稳定胜过简单方法。例如在完整 `spiral_overlap` 上：

```text
GP RMSE / direction:       0.166 / 89.0%
RBF RMSE / direction:      0.165 / 88.2%
Nearest RMSE / direction:  0.208 / 92.9%
```

因此目前更强的信号是“路线顺序可能有用”，而不是“必须使用 GP”。

## 保守的提前正向停止

测试策略不会提前宣布 `good_contact`。只有满足下面条件才提前停止并建议
调整：

```text
连续两个 checkpoint 给出相同动作方向
路线上的真实回放观测超过 severity threshold
最大 GP gap probability >= 0.95
```

| 路线 | 平均停止距离 | 提前停止率 | action 中正确提前 | action 中错误提前 | no-action 中错误提前 |
|---|---:|---:|---:|---:|---:|
| `spiral_overlap` | 218.3 mm | 58.3% | 76.2% | 7.1% | 9.3% |
| `zigzag_12` | 212.1 mm | 58.3% | 70.2% | 13.1% | 9.3% |
| `spiral_3mm` | 178.8 mm | 47.2% | 61.9% | 7.1% | 4.7% |
| `zigzag_8` | 166.4 mm | 47.2% | 59.5% | 9.5% | 4.7% |

对于 full-coverage 路线，平均距离可减少约 24% 至 26%。外圈优先螺旋的
正确提前动作更多、错误方向更少，但 `9.3%` no-action 错误调整仍不可接受。

策略敏感性分析进一步要求连续 3 个 checkpoint 稳定，并至少移动 100 mm：

```text
spiral_overlap: 平均 254.3 mm，错误提前方向 1.2%，no-action 错误 7.0%
zigzag_12:      平均 252.3 mm，错误提前方向 0.0%，no-action 错误 7.0%
```

更严格的策略将路径节省降低到约 11%，同时外圈优先优势基本消失，而且仍未
解决 no-action 错误。这说明目前的限制主要来自 action target 和皮肤混杂，
不是简单调整 GP confidence threshold 就能解决。

这些 `no-action` 只是完整 THz severity field 的
`good_contact/unclear_center`，还不是人工确认的不可调整皮肤情况。ROI 中
scar、dryness、凸起和局部曲率仍会触发错误动作。

## 结论

1. 12-pass zig-zag 已经是合理的全覆盖基线，不需要 GP 才能形成完整 map。
2. 同等全覆盖要求下，回字形路线不会明显缩短完整 stage 距离。
3. 外圈优先路线在前 200 mm 内更早获得正确的 gap 方向，值得做真实实验。
4. 3 mm 间距的激进路线更短，但不能保证严格覆盖，不适合直接宣布
   `good_contact`。
5. GP 的潜在价值是支持“是否已有足够证据提前做正向调整”，不是替代物理
   覆盖。
6. 当前停止策略的错误调整率仍过高，不能接入机器人。

下一项真实实验应在同一 phantom 或皮肤状态下，随机交替采集
`zigzag_12` 和 `spiral_overlap`，保存真实 stage 时间，并人工标注
`correctable_by_tilt / non_correctable / good_contact`。主要终点应为正确
调整方向、错误调整率和相对 12-pass zig-zag 的 stage 时间，而不是完整
24-line map 的 RMSE。
