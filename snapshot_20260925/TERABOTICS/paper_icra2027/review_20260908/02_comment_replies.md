# 新增评论的英文回复草稿

对应 9 月 8 日导出的 #32–45。先在 Track Changes 中应用相应替换，再发送 “I have …” 的回复；这里只准备草稿，没有发布、回复或 resolve 任何线上评论。

导出没有保留选中的正文。以下位置是根据评论内容与最新稿件匹配的，其中 #34、#38 无法唯一定位，回复单独标为待确认。原来的 31 条评论在导出中没有变化，不需要因为它们仍显示 unresolved 就重新修改一次。

## #32 — 内部 stage 的移动速度

原评论：better: is limited by speed of movement of the probes internal stage

应用 A1、I3 后可回复：

> I have made this more direct: the complete scan is slow because the probe's internal XY stage moves slowly. The introduction also specifies the 22-line zig-zag scan used for this comparison.

## #33 — 摘要里的 THz 临床背景

原评论：Talk a little more about the Use of Terahertz, clinical side …

应用 A1、I1 后可回复：

> I have added the clinical purpose at the start of the abstract. The introduction now gives examples from eczema, psoriasis and skin cancer studies, with the relevant citations.

## #34 — 摘要只保留大图景

原评论：Unclear and unwarranted here. you can explain in methods just big picture in the abstract

应用 A1。根据评论判断是在摘要，但导出缺少高亮，不能确定具体指哪一句。若线上高亮确实是双 GP 或 kernel 训练细节，可回复：

> I have kept the abstract focused on the contact problem, GP prediction, early stopping and robot correction. The separate amplitude and phase models and their training details are now left to Methods.

若高亮是别的内容，先核对，不要直接 resolve。

## #35 — 提前停止如何连到修正

原评论：If we predict an air-gap reliably, we do an early stop and make the correction …

应用 A1、I3–I4 后可回复：

> I have clarified the sequence. Scanning can stop when the contact estimate is sufficiently certain and stable. If the predicted gap also provides a reliable correction direction, the robot adjusts the probe and checks contact again.

说明：不能写成“只要预测有 gap 就一定旋转”，因为当前方法还需要可靠方向，且也能因接触充分而停止。

## #36 — 修正效果的百分比

原评论：We successfullly corrected with the early x% of of times.

应用 A1 后可回复：

> I have added the result: the estimated gap fraction decreased in 10 of 15 executed corrections (67%), and six reached the criterion for adequate contact. I have reported these separately so that gap reduction is not confused with reaching adequate contact.

说明：这个分母是全部 15 次已执行修正，不是“提前停止且修正”的联合子组。现有统计不能直接写成 early-stop correction success = 67%。

## #37 — 缩短扫描时间

原评论：We reuced scan time by x%

应用 A1 后可回复：

> I have added the timing result: scans that stopped early had a median duration of 35.9 s, 86% lower than the median for complete dense scans. The validation section also reports the 30% reduction relative to scans that completed the same 80-mm sparse path.

说明：这里比较的是记录组的中位扫描时间，不是配对试验、平均时间或整个测量与修正流程耗时。

## #38 — Unnecessary

原评论只有：Unnecessary

目前不能定位。A1 已删掉旧摘要的 kernel 训练细节和末尾重复总结，但不能由此认定这条已经处理。请在 Overleaf 看一下这条评论的高亮位置。

若它指的是旧摘要最后两句，应用 A1 后可回复：

> I have removed the final sentences, which repeated the method's purpose. The abstract now ends with the experimental results.

若它指的是另一句话，把那句发来即可补改；不需要重发整份 comments。

## #39 — 引言里的应用和引用

原评论：Add another sentence about the application maybe with the correct citations …

应用 I1、B1 后可回复：

> I have added clinical examples and citations for eczema, psoriasis and skin cancer. I also explain how THz imaging could help compare a lesion with surrounding skin when investigating cancer margins.

## #40 — 为什么接触质量重要

原评论：The sensor is a contact based sensor … It is sensititive to air gaps …

应用 I1–I2 后可回复：

> I have introduced the flat quartz window before discussing robot positioning. The text now explains that the measured THz response depends on pressure and can be distorted by gaps between the window and skin.

说明：只说本研究使用的探头是接触式，不把所有 THz sensing 都定义为必须接触。

## #41 — 用具体硬件取代抽象、冗长的描述

原评论：Still reads AI generated. Picobot adresses these by using a probe attached to a medical Kuka lbr arm …

应用 I1、S1 后可回复：

> I have rewritten this around the hardware: a THz probe mounted on a KUKA LBR Med arm, force feedback to maintain contact, and an internal XY stage to scan the window. I have cited the platform and imaging papers at these points.

## #42 — normal contact force 是什么

原评论：Still a little unclear. What is a normal contact force?

应用 I2、S2 后可回复：

> I have replaced this with “force along the probe axis” and explained that it acts perpendicular to the flat window. This also makes the distinction clearer: maintaining this force does not guarantee contact over the whole window.

## #43 — 补完整流程，再引出力和 THz

原评论：Explain the full pipeline. The surgeon marks the area of interest …

应用 I1–I3、S2 后可回复：

> I have reorganised this into the measurement sequence: clinical target selection, RGB-D pose estimation, approach, contact detection and force regulation. System Overview also explains the air reference used for the THz features. I then explain why the initial pose and transverse force do not always locate residual gaps. The ultrasound examples are cited before introducing force as an additional directional cue for THz prediction.

说明：没有照抄 “our setup was too sensitive”，因为目前证据支持的是横向力对间隙方向并不始终可靠，不足以证明“过高敏感度”就是原因。已有超声文献是结合图像信息与力控制，并非这个项目中同一型号传感器的直接性能对照。

## #44 — 两项贡献；markerless 放系统部分

原评论：No this needs a major rewrite … Contribution one is a prediction and early stop pipeline. And two is the feedback control …

应用 I4、S3 后可回复：

> I have separated the contributions into contact prediction with early stopping, and feedback correction of probe orientation. The markerless targeting implementation and its extension beyond facial sites are now described in System Overview. The timing result is linked to shorter contact scans, since total correction-cycle time was not measured.

说明：保留你的 markerless 实现与扩展归属，只调整它在故事里的位置；没有把这一部分改写成完全由前人完成。

## #45 — 床面、志愿者和医院数据分别验证什么

原评论：Rewrite, say we do quantitative evaluation on x hospital bed setup …

应用 I4 后可回复：

> I have separated the evaluation settings: 12 trials on the bed surface, 12 trials with two volunteers, and prediction tests on 132 archived hospital scans. The text also states that the hospital test used the trained model without retraining.

说明：是同一床面上的 12 次新接触试验，不是 12 个独立床面或 12 套平台；医院数据仍是回放检测，不是对患者实际执行了这套修正。
