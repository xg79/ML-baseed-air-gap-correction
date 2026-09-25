# Outer-In GP 完整场预测

## 一眼结论

这次补上了上一轮缺少的 GP：模型只读取 4 mm outer-in 路径上的观测，然后在
完整 22-line raster 的所有坐标预测 severity。它不需要先用别的方法插值出
surface，**GP posterior 本身就是重建出的 2D surface**。

在主要的 79 个 manual-only 扫描上，局部九宫格位置准确率分别为：direct
path-only `19.2%`、fixed
kernel GP `30.8%`、
outer-observation optimized GP
`38.5%`。GP 相对 direct
的配对 95% 区间分别是
`[-10.7%, +33.3%]`
和
`[+0.0%, +40.0%]`。
二分类准确率没有提高：direct 为 `43.0%`，fixed GP 为 `44.3%`，optimized GP
为 `41.8%`。因此目前 GP 的收益是位置重建，不是可靠地区分 air gap 与
good contact。

在真正隐藏的 full-raster 点上，fixed GP 平均 RMSE 为
`0.210`，optimized GP 为
`0.206`；两者 95% uncertainty interval 的实际
覆盖率分别为 `70.9%` 和
`92.7%`。Kernel optimization 在
`100.0%` 的扫描上成功结束。

## GP 学了什么

- 每个扫描的输入：outer-in 路径选择到的全部真实 `(x, y, severity)`
- 输出位置：完整 22-line 的全部坐标
- Target：`severity = max(-log amplitude RMSE, -log phase RMSE)`
- Air threshold：`severity >= 1.5`，对应 original `-1.5`
- Kernel：anisotropic Matérn-5/2
- Fixed baseline：`lx=ly=0.20`、normalized noise `0.08`
- Optimized GP：只用当前 outer 路径观测最大化 marginal likelihood
- 训练范围：每个扫描单独拟合；这还不是 patient-split 的全局部署 kernel
- 隐藏的 full-raster severity：只用于测试，未参与拟合
- Excised ROI：`0`

优化后参数中位数为 `lx=0.105`、
`ly=0.136`、normalized noise
`0.226`。

## Manual-Only 操作准确度

| 方法 | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 41.8% | 53.1% | 100.0% | 6.1% | 17.7% | 42.3% |
| `outer_in_4mm` | 43.0% | 54.1% | 100.0% | 8.2% | 11.4% | 19.2% |
| `outer_gp_fixed` | 44.3% | 55.1% | 100.0% | 10.2% | 16.5% | 30.8% |
| `outer_gp_optimized` | 41.8% | 51.8% | 93.3% | 10.2% | 19.0% | 38.5% |

## All Valid Labels（次要结果）

这里包含 accepted pseudo label，不是独立人工 truth。

| 方法 | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 48.3% | 62.7% | 100.0% | 25.3% | 31.7% | 51.5% |
| `outer_in_4mm` | 50.8% | 64.5% | 100.0% | 28.9% | 25.0% | 18.2% |
| `outer_gp_fixed` | 53.3% | 66.3% | 100.0% | 32.5% | 34.2% | 42.4% |
| `outer_gp_optimized` | 53.3% | 64.8% | 94.6% | 34.9% | 37.5% | 48.5% |

## 对隐藏完整 Raster 的重建

| GP | Mean RMSE | Mean MAE | Mean R2 | 68% coverage | 95% coverage | Grid agreement | Centroid error 中位数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | 0.210 | 0.137 | 0.747 | 49.7% | 70.9% | 69.9% | 1.15 mm |
| Optimized | 0.206 | 0.134 | 0.761 | 78.2% | 92.7% | 76.7% | 0.80 mm |

## 解释边界

这仍然是 retrospective replay：医院实际走的是 22-line zig-zag，outer-in
观测来自最近真实 waveform 的代理。如果路线附近完全没有证据，GP 无法可靠
猜出一个孤立隐藏 gap。人工标签也是 scan-level class，不是配准的逐像素 mask
或精确 centroid。正式声称机器人准确率和时间收益前，仍需真实采集 outer-in。

## 输出

- `gp_accuracy_overview.png`：汇总准确度与重建结果
- `figures/<date>/<patient>/`：六面板逐扫描图
- `gp_outputs/`：posterior mean/std/probability、观测和 kernel 参数
- `per_scan_gp_results.csv`：逐扫描结果
- `accuracy_summary.csv`：patient-bootstrap 准确率
- `paired_method_differences.csv`：方法间配对差值
- `reconstruction_summary.csv`：隐藏 raster 重建汇总
