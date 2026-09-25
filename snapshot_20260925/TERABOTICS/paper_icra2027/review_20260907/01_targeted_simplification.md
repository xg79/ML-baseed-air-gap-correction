# 9 月 7 日：路线解释与验证精简

根据你本轮贴出的正文和上一轮完整重写稿整理，没有重新拉取或修改 Overleaf。下面仅替换指定段落，其他已完成的修改保留。目的在于让正文围绕检测、定位、修正和扫描时间展开，不改变数据或挑选新的病例。

## 1. Centroid 是常见术语，但这里仍须一句定义

centroid 在几何、机器人和图像分析中是常见概念。不过本文同时涉及加权中心、二值区域中心及控制用中心，因此应在第一次使用时说明实际算法，而不是只翻译成“质心”。

这里指间隙信号在空间上的中心，不是组织的重心，也不是以毫米测得的间隙高度。路线比较中，信号超过 gap score 阈值越多的点，权重越大；停止判定中的 cluster centroid 则是所选连通区域中各个网格点位置的普通平均。

Methods 的 Sparse Scanning Path 小节目前在首次提到 centroid 时已有简短说明，可将相应两句顺为：

```latex
We also compared the gap centroids, which describe the spatial centre of the
gap evidence. For this path comparison, each position was weighted by how
far its gap score exceeded the detection threshold.
```

这两句代替已有 centroid 定义，不再追加一个重复定义。此处的 gap score 是路线研究的连续评分，不要将它误写成训练双 GP 的原始 amplitude 或 phase 值。

## 2. 路线比较：替换你贴出的两个段落

从 `Scanning paths were compared...` 开始，到 `...timing comparison.` 结束，改为下面三段：

```latex
Scanning paths were compared to identify gaps with less stage travel. The
160 simulated fields described in Sec.~III-B showed that paths starting near
the boundary reached edge gaps sooner, but reached central gaps later. Each
candidate path was then sampled from the 126 hospital dense scans. Direction
agreement was the percentage of scans for which the predicted gap side
matched the side obtained from the complete field. We also measured the
distance between their weighted gap centroids. This tests how closely the
partial scan recovers the gap location in the complete field.

The 12-pass zig-zag provides approximately 2-mm spacing between adjacent
lines. This is smaller than the 3-mm THz spot diameter, retaining overlap
while reducing repeated sampling compared with the complete 22-line scan.
It therefore provides a less densely sampled zig-zag for the path comparison.

At the same 200-mm stage travel, the path starting near the perimeter gave
86.5\% direction agreement and a mean centroid offset of 1.55~mm. The
corresponding values for the 12-pass zig-zag were 81.0\% and 1.82~mm
(Fig.~\ref{fig:route}). These results motivated the perimeter-first order
used in the subsequent 80-mm sparse path. The comparison concerns partial
scans at equal travel distance; the complete 22-line scan is used separately
as the timing reference.
```

这里不再写置信区间重叠，也没有改称“显著优于”或“证明最佳”。结果数字如实保留，用作设计选择依据；置信区间分析记录仍保留在原有材料中。

### 代码核对结果（给你看的，不必粘到论文）

- `hospital_airgap_gp/configs/route_experiment.yaml`：spot 3 mm，常规覆盖候选 12 条，另有 8 条候选。
- `hospital_airgap_gp/scripts/route_common.py`：线间距为采样范围高度除以条数减一；外向内对比路线也使用相同间距。
- 当前路线图在 y=-10.5 到 +10.5 mm 间排列 12 条线，因此间距为 21/11≈1.91 mm；22 条对应约 1 mm。论文用 approximately 2 mm 即可。
- 两者都存在光斑重叠，只是 22 条更密集。约 3 mm 的 spot 也不是边缘锐利的圆盘，不能据此声称对每个位置具有相同测量质量。
- 对路线图中的完整 12 条路径，直线扫描与连接段合计约 285 mm；200 mm 时尚未走完。因此不能把相同 200 mm 下的方向/centroid 结果描述成“完整 zig-zag 与完整 80-mm 稀疏扫描的耗时对比”。
- 1.55 和 1.82 mm 是与完整场估计的一致性，不是独立物理测量的真实间隙定位精度。

## 3. 删除三段开发诊断，保留一句物理解释

三段各自原本在回答：

1. 相关性随距离下降：附近的 THz 测量是否包含可以相互预测的信息？
2. RMSE 和 95% 区间覆盖：GP 对训练表面上未作为输入的位置，信号值和不确定性预测得怎么样？
3. F1 和 1.15-mm centroid offset：预测图经过阈值判定后，与密集参考图相似到什么程度？

它们不是三次新的独立硬件验证。其中后两项来自训练表面的保留位置重建，因此可以整体移到补充材料候选或内部分析记录，不必在短篇正文中逐项展开。这里对这组诊断整体精简，不按结果好坏筛选指标。

操作：删除从 `The same data were used to examine...` 开始，到 `...supported region used by the controller.` 结束的三段。Methods 已有 3-mm spot 和局部相关性解释，不必在验证节再重复。若 Methods 后续精简，至少保留类似下面的物理理由：

```latex
An air gap can extend across several measurement positions. Nearby THz
measurements can therefore contain information about the same gap, allowing
the GP to predict locally from a sparse scan.
```

同步修改：

- 验证小节标题 `Initial Pose, Scanning Path, and GP Prediction` 改为 `Initial Pose and Scanning Path`。
- 整节开头不再预告一个已删除的 GP reconstruction 分析，改为：

```latex
The experiments evaluated initial pose estimation and the choice of scanning
path. The complete contact assessment and correction procedure was then
tested on the bed surface and on two volunteers. Archived hospital scans
were used to examine contact detection on more varied skin conditions.
```

自监督训练方式、32 次病床扫描、核函数及学习目标继续保留在 Methods。硬件检测一致性、centroid offset、修正前后 gap fraction 和扫描时间继续保留，支撑主要结论。

## 4. 医院测试：说明临床队列和困难来源

替换医院小节正文第一段，即从 `Hospital scans were used...` 到 `...part of this analysis.`：

```latex
The hospital data provided a challenging test of the model trained on the
bed surface. The cohort comprised older patients with skin cancer, with
measurements taken at lesion ROIs and healthy control sites. These scans
included curved, rough, dry, and locally depressed surfaces. Such variation
can affect both physical contact and the THz response, making an air gap
harder to distinguish from changes in the skin itself~\cite{Young2025InVivo}.
The dataset therefore tests transfer to clinically varied skin rather than
only to the more regular skin measured in the volunteer experiments.

For each position on the sparse path, we selected the nearest recorded
waveform within one THz spot radius. The model used the kernels learned from
the bed surface, with no further training or adjustment of the decision
conditions. This analysis evaluated contact detection from archived scans;
no physical correction was performed on these patients as part of the test.
```

年龄较大及皮肤癌队列是根据你本轮提供的队列背景写入，不是从本次读取的扫描文件计算出来的。投稿前请用队列信息核对，尤其不要据此推断每个 ROI 都是严重病变，或每块 control 组织也有癌变。这里的文献引用支持接触与组织状态影响 THz 的背景，不代替你这批患者的年龄或诊断记录。

不建议写“一般病人不会都有皮肤癌，所以这些问题通常不会发生”。该系统本身面向皮肤癌测量，这些情况仍属于相关应用场景；现有数据也没有给出普通筛查人群的分布。可以将这部分定位为较困难的迁移测试，但不因此删掉实际检测结果或误报范围。

后面的 79 条人工核查结果和两个临床示例保留。避免把医院图中的局部左侧响应写成已在医院成功执行了物理修正。

## 5. 志愿者未旋转病例：用汇总替代个别细节

不必逐个描述那一次 plane fit 未通过。可将志愿者小节首段整体改为：

```latex
Physical correction on skin was evaluated in 12 trials with two volunteers.
The controller applied a rotation in eight trials and held the probe position
in four. Among the eight correction trials, the estimated gap fraction
decreased in six, and three finished below 5\%. The median reduction in $a$
was 0.2335. Contact was reassessed under the 3-N load, using the same criterion
as the bed trials.
```

这样删除了个案原因，但 12 次试验、8 次旋转、4 次未旋转仍完整保留；不把四次未旋转全部解释为原本就 good contact，也不改变后面 12/12 配对检测一致性的分母。

## 使用范围

这次是上述五处的局部精简，没有重写整篇、修改任何结果文件或删除分析记录，也没有编译一份新的整合 PDF。直接在你已经更新的 Overleaf 稿中按对应原句修改即可，不要重新应用旧的整章版本。
