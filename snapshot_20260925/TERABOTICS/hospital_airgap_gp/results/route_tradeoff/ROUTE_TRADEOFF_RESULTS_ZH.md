# 医院路线时间与准确度权衡

## 一眼看到结论

- 本次回放包括 64 个病人的 127 个 `control/ROI` 扫描，`excised=0`，
  运行错误为 0。
- 新增 direct baseline，只根据路线已经经过的 THz 严重度测量点判断方向，
  不生成也不读取二维 map。
- 新增连续混合路线：先扫外圈，再无跳跃进入内部 zigzag。它以平均
  `258.0 mm` 达到名义 3 mm spot 全覆盖，比 12 条 zigzag 的 `285.4 mm`
  短约 `9.6%`。
- 在 200 mm 时，回形路线 GP 的 balanced operational accuracy 最高，
  为 `0.882`；但在 12 条 zigzag 上 direct 为 `0.858`，反而高于 GP 的
  `0.835`。置信区间明显重叠，不能得出某个路线或模型普遍最好。
- 严格的回形 GP positive-stop policy 平均在 `255.4 mm` 做决定，节省
  `31.7 mm`，约为完整路线的 `11.0%`，balanced accuracy 点估计与完整
  回形路线相同，都是 `0.906`。这仍是伪参考下的回顾性结果，不是机器人
  控制准确率。
- 空间相关性在 3 mm spot 范围内较强，到 `7-10 mm` 已接近 0。GP 可以做
  局部插值，但不能凭远处测量点猜出任意位置的孤立 air gap。

当前可以支持论文中的“时间与准确度 trade-off”分析和下一步实验设计，但
还不能把现有 policy 接到机器人上。

## 数据范围和参考答案

每条路线都从对应完整医院 raster 插值得到的 surface 上回放。医院数据没有
真实采集 spiral 和 hybrid 路线，因此这不是 prospective 路线验证。

```text
127 scans, 64 patients
control: 64
ROI:     63
excised: 0
```

完整 `combined_severity` 场使用固定阈值 `2.0` 转换成方向参考，其中有 84
个 reference-action 和 43 个 reference-no-action 扫描：

```text
action:    left, right, top, bottom, global
no action: good_contact, unclear_center
```

这是定义一致的算法伪参考，但不是人工可视 mask、是否可通过旋转修正的标签，
也不是机器人动作成功的结果。

## 比较的方法

### Direct measured-point baseline

医院 direct 方法只使用连续路线已经实际经过的严重度值，计算：

- 超过固定严重度阈值的已测点；
- 已测点的严重度加权中心；
- 根据这个中心得到的方向；
- 用于确认停止的 top-five mean severity。

它不重建完整二维场，也没有 posterior uncertainty。它的 gap fraction 是
路径测量点中的比例，不是重建后的面积比例。

### Gaussian Process

GP 从同一路线 prefix 中最多使用 192 个点，通过当前 Matérn-5/2 covariance
重建完整严重度场，再从场中得到方向。因此这项比较真正测试的是：相比传感器
已经测到的直接证据，空间推断是否提供额外收益。

### 连续路线

| 路线 | 平均完整距离 | 平均 pitch | 名义 3 mm spot 覆盖 | 设计 |
|---|---:|---:|---:|---|
| `zigzag_12` | 285.4 mm | 1.93 mm | 100.0% | 全覆盖 baseline |
| `spiral_overlap` | 287.1 mm | 1.93 mm | 100.0% | 外圈向内，相同 overlap |
| `hybrid_perimeter_zigzag` | 258.0 mm | 2.66 mm | 100.0% | 外圈后进入内部 zigzag |
| `zigzag_8` | 197.3 mm | 3.03 mm | 97.7% | 激进路线 |
| `spiral_3mm` | 200.9 mm | 3.00 mm | 98.8% | 激进外圈向内路线 |

hybrid 更短是因为内部 pitch 可以接近 3 mm spot 直径，它没有保留主要路线
中更密集的 1.93 mm overlap。

## Accuracy 如何定义

只看 overall direction agreement 会被类别比例影响，所以主要汇总值定义为：

```text
balanced operational accuracy = mean(
    reference-action 中的精确动作方向正确率,
    reference-no-action 中的 no-action specificity
)
```

两个组成部分、action-detection sensitivity、错误动作率和错误方向率仍然分别
保留。95% 置信区间使用 2,000 次 bootstrap，并以病人为重采样单位，因此同一
病人的 control 和 ROI 不会被拆开。

## 固定 200 mm 比较

| 路线 | 方法 | 精确动作方向 | No-action specificity | Balanced accuracy (95% CI) | Overall exact | Field RMSE |
|---|---|---:|---:|---:|---:|---:|
| Spiral overlap | GP | 85.7% | 90.7% | **88.2% (82.4-93.1%)** | 85.8% | 0.253 |
| Zigzag 12 | Direct | 81.0% | 90.7% | **85.8% (79.1-91.7%)** | 83.5% | 不适用 |
| Hybrid | Direct | 76.8% | 90.7% | 83.8% (77.0-90.0%) | 80.0% | 不适用 |
| Zigzag 12 | GP | 78.6% | 88.4% | 83.5% (76.8-90.5%) | 81.1% | 0.277 |
| Hybrid | GP | 75.6% | 90.7% | 83.2% (76.8-89.4%) | 79.2% | **0.230** |
| Spiral overlap | Direct | 76.2% | 88.4% | 82.3% (75.6-88.5%) | 78.7% | 不适用 |

两个 hybrid 的完整路线在 200 mm 前已经结束，因此 hybrid 的 200 mm 行包含
125 个扫描，其余行包含 127 个扫描。

GP 在此 checkpoint 改善了 spiral 的方向判断，却让 zigzag 的判断比 direct
更差。Hybrid GP 的 field RMSE 最低，但动作判断不是最好。场重建和机器人
动作准确度是两个不同目标。

以同一个病人为单位进行 paired bootstrap 后，结论更清楚：

- 在同一 spiral 路线的 200 mm 位置，GP 比 direct 的 balanced accuracy
  高 `5.9` 个百分点，95% CI 为 `0.5 到 11.7`；
- spiral GP 比 zigzag GP 高 `4.7` 个百分点，但 CI 包含 0，为
  `-1.5 到 10.9`；
- 在完整 zigzag 上，GP 的精确动作方向比 direct 低 `10.7` 个百分点，
  95% CI 为 `-20.6 到 -1.3`。

这些是没有进行多重比较校正的探索性 contrast。第一项支持 GP 在特定路线和
距离下有收益，但不支持“GP 普遍更好”。

## 完整路线比较

| 路线 | 方法 | 距离 | 精确动作方向 | No-action specificity | Balanced accuracy (95% CI) |
|---|---|---:|---:|---:|---:|
| Zigzag 12 | Direct | 285.4 mm | 91.7% | 93.0% | **92.3% (86.8-97.1%)** |
| Spiral overlap | Direct | 287.1 mm | 88.1% | 93.0% | 90.6% (84.8-95.8%) |
| Spiral overlap | GP | 287.1 mm | 88.1% | 93.0% | 90.6% (84.8-95.8%) |
| Zigzag 12 | GP | 285.4 mm | 81.0% | 95.3% | 88.2% (82.5-93.4%) |
| Hybrid | Direct | 258.0 mm | 82.1% | 93.0% | 87.6% (81.3-93.0%) |
| Hybrid | GP | 258.0 mm | 82.1% | 90.7% | 86.4% (80.6-92.0%) |

在当前伪参考下，完整 direct zigzag 最强。最佳最终方向结果并不需要 GP。

## Positive-Only 提前停止

所有 policy 都不允许提前宣布 good contact，只能在方向稳定且已测严重度足够
高时提前报告阳性动作。GP 还要求较高 posterior gap probability；direct
要求至少五个 gap-like 点并满足 top-five severity 阈值。

### Balanced policy

该规则要求至少 50 mm 后连续两个 checkpoint 方向相同。

| 路线 | 方法 | 平均选择距离 | 平均节省 | Balanced accuracy | Action 中正确提前 | Action 中错误提前 | No-action 中错误提前 |
|---|---|---:|---:|---:|---:|---:|---:|
| Zigzag 12 | Direct | **201.6 mm** | 83.8 mm | 84.0% | 72.6% | 20.2% | 9.3% |
| Zigzag 12 | GP | 212.1 mm | 73.3 mm | 82.3% | 70.2% | 13.1% | 9.3% |
| Spiral overlap | Direct | 217.1 mm | 70.0 mm | 83.5% | 75.0% | 10.7% | 14.0% |
| Spiral overlap | GP | 218.3 mm | 68.8 mm | **87.6%** | 76.2% | 7.1% | 9.3% |
| Hybrid | Direct | 208.7 mm | 49.3 mm | 82.3% | 70.2% | 13.1% | 9.3% |
| Hybrid | GP | 208.6 mm | 49.4 mm | 83.5% | 67.9% | 8.3% | 9.3% |

Direct zigzag 虽然距离最短，但在伪参考 action 样本中有 20.2% 的错误提前
方向。任何节省时间的结果都必须同时报告对应的错误代价。

### Strict policy

该规则要求至少 100 mm 后连续三个 checkpoint 方向相同。

| 路线 | 方法 | 平均选择距离 | 平均节省 | Balanced accuracy | Action 中正确提前 | Action 中错误提前 | No-action 中错误提前 |
|---|---|---:|---:|---:|---:|---:|---:|
| Zigzag 12 | Direct | 263.0 mm | 22.3 mm | **90.6%** | 44.0% | 6.0% | 7.0% |
| Zigzag 12 | GP | 254.0 mm | 31.3 mm | 86.4% | 63.1% | 0.0% | 7.0% |
| Spiral overlap | Direct | 266.0 mm | 21.0 mm | 89.4% | 41.7% | 6.0% | 2.3% |
| Spiral overlap | GP | **255.4 mm** | **31.7 mm** | **90.6%** | 63.1% | 1.2% | 4.7% |
| Hybrid | Direct | 248.8 mm | 9.2 mm | 87.6% | 36.9% | 2.4% | 2.3% |
| Hybrid | GP | 237.8 mm | 20.2 mm | 87.0% | 60.7% | 1.2% | 4.7% |

严格 spiral GP 是目前最明确的 GP 使用案例：balanced accuracy 点估计与完整
spiral 相同，同时节省约 11% 路线距离。但是患者 bootstrap 区间仍然较宽，
为 `84.9-95.3%`；错误提前动作不为 0；target 也不是真实临床 ground truth。

与同一 spiral 的严格 direct policy 相比，严格 GP 平均提前 `10.7 mm`
做决定，paired 95% CI 为提前 `4.9-16.3 mm`；balanced accuracy 差值为
`+1.2` 个百分点，但 CI 包含 0，为 `-4.8 到 6.7`。这说明在一个固定 policy
下存在较小的距离收益，不能证明真实准确度已经提高。

## Pareto 结果

完整 cohort 的 checkpoint Pareto 前沿包括早期激进 zigzag、150/250/full
距离的 direct zigzag、200 mm 的 GP spiral，以及完整激进 zigzag。没有一个
hybrid checkpoint 位于当前全局前沿。

这不意味着 hybrid 不值得测试。它仍是一条实际连续、外圈优先并达到名义
spot 全覆盖的路线，而且尚未进行真实 stage 采集。这里只能说明当前回放不支持
“hybrid 已经更优”的结论。

## GP 为什么可以用在新扫描上

GP 不会把以前病人的 air-gap 位置传递给新病人。它传递的只是局部平滑性
假设，然后使用新扫描自身已经测到的点更新 posterior。

新的经验分析对每个 scan 随机抽取 100,000 对点，并以病人为单位 bootstrap：

| 点间距离 | 严重度相关系数 | 95% CI |
|---|---:|---:|
| 0-0.75 mm | 0.903 | 0.884-0.919 |
| 0.75-1.5 mm | 0.801 | 0.778-0.819 |
| 1.5-2.5 mm | 0.655 | 0.625-0.681 |
| 2.5-3.5 mm | 0.499 | 0.466-0.530 |
| 3.5-5 mm | 0.354 | 0.323-0.384 |
| 5-7 mm | 0.193 | 0.164-0.223 |
| 7-10 mm | 0.044 | 0.025-0.064 |

相关性在约 4 mm 降到接近 `1/e`，与局部 covariance scale 和约 3 mm 的
sensor spot 相符。10 mm 以上在 scan 内标准化后出现负相关，主要来自有限
扫描范围和全局去均值，不能解释为有用的负物理关联。

如果孤立 gap 与所有已扫描点距离都很远，GP 没有可靠局部证据，仍可能把它
平滑掉。路线必须先让传感器接近 gap。

## 复现实验

```bash
PYTHON=/home/xg/miniforge3/envs/thz_lstm/bin/python3

OPENBLAS_NUM_THREADS=4 \
  $PYTHON hospital_airgap_gp/scripts/run_route_experiment.py

$PYTHON hospital_airgap_gp/scripts/analyze_route_tradeoff.py

$PYTHON hospital_airgap_gp/scripts/analyze_spatial_correlation.py

$PYTHON -m unittest discover -s hospital_airgap_gp/tests -v
```

公开表格和图片只包含聚合结果。逐扫描路线表、病人关联 severity array、照片
和医院原始数据都不会提交到公开仓库。

## 下一步实验

Prospective 采集流程和可直接使用的 schema：

- [Next-week data collection plan](../../NEXT_WEEK_DATA_COLLECTION_PLAN.md)
- [下周数据采集计划](../../NEXT_WEEK_DATA_COLLECTION_PLAN_ZH.md)
- [CSV/JSON templates](../../data_collection_templates/README.md)

下一步最关键的 label 不只是 air-gap 位置，而是物理接触状态、是否可修正、
目标动作以及动作后的真实改善结果。
