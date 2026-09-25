# 逐条英文回复草稿 · 2026-09-05

编号与原始评论导出的 #1–#31 完全一致；保留 thread ID 便于核对。所有回复均为草稿，尚未提交。先应用对应替换，再回复；标为待核对的条目需要查看原线程高亮。定位置信度仅是依据文本的判断。

## #1 · Junlei Hu · 01/09/2026, 19:34:26

Thread: `6a971ab272472f4e6c000001`

对应替换：A1；定位判断：较高。

> It's a bit weird to introduce the research question in a way like this... Not necessary to mention the distance/contact-imaging sensors here. It's better to say the abnormal skin surface is not flat, right?

英文回复：

```text
The abstract now starts with skin curvature and surface irregularities as the cause of residual contact gaps. I have removed the comparison with additional distance and contact imaging sensors and framed the question around obtaining contact feedback before a complete scan.
```

## #2 · Junlei Hu · 01/09/2026, 19:38:57

Thread: `6a971bc126debd3f02000001`

对应替换：A1, I3, I5；定位判断：较高。

> It is not suitable to write your method/contribution in an engineering way. The concepts, technical terms. like GP should be mentioned here. It doesn't match the research question aforementioned.

英文回复：

```text
I have made the technical contribution explicit: GP regression predicts the spatial contact field, its uncertainty and decision stability determine early stopping, and the estimated gap direction guides robot orientation correction.
```

## #3 · Junlei Hu · 01/09/2026, 19:41:33

Thread: `6a971c5ded95a027ec000001`

对应替换：A1, I1；定位判断：中等。

> add: and will influcence the THz imaging quanlity.

英文回复：

```text
I have added that residual gaps distort the measured THz response and can degrade image quality or confound its interpretation.
```

## #4 · Junlei Hu · 01/09/2026, 19:43:11

Thread: `6a971cbfa812b6707a000001`

对应替换：A1, I5；定位判断：待核对。

> Not good to say it here. Also notice the RAS anonymous policy.

给你的说明：高亮丢失。可能针对摘要平台句、身份信息或其他内容。A1 只能处理摘要措辞，不能算完成匿名审查。请核对高亮；不要把本条标为 fully addressed。

英文回复：

```text
I agree that the abstract should focus on the method and findings. I have removed the platform integration sentence there and described previous work through citations in the main text. The submission version will also need a separate check of identifying text, figures, and study details under the RAS double-anonymous rules.
```

## #5 · tribhi · 02/09/2026, 17:43:59

Thread: `6a98524f1bdb6574c2000001`

对应替换：A1, I1, E3；定位判断：较高。

> Footprint is a wierd word to use here. What is the technically correct word?

英文回复：

```text
I have replaced 'footprint' with 'probe window' or 'interface between the window and skin', depending on the sentence, and added a pointer to the quartz window in Fig. 1(b).
```

## #6 · tribhi · 02/09/2026, 17:45:03

Thread: `6a98528fae9c9c3c2d000001`

对应替换：A1；定位判断：待核对。

> Not necessary to mention here. Belongs in the discussion section

给你的说明：高亮丢失，无法知道应移入 discussion 的究竟是哪一句。下面回复只适用于高亮指向额外传感器比较/平台整合时；如果指向其他内容，先不发送。

英文回复：

```text
I have removed the additional-sensor comparison and the platform integration detail from the abstract so that it focuses on the problem, GP method, and results.
```

## #7 · tribhi · 02/09/2026, 17:45:49

Thread: `6a9852bdae33cc2089000001`

对应替换：A1, I4, S2；定位判断：较高。

> Supported correction? What does that mean?

> You want describe the process more clearly. the robot tried to make contact. We do a sparse scan, and find if there is a gap and then do the force correction

英文回复：

```text
I have rewritten the sequence explicitly: establish contact, perform a sparse THz scan, estimate the gap, lift and tilt the probe when a reliable local direction is available, restore contact force, and reassess contact. I have also removed the undefined phrase 'supported correction'.
```

## #8 · tribhi · 02/09/2026, 17:48:30

Thread: `6a98535e12287922b0000001`

对应替换：A1, E4；定位判断：较高。

> The redaer doesnt know the metrics or the specifics of the setup yet.
Just say how much on average you can reduce the scan time. And what that means in a clinical context. how much more patients etc. you can see with it.
It should be about your broader impact

英文回复：

```text
I have simplified the abstract to report the scan-time reduction and its practical meaning: a shorter delay before contact assessment and correction. The 86% figure compares recorded median scan durations. I have not converted this into patients per session because total examination time was not measured.
```

## #9 · tribhi · 02/09/2026, 18:36:40

Thread: `6a985ea7cfb12d4211000001`

对应替换：I1；定位判断：较高。

> Maybe point out in a figure. The reader doesnt know the probe window

英文回复：

```text
I have defined the flat quartz window at its first introduction and explicitly referred the reader to Fig. 1(b), where the window is labelled.
```

## #10 · tribhi · 02/09/2026, 18:38:06

Thread: `6a985efeee36902a55000001`

对应替换：I2, S1；定位判断：较高。

> You mean from the force sensor. Exaplin better, and pull refernces of papers that do this force correction and then explain the difference in our setup

英文回复：

```text
I have clarified that this is the force and torque feedback available on the robot. I now explain how axial force establishes and maintains contact, cite ultrasound work combining image confidence and force measurements for orientation control, and distinguish the sequential spatial acquisition required by our THz stage.
```

## #11 · tribhi · 02/09/2026, 19:02:24

Thread: `6a9864b0eb2d4060f4000001`

对应替换：I3, E4；定位判断：较高。

> Better to say. So we have to wait this long before we can evaluate where the airgap is and then we scarp that reading and have a take a new one with correction for air-gap made.

英文回复：

```text
I have explained the delay directly: waiting for a complete scan postpones gap identification, and correction requires a new measurement at the adjusted pose. This motivates assessing contact and deciding on correction earlier.
```

## #12 · tribhi · 02/09/2026, 19:03:17

Thread: `6a9864e5ff667f6f11000001`

对应替换：A1, I3；定位判断：较高。

> Gaussian Process (GP). This is the first mention of it cannot abbreviate

英文回复：

```text
Gaussian process (GP) is now expanded at first use in the abstract and again at first use in the main text.
```

## #13 · tribhi · 02/09/2026, 19:03:44

Thread: `6a9865000ba5094a26000001`

对应替换：I3；定位判断：较高。

> We solve this spatial prediction problem as a Gaussian Process

英文回复：

```text
I now state directly that we formulate contact mapping as a spatial prediction problem using GP regression, and explain the local correlation that makes this prediction possible.
```

## #14 · tribhi · 02/09/2026, 19:04:04

Thread: `6a986513db58904cdc000001`

对应替换：I3；定位判断：待核对。

> ?

给你的说明：只有问号，没有可恢复的对象。建议在原线程用下面回复确认；不能把 I3 推断成确定答案。

英文回复：

```text
I have rewritten the transition to state the spatial prediction problem and explain how GP prediction supports both early stopping and probe orientation correction. Could you confirm whether this addresses the phrase you marked?
```

## #15 · tribhi · 02/09/2026, 19:04:45

Thread: `6a98653dd28dac3a7f000001`

对应替换：I4, M2；定位判断：较高。

> Explain first that the amplitude and phase are important to predict the airgap from the ThZ data.

英文回复：

```text
I have introduced amplitude and phase as complementary indicators of an air gap before describing the two GPs and their combined contact estimate.
```

## #16 · tribhi · 02/09/2026, 19:26:18

Thread: `6a986a4a0c966b3aaa000001`

对应替换：I4, S2, S3, M8；定位判断：较高。

> Say we use the uncertainty bounds from our Gaussian process to select a stopping criterion.

英文回复：

```text
I have made the stopping logic explicit in the overview: the GP uncertainty bounds are used together with stability of the contact state and gap direction to decide when scanning can stop. The numerical conditions remain in the Methods section.
```

## #17 · tribhi · 02/09/2026, 19:27:04

Thread: `6a986a78a2518b6378000001`

对应替换：A1, I4, S3；定位判断：较高。

> Retraction? Be consistent with terminology? I think force correction is a better word

英文回复：

```text
I have standardized the overall action as 'probe orientation correction' and described lifting, tilting, and restoring contact force as its steps. Lifting is needed to avoid sliding the loaded window over skin; force regulation is the separate step that restores and maintains the contact load.
```

## #18 · tribhi · 02/09/2026, 19:28:38

Thread: `6a986ad6cee4172538000001`

对应替换：I5, M1；定位判断：较高。

> Is it? I thought the contributions were the early stopping pipeline. You can elaborate on that but this does not sounds like a robotics contribution. And looks AI generated.

英文回复：

```text
I have rewritten the contribution around the robot decisions enabled by the method: when to stop the stage and how to correct probe orientation from incomplete THz measurements. The markerless initializer is retained as a short secondary contribution.
```

## #19 · tribhi · 03/09/2026, 18:28:05

Thread: `6a99ae258da5cf1fc4000001`

对应替换：S1, S6；定位判断：待核对。

> Do you mean kinematics?

给你的说明：只有 kinematics 提问，没有高亮。下面回复适用于指向 wrench feedback 的情况；若指向三维姿态生成，改用下方备用回复。

英文回复：

```text
Here I mean the measured force and torque at the probe, so I have replaced 'wrench feedback' with 'force and torque feedback'. The target pose computation and coordinate transformation are described separately.
```

如果高亮指向 pose generation/坐标变换，使用这个备用回复：

```text
Here I mean geometric target pose estimation: the RGB-D point gives the target position, the local surface normal specifies its orientation, and hand-eye calibration transforms the pose into robot coordinates. I have stated these steps explicitly to distinguish them from the robot kinematics used to execute the motion.
```

## #20 · tribhi · 03/09/2026, 18:29:17

Thread: `6a99ae6d53ce5f2766000001`

对应替换：S1, S2, M3；定位判断：较高。

> Explain what that means? Maybe a block diagram, complete acquisition means full reading, our proposed method does partial acquisition and early stop.
Decide what terms to use and be consistent for the rest of the paper

英文回复：

```text
I have replaced 'complete acquisition' with 'measurement procedure' for the overall workflow. I now use 'complete dense scan' for the full zig-zag, 'sparse scan' for the shorter diagnostic path, and 'scan prefix' for the part acquired so far. The workflow description explicitly includes early stopping.
```

## #21 · tribhi · 03/09/2026, 18:32:55

Thread: `6a99af478617df194f000001`

对应替换：S1, S2；定位判断：较高。

> What is stable normal force. Where is it coming from. the reader does not know

英文回复：

```text
I have defined this as the axial contact force maintained by the existing robot force controller after initial contact. The text now gives its direction and selected operating range before introducing THz contact assessment.
```

## #22 · tribhi · 03/09/2026, 18:33:31

Thread: `6a99af6b4d583d66c7000001`

对应替换：S3, S4；定位判断：较高。

> The upper lane of what? Unclear wording

英文回复：

```text
I have replaced the standalone 'upper lane' wording with the named markerless pose initialization step in Fig. 2. The caption now explicitly refers to the top and bottom rows of that figure.
```

## #23 · tribhi · 03/09/2026, 18:34:42

Thread: `6a99afb110f17427c1000001`

对应替换：I5, S5；定位判断：中等。

> earlier? Previously established maybe?

英文回复：

```text
I have replaced 'earlier' with 'previously reported' and kept the reference immediately next to the method being discussed.
```

## #24 · tribhi · 03/09/2026, 18:35:22

Thread: `6a99afd924ab163049000001`

对应替换：A1, I4, S2；定位判断：较高。

> What does that mean? What is a supported airgap. tehse terms need to defined before using and then used consistently.

英文回复：

```text
I have removed 'supported gap' from the introductory workflow. The text now says that a local gap requires a reliable correction direction. The precise definition of measurement support is introduced later, together with the GP decision rule.
```

## #25 · tribhi · 03/09/2026, 18:36:21

Thread: `6a99b01524a0323af6000001`

对应替换：I3, S6；定位判断：较高。

> Is this the problem statement. At some point in the paper we need deifne the problem statement is the long scanning time and no feedbaclk for airgaps in probe position

英文回复：

```text
I have made the problem statement explicit: complete spatial scans are slow, and axial force alone does not provide the gap location needed for probe positioning. The method seeks enough contact information to stop scanning and select a bounded orientation correction.
```

## #26 · tribhi · 03/09/2026, 18:37:26

Thread: `6a99b0569da60a01d4000001`

对应替换：S6, M1；定位判断：中等。

> I would make these subsections of the general methods section so I can understand that now your contribution begins

英文回复：

```text
I have marked the start of the proposed method with a Methods section and grouped the THz features, sparse path, GP kernel optimization, early stopping, and correction under it. The preceding section now defines the platform, initialization, and problem inputs.
```

## #27 · tribhi · 03/09/2026, 18:38:06

Thread: `6a99b07ed934de73ce000001`

对应替换：M3, M4, E1；定位判断：较高。

> Description of the scan patterns needs a figure

英文回复：

```text
I have moved the existing scanning-path figure to the Methods section and cited it when the patterns are first introduced. The caption distinguishes the 200-mm candidate-path comparison from the final 80-mm deployed path.
```

## #28 · tribhi · 03/09/2026, 18:38:36

Thread: `6a99b09cf3d20325c9000001`

对应替换：M3, M5, E4；定位判断：较高。

> Use complete acquisition or this. Be consistent

英文回复：

```text
I have standardized the scan terminology and defined it at the start of the path subsection. In particular, a complete dense scan and completion of the shorter sparse path are now named separately, so the early-stopping comparison is clear.
```

## #29 · tribhi · 03/09/2026, 18:39:23

Thread: `6a99b0caafa84a53d7000001`

对应替换：M3, M4, M5；定位判断：待核对。

> Unclear what you are trying to say

给你的说明：Unclear 没有对象。按相邻评论推测位于路径长度/选择段；请核对后再用下面回复。

英文回复：

```text
I have rewritten this passage to describe the actual stage path, what its length measures, how candidate paths were compared, and how the final shorter path was obtained.
```

## #30 · tribhi · 03/09/2026, 18:40:31

Thread: `6a99b10ffbca585e7c000001`

对应替换：M4, M6, M7, E2；定位判断：较高。

> Fitting? We do kernel tuning and GP regression inference. Fitting is only loosely correct

英文回复：

```text
I have replaced the loose 'GP fitting' description with 'GP kernel optimization' for the training stage. I also explain separately that deployment uses the learned kernels for GP regression as new measurements arrive.
```

## #31 · tribhi · 03/09/2026, 18:41:19

Thread: `6a99b13f02b13266a7000001`

对应替换：M2, M3, M5, M6, M7；定位判断：待核对。

> SO MANY TERMS. What does it mean?

给你的说明：SO MANY TERMS 没有对象。按顺序推测涉及方法开头/路线/训练；替换包已有统一简化，但请核对实际高亮。

英文回复：

```text
I have simplified the subsection names and introduced each quantity through its physical meaning before using the term. The training description now starts with sparse inputs and withheld dense measurements, followed by the definition of self-supervised kernel optimization.
```

