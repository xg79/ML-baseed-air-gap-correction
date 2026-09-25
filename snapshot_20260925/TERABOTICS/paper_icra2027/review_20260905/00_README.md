# Overleaf 评论处理包 · 2026-09-05

已先从 Overleaf 拉取最新稿，再根据评论制作修改建议。没有推送正文、发送评论、resolve 讨论或修改线上项目设置。

## 你主要使用的两个文件

- [01_manual_replacements.md](01_manual_replacements.md)：28 处合并后的替换块，包含源文件名、快照行号、完整原文、新 LaTeX 和对应评论编号。
- [02_comment_replies.md](02_comment_replies.md)：31 个讨论串的英文回复草稿，同时保留原评论、作者和 thread ID。

建议按 A1 → I1–I5 → S1–S6 → M1–M8 → E1–E4 → T 系列的顺序处理。重叠评论已合并到同一修改块，不要重复替换。M4/E1 是把同一张路线图从验证节移至方法节，必须配套操作，不需要重传图片。

在 Overleaf 开启 Track Changes 后，按句或小段应用建议；不必整篇覆盖。实际完成相应修改后，再复制英文回复。回复的完成时态不表示这些修改已经在线上完成。不要提前 resolve 尚待合作者确认的讨论。

## 本次修改重点

- 摘要从皮肤曲率导致接触不完整、扫描慢的研究问题开始，明确 GP 如何支持提前停止和探头姿态修正。
- Introduction 交代 probe window、THz 图像质量、力反馈作用及相关超声研究，把机器人贡献落到“何时停止扫描、如何调整姿态”。保留 markerless 初始化作为次要贡献。
- 方法部分先定义完整密集扫描、稀疏扫描、已采集路径段，提前放置路线图；明确自监督核参数优化与实际采集时 GP 预测的区别。
- 时间结果使用原数据的组间中位数，不换算成未测量的患者吞吐量。抬起探头是姿态修正的一步，轴向接触力调节是另一个动作，避免把它们统称为同一种力控制。

## 需要你核对的少数意见

导出包含 **31 个讨论串、32 条消息**，但 `filesScanned=0`，没有导出任何高亮原文或评论所在文件。所有正文定位都是根据评论内容与最新稿推断，再通过真实原文核对。

**#4、#6、#14、#19、#29、#31** 的对象不能准确恢复，已在回复文件中标明。尤其 #14 只有问号；#19 的 kinematics 提问给了两种情形下的回复。看到原线程高亮后再选用，不需要为了这几条暂停其他修改。

#4 涉及匿名规则：本轮只调整了相关措辞，没有完成整稿匿名审查，不能把本条直接标为已解决。ICRA 2027 已公布双匿名评审要求，最终仍需结合作者信息、照片、研究描述等另做检查：[ICRA 2027 投稿说明](https://2027.ieee-icra.org/contribute/call-for-icra-2027-papers-now-accepting-submissions/)，[RAS 双匿名规则](https://www.ieee-ras.org/publications/rules-for-the-double-anonymous-review-process/)。

本轮没有重画流程图；修改的是图注和正文，并移动了已有路线图。若合作者希望在图形本身加入停止判断节点，可在确认文字后单独修改图源。

## 来源与核验

- Overleaf 拉取快照：`c669a5b2aa02d54973e9ff0d6d286fd59920ddef`；线上提交时间 2026-09-03 17:41:21 UTC。
- 未改动的本地镜像：`/home/xg/Documents/TERABOTICS/paper_icra2027_overleaf`。
- 原评论来自你提供的 JSON 导出；MD/CSV 为同一批评论的其他格式。
- [manifest.json](manifest.json) 记录源文件哈希、评论导出哈希和检查结果；不含认证信息。
- 已检查原文匹配、替换不重叠、31 条线程覆盖、交叉引用、文献键、LaTeX 环境配对以及补丁适用性；本轮未进行 PDF 编译或视觉排版检查。

力反馈相关段落复用了已有参考文献，并核对其研究范围：[Chatelain 等的超声探头置信度控制](https://portal.fis.tum.de/de/publications/confidence-driven-control-of-an-ultrasound-probe/)，[Jiang 等的超声探头自动法向定位](https://campar.in.tum.de/pub/jiang2020ral/jiang2020ral.pdf)。没有把它们描述成仅靠力反馈的算法。

`proposed_source/` 是本地整合预览源文件，不是 Overleaf 项目的改动；其中图片及模板通过本地符号链接复用，不能直接把该目录作为独立上传包。`proposed_changes.patch` 和 `build_review_package.py` 用于复核及重建，本次手动处理不需要使用它们。
