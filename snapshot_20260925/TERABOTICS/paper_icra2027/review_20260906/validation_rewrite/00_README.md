# 最新版本核对与实验章节重写

## 这次直接用哪份

可以先读 [整合预览 PDF](preview_source/preview_driver.pdf)，然后使用 [逐节替换稿](01_manual_replacement.md)。替换稿把整节 Experiments and Validation 分成 V1–V6 六块，另附可选结论 C1。每块有最新稿的原始标题、开头和行号，方便你在 Overleaf 的 Track Changes 中分段应用。

这份稿 **取代之前实验与验证部分的零散 R/E 修改建议**，不要再逐项叠加旧建议。你已修改的 Introduction 和 Methods 保留。正文也可直接查看 [实验章节 LaTeX](sections/05_experiments.tex) 和 [结论 LaTeX](sections/07_conclusion.tex)。

没有推送 Overleaf、发布回复或 resolve 评论；拉取后的源代码镜像保持干净。只在新的本地文件夹里生成建议。

## 已经拉取并核对你的修改

最新提交为 `13637f88496010abd48765599a4aea7aa8a57216`，提交时间为 2026-09-06 19:05:53 UTC。与上次快照相比，你修改了摘要、引言、系统、方法和实验五个文件。

引言已经采用精简后的贡献段，方法里也已放入路径图及更清楚的 GP 训练说明。实验部分主要变化仍是几处术语、路线图移动及时间段落，原来的大部分表达仍在，例如：

> Evaluation follows the dependencies of the method.

> Having bounded the upstream landing error…

这也解释了为什么你仍觉得后半篇没有改够。本轮没有要求你再把前面重做，而是完整处理了后半篇。

## 从 TAROS 文章借鉴了什么

参考文件是你提供的《Breast Palpation Simulator with Independent Breast Size and Stiffness Control Using a Tri-Layer Pneumatic Nodule》。重点读了第 4–6 页的实验设置、Controller Performances Evaluation 和 Results。该文作为文风样本，不作为本论文的实验或医学证据来源。

在这些段落中，你通常先说“测什么”，然后说明改变了哪个条件、用什么设备得到结果，最后结合图表解释。例如：

> Two sets of experiments were performed to evaluate the performance of the simulator controller…

> Phantom height results are shown in Table III. The maximum deviation from the target height was 1.5 mm.

本轮采用类似的表达方式：

- 用具体的试验、探头、测量和误差作主语。主动与被动句都保留，不机械地把每句改成 We。
- 每项实验先给设置和指标，再给数字，不让读者先面对一串缩写。
- 图表引用跟在相应结果附近，不用每段末尾都补一条泛泛的 “These results demonstrate…”。
- 保留 GP、normal、centroid、supported region 等与前文相同的术语，但在实验中解释它们对应的比较量。
- 不复制旧文中的所有长句或表达习惯；参考的是它的叙述方式，不刻意模仿不必要的重复或语法问题。

例如新稿的床面段落现在是：

> The complete correction procedure was first tested in 12 new trials on the bed surface. The controller applied a rotation in seven trials. The estimated gap fraction decreased in four of these trials, and three finished below the 5% criterion for adequate contact.

这段依次说明试验数、实际动作和结果，比 “Seven maps supported a bounded correction” 更直接，也和前文“检测后决定是否修正”的流程一致。

## 本轮不只改了词

1. 数据段提前定义 gap fraction $a$、5% 判据及前后变化的计算，避免后面突然出现 supported gap area 和 reduction。
2. 手模型段把参考坐标、位置误差和法向误差说清楚，保留原公式与全部主要结果。
3. 路线段把采样模拟、方向一致性和 centroid 比较连起来；保留 200-mm 候选路径与 80-mm 实际路径的区别。
4. GP 段分开“连续信号重建”和“阈值后的 contact 判定”，解释区间覆盖率和 F1；没有把训练表面的重建结果改称独立验证精度。
5. 床面和志愿者段统一按“试验设置—是否旋转—修正后变化—旧探测器比较”介绍，不混用不同分母。
6. 医院段明确是历史数据上的预测测试，图中 hold 是回放判断，不是在患者身上执行了新控制器。
7. 时间段保留 35.9/51.2/252.9 s 及三个样本量，解释比较的是记录组的中位数，不是完整检查耗时。
8. 两个图注和两张表的文字一起调整；两张表改为正常浮动表，减轻原 minipage 跨栏导致的段落间距拉伸。没有生成、替换或重新处理任何实验图片。

## 核对中发现并修正的事实表述

- 最新实验稿将路线参考写成 `Complete sparse scans`，与前面的训练和路线描述不符。已改回 `complete dense scan`；同时修正了 `126 hospital complete dense scan` 的复数问题。
- 重新读取原始 `validation_summary.csv` 并复用现有绘图脚本的纳入逻辑，确认床面 7 次执行修正、4 次改善、3 次达到判据；人体 8 次执行修正、6 次改善、3 次达到判据。
- 0.0677 和 0.2335 是 **修正前减修正后** 的中位数。床面取绝对值后的变化中位数实际约为 0.2939，因此新稿不再使用容易误解的 `median absolute reduction`，而在前面直接给出计算方向。
- 1.11 mm 是四个病例的中位 centroid offset，不代表每个病例都在该误差内。它约为 3-mm spot 的 37%，且只表示两个探测器的一致性。
- 不再将“皮肤受压可能压缩残余间隙”写成已直接测出的实验结论。接触充分仍按现有 THz 判据解释。
- 实拍照片和成功修正 map 不是同一组配准测量；图注区分代表性照片与真正的前后 map 对，避免版式暗示不存在的对应关系。

没有重跑 GP、重新挑选有利病例或新增实验数据。医院性能数字、路线数字和训练重建数字沿用现稿及已有记录；本轮重新计算的是上面明确列出的物理修正统计。

## 前面只需考虑两个小修正

这些没有直接应用，也不包含在新预览正文中，避免覆盖你已有修改。

### Introduction 第 6–8 行

`influcence` 和 `quanlity` 是拼写错误。整句可顺为：

```latex
Handheld operation can introduce tremor, pose drift, and load variation during
acquisition, affecting THz image quality.
```

### Methods 第 241–243 行

原文 `the kernels and all decision parameters have been learned from the bed training scans` 容易让人以为经验阈值和所有控制条件也是 GP 学出来的，与前面的经验阈值说明不一致。可改为：

```latex
Figure~\ref{fig:runtime-fields} shows how the contact estimate changes as new
measurements arrive in a bed surface trial. The trial used the trained kernels
and the decision conditions described above.
```

## 检查与预览

交叉引用、文献键、LaTeX 环境、图文件、图表 label、伦理文字及补丁适用性均已检查。完整预览编译成功，共 10 页，没有未解析的引用或 Overfull 溢出警告；仍有部分 Underfull 竖向排版及 caption 类兼容性警告，因此不声称完成了最终投稿排版。详细来源哈希和重算统计见 [verification.json](verification.json)。

预览使用拉取稿的前文，接入本轮实验章节及可选结论。`preview_source/preview_driver.tex` 仅为本地 Tectonic 选择与 ieeeconf Times 配置兼容的 T1 字体编码，不是让你在 Overleaf 修改主文件。正式排版仍以 Overleaf 的编译设置为准；本轮重点是语言与内容一致性，没有强行压页数。

建议先在预览中连续读实验和验证，再用六个替换块应用。它们是一版连贯的重写，不需要再在先前几份修改清单之间选择。
