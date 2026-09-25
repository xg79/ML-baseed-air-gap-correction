# Original Client：完整 22 线与 4 mm Outer-In 对比

## 一眼结论

无 surface 的 4 mm outer-in 回放把平均几何移动距离从
`494.4 mm` 降到
`163.0 mm`，理论减少
`67.0%`；但在 3 mm spot 下平均只覆盖 `77.7%`。
在主要的 manual-only 数据上，binary accuracy 只变化
`+1.3%`，而局部 air-gap 的 3x3 位置准确率从
`42.3%` 降到
`19.2%`。因此，如果机器人需要
可靠的修正点，目前结果不支持用 4 mm outer-in 直接替代完整 22 条线。

Patient-level 配对 bootstrap 中，binary accuracy 变化的 95% 区间为
`[+0.0%, +3.9%]`，
局部位置准确率变化区间为
`[-41.7%, -8.0%]`。
前者不能证明稳定改善，后者在整个区间内都低于零。

更主要的问题其实是 original rule 本身：两条路线对人工 gap 的 recall 都是
`100%`，但 good-contact specificity 只有
`6.1%`（22 线）和
`8.2%`（outer-in）。因为原算法只要存在一个
air-like 点就可能输出 centroid，所以会产生大量错误触发。

## Outer-In 是否需要先重建 2D Surface？

真实采集时**不需要**。Original client 对每个实际测得的 waveform 独立分类，
然后只对测得的 air-like 点聚类；因此 stage 真正按 outer-in 行走时，可以边扫
边处理原始波形，不需要 GP 或完整 surface。

但医院历史数据并没有实际采集 outer-in 波形。这里没有插值 surface，而是把
4 mm 规划路线按真实采样间距离散化，再匹配到 22-line raster 中最近的真实
测量点，并且只接受距离小于 1.5 mm spot 半径的匹配。平均匹配距离为
`0.250 mm`，最差为
`1.457 mm`。这比先插值更少引入模型假设，
但仍然只是 retrospective route replay，不能当作真实 outer-in 临床验证。
全部 `71363` 个规划采样中，只有
`9` 个
（`0.013%`）超出匹配半径，分布在
`2` 个扫描里。

## 数据筛选

- 输入 full control/ROI maps：`140`
- 去重后的独立 22-line acquisition：`133`
- 删除完全重复 acquisition：`5`
- 排除非 22-line scan：`2`
- 排除没有扫描 waveform 的 point-only 文件：`11`
- 主要 manual-only 子集：`79`
- 次要 all-valid-label 子集：`120`
- Excised ROI：`0`

所有点都沿用 original client 的 `-1.5` 阈值和上一项实验中的 T076 calibration
公共 reference。

## Manual-Only 准确度

| 路线 | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 79 | 41.8% | 53.1% | 100.0% | 6.1% | 17.7% | 42.3% |
| `outer_in_4mm` | 79 | 43.0% | 54.1% | 100.0% | 8.2% | 11.4% | 19.2% |

完整 22-line 的 TP/TN/FP/FN 为
`30/3/`
`46/0`；outer-in 为
`30/4/`
`45/0`。

## All Valid Labels（次要结果）

这里包含 accepted pseudo label，并不是独立人工 ground truth。

| 路线 | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 120 | 48.3% | 62.7% | 100.0% | 25.3% | 31.7% | 51.5% |
| `outer_in_4mm` | 120 | 50.8% | 64.5% | 100.0% | 28.9% | 25.0% | 18.2% |

## 路线保真度

- Outer-in 平均距离是完整 22-line 的 `33.0%`
- 3 mm spot 平均覆盖率：`77.7%`
- 实际选中的 waveform 比例：`14.7%`
- 超出 1.5 mm 匹配半径的规划采样：`9/71363`
- 完整 raster 中距离 outer 路线最远的点：`2.87 mm`
- 与完整 22-line 的 binary 输出一致率：`97.7%`
- centroid 所在 3x3 格完全一致率：`54.1%`
- centroid 位移中位数：`3.89 mm`
- centroid 位移第 95 百分位：`11.38 mm`

也就是说，outer-in 往往保留了 original client 过于敏感的“有 gap”触发，
但没有可靠保留机器人需要的位置。

## Accuracy 的定义

- Binary truth：人工/accepted label 是 `good_contact` 还是任意 gap。
- Predicted gap：保持 original client 不变，只要返回 centroid 就算 gap。
- Exact 11-class：good、global 或九宫格位置必须完全一致。
- 局部 gap 位置：在非 global 人工 gap 中，预测 centroid 必须落入正确九宫格。
- Original client 本身不能输出 `global_gap`，所以 global 只参与 binary recall，
  在 exact 11-class 中算错误。
- `accuracy_summary.csv` 中的区间是 patient-level bootstrap 95% CI。

人工标签只是 scan-level label，不是配准后的逐像素 mask 或精确 centroid。
距离减少是几何估算，不是实际 stage wall-clock time。

## 输出

- `route_accuracy_overview.png`：汇总图
- `figures/<date>/<patient>/`：每个扫描的 full 与 outer-in 对照
- `route_replays/`：规划路线、真实点索引和两个 centroid
- `per_scan_results.csv`：逐扫描结果
- `accuracy_summary.csv`：准确率和 bootstrap 区间
- `paired_accuracy_difference.csv`：outer 减 full 的配对差值
- `route_geometry_summary.csv`：距离、覆盖率和路线保真度
- `excluded_records.csv`：point-only、非 22-line 和重复文件
