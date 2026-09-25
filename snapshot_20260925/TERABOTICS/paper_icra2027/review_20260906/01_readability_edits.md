# 语言修改建议：让读者看清我们为什么做、做了什么、结果如何

本文件依据 9 月 5 日拉取的 Overleaf 快照 `c669a5b2aa02d54973e9ff0d6d286fd59920ddef`，并参考昨日生成的替换建议。9 月 6 日本轮没有重新同步 Overleaf；如果你已经在线上修改，以引述原文定位，不要机械套用行号。

这是一份供你选择、亲自修改的清单，没有覆盖正文、更新昨日修改包或发布评论。“像 AI”在这里是对阅读体验的描述，不能据此判断文字作者。目标不是规避检测，而是减少抽象表述、解释清楚实验，并让措辞由你确认。

## 怎样更接近你的表达

从你用中文解释实验的方式看，你习惯从一个具体问题开始：皮肤是曲面，所以初始接触不够；横向力有时能给方向，但并不稳定；THz 本来就在探头里，所以用它检查接触；平台慢，所以做预测并提前停；旋转可能拖拽皮肤，所以先抬起。这种因果顺序可以保留，不必翻译成一串新的模块名称。

但我目前没有足够的、由你独立写作的英文段落，不能说已经掌握你的英文口吻。建议你先用自己的英文改写下面任意一段，保留你平时用的简单句子。我再只修语法、歧义和必要的术语，不把整段重新包装。

本轮可遵循四条规则：

- 每段回答一个问题：为什么测这个？怎么测？发现了什么？最后一句只有确实需要解释结果时才写。
- 尽量用人和设备作主语，例如 “We compared…”, “The stage moves…”, “The robot lifts…”。不必每句都用 We，但少让 framework、representation、dependencies 代替实际动作。
- 先用普通句子说明物理意义，再给正式术语和公式。GP、centroid、confidence interval 等必要术语保留。
- 不靠删掉失败结果、置信区间、数据重叠或参考标准的性质来缩短文字。那些影响结论；重复的解释和形容词才是主要删减对象。

## 与昨天的替换包如何配合

不建议把昨天的 31 条回复全部重写一遍。它们负责回应意见；下面负责正文可读性。已经应用的 A1/I/S/M 修改不用退回原稿。下面 R1 覆盖昨天 E2 所在的实验开头；R8 与昨天 E4 是同一处时间段落，两者选一个，不要叠加。

如果你调整了最终措辞，只要仍实质完成相应修改，昨天的回复大部分仍可使用。回复无需描述每一个用词变化。没有高亮位置的意见仍然需要核对，不能因改了语言就自动 resolve。

## R1：实验开头不必解释“评估遵循方法依赖关系”

位置：`sections/05_experiments.tex`，原始第 3–8 行。

原文开头：

> Evaluation follows the dependencies of the method. We first bound the secondary camera-guided initializer…

问题：读者不知道 dependencies 指什么；bound 容易让人以为做了误差上界证明。这里只是概括测了哪些问题。可将整个开头段替换为：

```latex
We first measured the error in the initial probe pose and compared scanning
paths. We then evaluated whether the trained GP could guide contact correction
on the bed surface and on two volunteers. A separate analysis used archived
hospital scans to test contact detection on more varied skin conditions.
```

最后一句的 separate analysis 指分析任务不同，不表示医院数据和路线选择数据不重叠。后面的数据角色表及重叠说明保留。

## R2：三个标题可以直接告诉读者测什么

位置：同文件原始第 71、164、213 行。标题替换不影响 label。

```latex
\subsection{Initial Pose Error, Scan Path, and GP Prediction}
```

替代 `Initializer, Route, and Spatial-Model Development`。

```latex
\subsection{Contact Detection in Hospital Data}
```

替代 `Transfer to Heterogeneous Hospital Skin`。正文仍解释这是病床训练模型的迁移测试，不需要把所有属性挤进标题。

```latex
\subsection{Volunteer Experiments and Scanning Time}
```

替代 `Human Pilot and Aggregate Hardware Performance`。这一节也有床面与人体的合并比较，正文明确即可。

## R3：姿态误差到路线选择，用一句具体转折

位置：同文件原始第 99–109 行。

原文开头：

> Having bounded the upstream landing error, we next evaluate where the slow stage should sample.

整段建议：

```latex
We next compared scanning paths to find an edge gap with less stage travel.
In the simulations described in Sec.~III-B, paths starting near the boundary
reached edge gaps sooner but reached central gaps later. We then sampled each
candidate path from the 126 recorded dense scans.

We compared the predicted gap side with the side obtained from the complete
field. Direction agreement is the percentage of scans for which these sides
match. We also measured the distance between the two gap centroids. Here, each
centroid is weighted by the strength of the gap evidence. It differs from the
cluster centroid used by the stopping rule in Eq.~\eqref{eq:centroid}.
```

不同实验确实采用不同 centroid 定义，这点不能因为读起来复杂就删掉；上面让区别跟在指标解释后面。

## R4：相关性结果，先告诉读者到底比较了什么

位置：同文件原始第 118–122 行。

原文开头：

> The same retrospective fields support the locality assumption.

替换为：

```latex
We also measured how the THz gap score varied with distance within each scan.
Correlation was 0.903 for positions separated by 0--0.75~mm, 0.499 at
2.5--3.5~mm, and 0.044 at 7--10~mm. It fell to approximately $1/e$ at 4~mm.
Nearby samples therefore contain useful information about each other, which
supports local GP prediction. The low correlation at larger distances also
supports limiting contact decisions to regions close to the scanned path.
```

使用 gap score 是为了避免把 THz-severity 理解为测得的实际间隙高度。最终应和方法部分对这个连续量的名称保持一致。

## R5：GP 验证段不是只拆句，而是分开“信号重建”和“阈值判定”

位置：同文件原始第 135–145 行。

这段同时给出 RMSE、区间覆盖率、F1、centroid offset 和支持区域条件，读者很难知道每个数字在回答什么。建议改成以下两段，保留全部原有数值：

```latex
We evaluated GP reconstruction on the 32 bed scans used for kernel
optimization. At locations withheld from the sparse inputs, the mean
normalized root mean squared error was 0.756 for amplitude and 0.548 for phase.
The nominal 95\% prediction intervals contained 87.4\% and 95.1\% of the
corresponding reference values. These results describe reconstruction of the
training surfaces; the physical correction tests used separate contacts.

We then applied the contact threshold to the predicted maps and compared them
with the thresholded dense maps. The F1 score was 0.702. This score combines
precision, the fraction of predicted air-like cells also present in the
reference, and recall, the fraction of reference air-like cells recovered by
the prediction, using their harmonic mean. The median distance between the
largest gap centroids was 1.15~mm. This comparison used predictions across the
full field, including locations outside the region used by the controller
for contact decisions.
```

这里 dense threshold map 是算法参考，不改称真实物理 air-gap ground truth。训练表面的重建也不改称独立测试精度。

## R6：医院段落先说“为什么用这组数据”

位置：同文件原始第 184–192 行。

原文开头：

> The hospital replay evaluates whether the GP learned on the bed surface retains useful contact information on complex real skin.

这一句不是明显错误，但整段可以更接近你自己解释实验的方式：

```latex
We used archived hospital scans to test whether the model trained on the bed
surface could detect gaps on patient skin. These scans include curved,
rough, dry, and locally depressed surfaces, as well as lesions. Such variation
affects both contact geometry and the THz response~\cite{Young2025InVivo}.

The hospital measurements were complete dense scans. To test the sparse route,
we selected the nearest recorded waveform within one THz spot radius of each
route position. We used the bed-trained kernels and kept the feature scales,
threshold, and controller conditions unchanged.
```

这是已有数据上的模拟稀疏采集，不是患者身上实际执行了新控制器的物理修正。后文保留这一范围，尤其不要把历史案例中的 hold 写成医院里实际下发过机器人指令。

## R7：医院结果不要靠一句“useful transfer”替读者作结论

位置：同文件原始第 194–202 行。

建议保留实际改善，但说明比较对象和仍未解决的部分：

```latex
Visual review of the THz maps, endoscope images, and external photographs
provided gap or no-gap labels for 79 scans. The model detected 83.3\% of scans
labelled as having a gap. Agreement with the review labels was 54.4\%, compared
with 41.8\% when the same threshold was applied directly to the complete dense
map. Among scans labelled as good contact, the proportion correctly classified
increased from 6.1\% to 36.7\%.

The GP therefore improved agreement with the visual review in this dataset,
although many good contacts still produced a gap decision. The review labels
describe each scan as a whole; they do not identify the gap boundary at each
THz position. We used them to assess detection, not the accuracy of a physical
correction.
```

这不是为了增加保守语气。36.7% 这个结果本身要求把“有提升”和“仍有误报”区分开；只保留前者会改变结果的含义。你可以把最后两句放到讨论中，但不要让全文变成已证明医院物理修正有效。

## R8：时间段落简化，保持比较条件清楚

位置：同文件原始第 256–261 行；与昨天 E4 二选一。

```latex
Scans that stopped early took a median of 35.9~s ($n=10$). Scans that completed
the same 80-mm sparse path took 51.2~s ($n=14$), while complete dense scans took
252.9~s ($n=11$). The early-stop group median was therefore 30\% lower than
the complete sparse group and 86\% lower than the dense group. These are
comparisons between the recorded groups. The shorter times mainly reflect
less XY-stage travel, since waveform acquisition is rapid.
```

这个段落只说测量了的扫描时间，不推算每小时患者数量，不把组间差异写成每个病例配对节省的时间。

## R9：有两处不只是文风，结论范围也需要修正

### R9a：中位数不能写成四个病例全都满足

位置：同文件原始第 251–254 行。

原文：

> Thus both detectors localized the same gap to within about one third of the 3-mm THz spot diameter.

前文给的是四个病例的中位数 1.11 mm，不是所有病例的最大误差。建议把第 251–254 行替换为：

```latex
Across four paired local-gap cases, the median centroid offset was 1.11~mm
(IQR 0.56--1.96~mm), or about 37\% of the 3-mm THz spot diameter. This measures
agreement between the two detectors. After rotation, their final gap/no-gap
decisions agreed in all 11 paired checks.
```

这也不等于探头实际姿态误差或独立测得的 gap 定位精度。

### R9b：不要把软组织的合理解释写成直接测量的结果

位置：同文件原始第 237–240 行，从 `These results show that a useful correction...` 到 `further rotation.`。

可替换为：

```latex
We assessed contact again under the 3-N load. A residual gap fraction below
5\% was treated as adequate contact by the controller. This criterion allows
a small remaining air-like region; it does not require every cell to be
classified as contact.
```

你关于软皮肤受压后能改善接触的解释有物理依据，但这些段落给出的数值没有直接测出“剩余小间隙后来被压力压没了”。若要保留这个解释，可以单独写 `Skin compliance may also help maintain contact under load.`，不要用它代替验证依据。

同文件第 288–289 行重复了相同的“可以被压缩”结论，建议一起删除该句；其后的总结可按 R10 改写。

## R10：验证结尾用结果收尾，不给系统“人格”

位置：同文件第 289–292 行，从 `Taken together` 到段落末。

原文让 transceiver “assess its own loaded interface”，句子容易显得包装感过强。替换为：

```latex
These experiments show that THz measurements can guide probe orientation
correction and check contact again afterwards. Across the bed and volunteer
trials, 10 of 15 corrections reduced the estimated gap area. The method uses
the existing probe and requires no additional contact sensor.
```

前面第 282–284 行已经有 10/15。若保留这几行，这里删除中间那句，避免同一段重复统计。`estimated gap area` 指由 THz 判定得到的面积，不暗示已测得真实间隙的三维体积。

## R11：结论整段重写，避免开头堆出一串模块

位置：`sections/07_conclusion.tex`，原始第 3–19 行。保留 `\section{Conclusion}`。

原文：

> This work closes a residual contact loop that geometric pose and axial force cannot observe. Sparse perimeter first THz measurements, masked self-supervised amplitude and phase GPs, and explicit reliability conditions…

问题不仅是长：pose 和 force 不能 “observe a loop”；多个算法名词挡在具体贡献前面。可改为：

```latex
We presented a method that uses the existing THz probe to detect air gaps and
guide probe orientation correction. Two GPs predict amplitude and phase from
a sparse scan. Their predictions and uncertainty allow scanning to stop once
the contact decision is stable. When a local gap has a clear correction
direction, the robot lifts the probe, adjusts its orientation, and checks
contact again under load.

The estimated gap area decreased in 10 of 15 corrections across bed surface
and volunteer trials. Scans that stopped early took a median of 35.9~s,
compared with 252.9~s for complete dense scans in the recorded datasets.
Testing on hospital data also showed improved agreement with visual contact
labels over direct thresholding, without retraining the GP on patient skin.
The markerless initializer extends target selection beyond facial landmarks
to accessible sites on the body. Together, these components provide faster
contact assessment and robot correction without adding a contact sensor.
```

如果你想让最后一句更像自己说的话，可以先写成简单版本：`The robot can therefore use the THz measurement itself to check and improve contact.`，再决定是否保留时间优势。结论不需要把所有参数、边界和指标再列一遍。

## M1：方法里一个适合你亲自试写的段落

位置：`sections/04_method.tex`，原始第 292–301 行。

原文中的 `At this unloaded pose it holds the measured Cartesian translation of the modeled probe tip TCP fixed and composes a local roll and pitch update about that TCP` 信息有用，但太密集。可以分成动作顺序：

```latex
The correction brings the open side of the probe toward the skin while keeping
the target position as close as possible to its initial location. The robot
first stops force control and lifts the probe 20~mm along $-z_{\rm tool}$.
It then changes roll and pitch while holding the position of the modeled probe
tip, the tool center point (TCP), fixed. After this rotation, the robot returns
to the same nominal target and restores a 3-N contact force, with a 5-N limit.
It then repeats the THz contact check.

We lift the probe before rotating to avoid dragging the loaded window across
the skin. The skin can deform during recontact, so the physical contact area
may shift even though the nominal target is unchanged.
```

保留工具坐标、旋转中心、力值及软组织位移范围；删掉的是“we deliberately describe”这样的作者自我解释。

## 哪些先别大改

- 手模型验证的 reference frame、CAD 真值和误差公式需要准确，不能只为短句删去。
- `supported set`、阈值判定、提前停止及旋转限制虽不够口语，但属于方法定义；解释后统一使用就好，不要每节换一种称呼。
- 数据重叠、人工标签粒度、比较组与时间的统计口径需要保留。可以挪到合适位置，不能只因显得“不够正面”而去掉。
- 伦理信息、文献事实和结果数字不属于本轮语言润色范围。

## 可以怎样回复合作者

下面是对后续修改方式的承诺，不声称已经独立重写完毕；只在你认同并准备这样做时发送：

```text
Thanks, that's fair. I relied too much on the generated wording, and some of
the explanations became harder to follow. I'll rewrite the main explanations
in my own words using your comments and Junlei's, and keep AI help to local
language edits. I'll also go through the experiments and validation before
you reach those sections.
```

下一轮最有价值的输入不是更多“请写得不像 AI”，而是你亲自改好的一个英文段落。以它为参照，再逐段保持你的措辞和解释顺序，只处理具体问题。
