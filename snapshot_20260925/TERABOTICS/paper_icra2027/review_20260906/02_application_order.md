# 现在怎么改：两轮建议的执行顺序

结论：继续使用第一轮的内容修改，在此基础上应用第二轮的语言修改。Introduction 写作表仅作为结构检查，不再新增一轮背景或相关工作。

本文件没有改动 Overleaf，也没有重新拉取线上修改。原文定位基于 9 月 5 日快照；如果你已经改了相应段落，保留自己的修改，只检查内容是否覆盖，不要退回旧稿重新粘贴。

## 1. 两个文件各负责什么

- [第一轮：评论对应替换稿](../review_20260905/01_manual_replacements.md)：解决合作者指出的内容缺失、术语、方法解释和图的位置。
- [第二轮：语言修改清单](01_readability_edits.md)：简化实验和验证部分，调整结论，并明确少数结果的解释范围。
- [原英文回复草稿](../review_20260905/02_comment_replies.md)：实际完成对应修改后使用。正文措辞可以由你重新写，不必为了使用回复而逐字照抄建议。

## 2. 按这个顺序执行，重叠处只改一次

| 部分 | 使用哪一版 | 重叠处理 |
| --- | --- | --- |
| Abstract | 第一轮 A1 作为底稿 | 如果已修改，不重新替换；最后再检查它是否准确概括修改后的正文。 |
| Introduction | 第一轮 I1–I4；I5 使用下方精简版 | 不增加新的背景段，不再重复完整算法流程。 |
| System | 第一轮 S1–S6 | 已应用的保留。 |
| Methods | 第一轮 M1–M8 | 之后可用第二轮末尾的 M1 改写物理修正段。两个 M1 不同：第一轮是节开头，第二轮是抬起和旋转步骤。 |
| 路线图与旧用词 | 第一轮 M4 与 E1 配套；E3 保留 | 移动同一张图，只留一个 figure 环境。 |
| Experiments and Validation | 第二轮 R1–R10 | R1 取代第一轮 E2；R8 取代第一轮 E4。不要先后粘贴两版。 |
| Conclusion | 第二轮 R11 | 替换旧结论正文；第一轮针对旧结论的零散 T 修改不再需要。 |
| 全文术语 | 最后检查第一轮 T 系列 | 只在还保留原句的地方改，已经整段重写的地方不再套旧定位。 |

第二轮 R9b 已要求删除重复的“压力压缩剩余间隙”推论。应用 R10 时，如果前文已经保留 10/15，不要再复制一遍相同统计；清单里给了说明。

如果暂时不想一次改完，先处理 Introduction 的重复部分、第二轮 R1/R3/R5/R6/R8，以及结论 R11。R9 是结果解释的准确性问题，也应在合作者继续审阅前处理。其余逐段完成，不需要为了赶进度整篇覆盖。

## 3. Introduction 只需额外精简 I5，不需要新加内容

第一轮后的 Introduction 已经有完整的逻辑：

1. 原开头：THz 背景与 PicoBot。
2. I1：达到接触力后，曲面皮肤仍可能留下间隙。
3. I2 加 I3 前半：横向力信息有限，完整 THz 扫描又慢。
4. I3 后半加 I4：利用空间相关性做 GP 预测，决定何时停和如何修正。
5. I5：贡献及验证范围。

这五项是五个逻辑任务，不要求硬合并成五个自然段。保留七个较短的自然段也可以。强行合并反而可能重新制造长段落。

目前真正的重复在 I4 和 I5：I4 已交代停止与修正步骤，I5 又讲一次。因此第一轮 I5 可以直接用下面这个版本代替：

```latex
The main contribution is a method that uses sparse THz measurements to decide
when to stop scanning and how to correct probe orientation. We also developed
a markerless RGB-D initializer for operator selected targets beyond the facial
sites considered in previous work~\cite{Chakraborty2026Face}.
We evaluated scanning time and physical contact correction on a compliant bed
surface and two volunteers. We separately tested contact detection on archived
hospital scans using the kernels learned from the bed surface.
```

不必额外加入 `has attracted considerable attention`、`remains largely unknown` 或 `to fill this knowledge gap`。第一轮 I3 中已经明确提出了“在完整扫描结束前取得足够信息指导修正”的目标，不需要再加一个同义的研究问题段。

这里 `separately tested` 指另一个分析任务，不表示医院数据与路线选择数据互不重叠；数据角色表的重叠说明仍保留。

## 4. 实际粘贴前后

在 Overleaf 开启 Track Changes 后按小段操作。每改一段，先确认你自己能用简单的话解释它，以及它和前一段有什么关系。已经用你自己的话表达清楚的句子，不需要换成建议稿。

所有段落应用后再编译，检查路线图位置、交叉引用和页数。两轮建议目前都不是完成视觉排版检查的最终稿。最后再确认摘要、结论与正文使用相同的数字和比较范围。

英文回复只在实际完成修改后发送。#4、#6、#14、#19、#29、#31 的高亮位置仍然需要在原讨论串核对；结构检查不代替这些确认。
