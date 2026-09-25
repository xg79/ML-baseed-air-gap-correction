# 评论回复草稿（尚未发送）

导出的 8 条评论均缺少高亮位置。以下按录音和全文解释；没有冒充恢复了原始锚点。

## 1. “this figure need to be more informative”

处理：按录音里约 44:30 对图一/图二重复素材的意见，制作概念首图候选；保留图二实物 setup 和详细方法流程图。原评论究竟指哪张图无法确定。

> I have revised the opening figure to show the contact problem, the sparse contact prediction and the correction step. The hardware photograph remains in the setup figure, so the two figures now serve different purposes. The map in the opening figure is explicitly labelled as a schematic.

## 2. 前两段太长，尽早引出机器人 THz 与 air gap

处理：已重写。第一段直接说明恒力不能保证整个窗口接触；第二段提出从部分观测作出接触调整决策的问题。

> I have shortened the background and brought the air-gap problem into the first paragraph. The next paragraph now explains why spatial contact information is needed and why waiting for a complete scan delays correction.

## 3. “Not very necessary for an 8-page paper.”

处理：录音约 35:15 明确提到删去介绍每节内容的结尾段，因此按这个理解处理；相关工作也按录音建议融入引言。

> I have removed the paragraph listing the contents of each section. I have also integrated the relevant prior work into the introduction so that it leads directly to the research question.

## 4. “bed” 过于口语、不具体

处理：改为 compliant planar surface / planar，首次说明是 clinical mattress，图与文字同步。床垫不是全面模拟人体 THz 特性的材料模型。

> I now use “compliant planar surface” and explain at its first mention that this was provided by a clinical mattress. The purpose was to obtain repeatable contact geometries under load before testing on curved skin.

## 5. 增加无 force 的 GP 和简单非 GP 预测 baseline

处理：部分完成。已厘清现有扫描对照的用途，未编造新消融数据；需要相同数据/路线下的预测比较。

> I have clarified what the current comparisons establish: the square and complete sparse scans compare acquisition effort, while the dense scan provides the contact reference. They do not isolate the choice of predictor. I agree that the next comparison should use identical sparse samples for GP without the force prior and a simple interpolation baseline; this experiment has not yet been added.

## 6. 量化 force prior 的贡献

处理：部分完成。保留分支使用次数，但不将不同接触的 prior/fallback 分组作为配对消融。

> I have separated force-prior usage from evidence of its benefit. The current counts show when the cue was used, but they are not a paired comparison. A replay of the same contacts with the prior switched on and off is needed to quantify its effect on localisation and stopping.

## 7. 阈值敏感性和 heuristic choices

处理：部分完成。增加设置表和依据说明，区分物理支持半径、学习参数与经验判据；没有写未做过的 sensitivity study。

> I have moved the operating values into a settings table and explained their roles. In particular, the evaluated radius follows the THz spot size and is distinct from the learned GP length scales. The feature and good-contact thresholds are empirical criteria. A sensitivity analysis is still needed; the revised text does not claim that these settings are optimal.

## 8. Method-centric，应转为 robotic-problem-centric

处理：已重写摘要、引言和方法开头，结论同步。先说空间接触判断，再说稀疏预测为何有用，最后介绍 GP。

> I have rewritten the framing around the robot's contact decision: can it determine whether and how to adjust the probe before scanning the whole interface? Sparse spatial prediction is introduced as a way to answer that question, and GP is then explained as the chosen model. The contribution is the contact assessment and correction procedure, not the use of GP by itself.
