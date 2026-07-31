# 下周数据采集计划

## 一分钟结论

目前的回顾性分析可以比较连续路线，也可以在相同已扫描距离下比较
GP 与直接观测方法，但它还不能证明结果已经达到机器人可操作的准确度。
当前参考答案来自完整扫描的规则型 THz 严重度场，不是独立验证过的正确
机器人动作。

下周建议明确采集两套相互独立的数据：

1. **固定接触状态的路线比较：** 在一次实验中不调整探头，比较
   `zigzag_12`、相同间距的外圈向内回形路线，以及外圈优先加内部蛇形的
   混合路线。
2. **闭环动作验证：** 在另外重新建立的实验中，检验提前给出的方向是否
   真能在机器人动作后改善接触。

必须把 air gap 的物理位置、能否通过动作修正、动作后的实际结果作为三个
不同标签保存。第一批只是用于打通流程和估计方差，不是论文最终样本量。

## 新数据到来前已经能完成的工作

仓库目前已经支持：

- 按固定 stage 移动距离回放连续扫描路线；
- 只使用已经实际经过的测量点进行判断的 direct baseline；
- 使用同一批已扫描点重建二维场的 GP；
- 12 条 zigzag、8 条 zigzag、外圈向内回形，以及连续的“外圈加内部
  zigzag”混合路线；
- 只允许提前报告阳性动作、不提前报告安全接触的停止规则；
- 以病人为聚类单位的 bootstrap 置信区间；
- 距离与准确度之间的 Pareto 分析；
- 医院数据 THz 严重度的空间相关性分析。

这些仍然是回顾性分析。医院没有实际采集回形和混合路线，目前这两条路线
的数据是从完整医院 raster 的插值表面上回放得到的。

## 要回答的研究问题

### 路线实验

在相同连续移动距离或相同 stage 时间下：

- 哪条路线最早发现需要调整的 air gap？
- 哪条路线最早给出正确的 roll/pitch 方向？
- 对良好接触和不可修正接触，各路线有多少错误动作？
- 相比 `zigzag_12`，可以减少多少移动距离和时间？

### 闭环实验

- 预测方向在物理上是否正确？
- 执行动作后，视觉 air gap 面积和 THz 严重度是否下降？
- 动作是否会让接触变差？
- 在满足预设安全指标时能否提前停止？

## Ground Truth 必须分成三层

不要把下面的信息压缩成一个 11 分类标签。

### 1. 物理接触状态

记录肉眼或物理上实际存在的状态：

- `good_contact`
- `visible_air_gap`
- `small_air_gap`
- `dry_skin_or_low_water_mimic`
- `scar_or_lesion_mimic`
- `local_bump_or_depression`
- `natural_curvature`
- `global_poor_contact`

条件允许时保存 mask 或多边形，同时记录位置和大致厚度。外部相机和矫正后
的 endoscope 图片必须通过同一个 `setup_id` 与扫描关联。

### 2. 是否可修正以及目标动作

独立记录：

- `correctable`: `yes`、`no` 或 `uncertain`
- `intended_action`: `left`、`right`、`top`、`bottom`、`global` 或
  `no_action`
- 可选位置标签：3 x 3 网格，或连续坐标的中心点

中心凹陷、干燥区域、scar 或皮肤曲率造成的 air gap 可以在物理上真实存在，
但如果旋转探头无法改善，仍应标记 `intended_action=no_action`。

### 3. 动作结果

机器人动作后记录：

- 实际 roll/pitch 角度和位移；
- 动作前后的可视 air gap 面积；
- 动作前后的 THz 严重度；
- 接触改善、无变化还是变差；
- 人工操作者是否接受该结果。

这一层才是机器人控制论文最有价值的 target。

## 第一批建议条件

至少准备 24 个相互独立、接触被固定的配置：

| 条件 | 最少配置数 | 目的 |
|---|---:|---|
| 良好接触 | 4 | 测试错误动作 |
| 干燥或其他非 air-gap 干扰 | 4 | 测试特异度 |
| 左/右/上/下可修正边缘 air gap | 12，每个方向 3 个 | 测试方向与提前发现 |
| 中心或不可修正的局部 gap | 2 | 有 gap 但旋转无效 |
| 全局接触不良 | 2 | 测试 global 情况 |

至少选 6 个配置，从完全重新安装开始重复一次，用来估计装夹和操作者重复性。
这些数量只够完成技术 pilot。后续应根据不同配置间的方差和各类错误率计算
正式样本量。

针对可视 air gap，不要只采一种厚度。建议从约 1 mm 及更大的几个厚度开始，
准确记录垫片或倾斜设置，不要反过来用 THz 信号猜测真实厚度。

## 路线采集流程

对每一个固定接触配置：

1. 锁定探头、样本和 stage 的相对位置。
2. 拍摄外部相机和矫正后的 endoscope 图片。
3. 在路线实验前采集一次高密度 reference raster。
4. 随机排列并实际采集三条连续路线：`zigzag_12`、
   `spiral_overlap` 和 `hybrid_perimeter_zigzag`。
5. 三条路线之间不能调整探头。
6. 如果真实系统必须移动到路线起点，时间统计必须包含这段移动。
7. 所有路线结束后再采一次高密度 reference raster。
8. 如果前后 reference 显示接触发生明显漂移，该配置应排除或明确标记。

主要公平比较中，回形路线的 pitch 应与 12 条 zigzag 的重叠间距一致。3 mm
回形和 8 条 zigzag 可以作为更激进的次要路线保留。

air gap 方向、路线顺序和起始角必须平衡或随机化。否则外圈优先路线或固定
左上角起点会天然偏向某些 gap 位置，形成不公平优势。

## 闭环动作流程

每一次闭环试验都要从重新建立接触开始：

1. 创建并记录接触条件。
2. 使用选定路线并在线计算 checkpoint。
3. 同时记录 direct 和 GP 的判断，不能临时修改阈值。
4. 第一阶段只允许明确阳性动作提前触发，不允许提前宣布 good contact。
5. 执行并记录机器人修正。
6. 重新拍照并采集确认用 THz 扫描。
7. 记录改善、无变化、变差或中止。

同一次试验不能既用于固定路线公平比较，又用于动作结果验证，因为机器人动作
会改变后续要评价的接触场。

## 主要评价指标

必须报告 stage 移动距离和真实时间，不能只报告扫描了多少条线。

- action detection sensitivity；
- 在需要动作样本中的精确动作方向准确率；
- no-action specificity；
- no-action 样本中的错误动作率；
- 错误方向率；
- 动作后接触改善率；
- 平均和中位节省距离/时间；
- 以病人或独立 setup 为聚类单位的 95% 置信区间。

当前分析如果必须使用一个汇总分数，定义为：

```text
balanced operational accuracy = mean(
    exact action-direction rate,
    no-action specificity
)
```

论文中仍然必须同时给出两个组成部分。类别不平衡时，单一 overall accuracy
很容易产生误导。

## 模型评价规则

- 在 prospective test set 之前冻结路线、严重度阈值和停止阈值。
- 按 subject 或独立物理 setup 划分数据，绝不能按扫描点随机划分。
- 同一 setup 的所有重复测量必须放在同一个 split。
- 在完全相同 checkpoint 比较 GP 与 direct measured-point evidence。
- GP 的 uncertainty 必须先在 validation set 上校准，才可以进入停止规则。
- 按 gap 方向、厚度、correctability 和干扰物类型分别报告结果。
- 在 3 x 3 每一格拥有足够独立样本之前，11 分类只作为次要结果；机器人动作
  标签仍应是主要 endpoint。

## 必须保存的文件

路线、图片、dense reference 和动作必须共享稳定的 `setup_id`。仓库
`data_collection_templates/` 中提供了模板。

```text
session_folder/
├── scan_manifest.csv
├── ground_truth.json
├── calibration/
├── images/
├── dense_reference_before/
├── dense_reference_after/
└── routes/
    └── route_instance/
        ├── waveforms.npz
        ├── trajectory.csv
        ├── actions.csv
        └── quality_flags.csv
```

波形文件必须保留 waveform index、time axis、air reference 和 calibration
编号。trajectory 必须包括 timestamp、`(x,y,z)`、累计路径距离、stage
速度、路线进度、waveform index 和 checkpoint 编号。

## Pilot 后的 Go/No-Go 判断

只有满足以下条件才进入更大的 prospective study：

- 所有路线都能在真实 stage 上连续且可重复地执行；
- 前后 dense reference 的漂移在可接受范围；
- intended action 能够稳定标注；
- 动作后的改善可以定量测量；
- direct 和 GP 策略都能只依靠日志完整回放；
- 可以按独立 setup 计算置信区间和失败案例。

不要因为 GP 可以生成平滑地图就默认使用 GP。只有当它确实改善
“时间与动作准确度”的权衡，或相比 direct baseline 提供经过校准的有效
不确定度时，才值得保留。
