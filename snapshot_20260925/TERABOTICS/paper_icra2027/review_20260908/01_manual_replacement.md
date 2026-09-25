# 9 月 8 日：手动替换稿

基于最新 Overleaf `a87fa95`，提交时间 2026-09-08T11:05:56+00:00。

这一版取代此前对摘要和引言的修改建议；第三节起的现有方法、实验、图表和结论保留。请打开 Overleaf Track Changes，只替换下面指定范围。不要上传整份预览源码覆盖协作者的修改。

推荐顺序：先追加 B1 参考文献，再应用 A1、I1–I4、S1–S3。每段的查找锚点来自此次拉取版本。若线上已再修改，先比对原文，不强行替换。

## A1 — 摘要：临床目的、问题、方法、两个结果

文件：`root.tex`。对应新增评论：#32, #33, #34, #35, #36, #37, #38。

保留 GP，移出双 GP、kernel 学习细节。10/15 写成间隙比例减小；86% 明确是已记录扫描组的中位耗时差，不是整次检查或机器人修正耗时。

需要替换的原文：

```latex
\begin{abstract}
Robotic terahertz (THz) skin sensing requires consistent contact between the
probe window and skin. Skin curvature and surface irregularities can leave
residual air gaps after initial contact, distorting the measured THz response.
Detecting these gaps with a complete scan is slow because acquisition is
dominated by motion of the internal scanning stage. We propose a method that
uses Gaussian process (GP) regression to predict contact quality from sparse
THz measurements and guide probe orientation correction. Two GPs predict
amplitude and phase features, with kernel parameters learned through
self-supervised reconstruction of dense training scans. During contact
assessment, GP uncertainty and the stability of the estimated gap determine
when scanning can stop. For a local gap with a reliable correction direction,
the robot lifts the probe, adjusts its orientation, restores the contact force,
and reassesses contact. Across bed surface and volunteer experiments,
the predicted gap area decreased in 10 of 15 executed corrections. Scans that
stopped early had a median duration of 35.9~s, 86\% below the median duration
of complete dense scans in the recorded datasets. The method uses the installed
THz sensor to provide contact feedback for robot correction and reduces the
delay before contact can be reassessed.
```

替换文本：

```latex
\begin{abstract}
Terahertz (THz) sensing is being investigated for non-invasive assessment of
skin conditions, including skin cancer. The probe window must remain in
contact with the skin, but curvature and surface irregularities can leave
air gaps that distort the THz response. Detecting
these gaps with a complete scan is slow because the probe's internal XY stage
moves slowly. We use Gaussian process regression to reconstruct a contact
quality map from sparse measurements acquired by the installed THz sensor,
without adding sensing hardware. Scanning stops when the predicted contact
state is sufficiently certain and stable. If a local gap has a reliable
correction direction, the robot lifts the probe, adjusts its orientation,
and restores contact before checking again. In experiments on a compliant bed
surface and two volunteers, the estimated gap fraction decreased in 10 of
15 corrections (67\%), with six reaching the criterion for adequate contact.
Scans that stopped early took a median of 35.9~s, 86\% lower than the median
duration of complete dense scans in the recorded groups.
```

## I1 — 临床用途与 PicoBot 硬件

文件：`sections/01_introduction.tex`。对应新增评论：#33, #39, #40, #41。

用已有临床研究具体说明 eczema、psoriasis、skin cancer，再说明接触式探头的压力和间隙问题。补充 PicoBot 成像扩展的直接引用。

需要替换的原文：

```latex
Terahertz (THz) radiation is non-ionizing and strongly sensitive to tissue
water, making it promising for in-vivo assessment of hydration-dependent skin
conditions~\cite{Young2024Skin}. Contact measurements are nevertheless highly
sensitive to probe pose and pressure~\cite{Wang2018Pressure}. Handheld probes
therefore exhibit tremor, pose drift, load variation during the required
acquisition, and will influence the THz imaging quality.
PicoBot, as shown in Fig.~\ref{fig:setup},  addressed these limitations by combining a robot, RGB-D
perception, and force-controlled contact, producing substantially more stable
THz measurements than handheld operation~\cite{Dogra2025PicoBot}.
```

替换文本：

```latex
Terahertz (THz) radiation is non-ionizing and sensitive to water content,
making it useful for studying skin hydration. Clinical studies have measured
differences between healthy skin and skin affected by eczema, psoriasis,
or cancer~\cite{Young2024Skin,Young2025InVivo}. These findings motivate the
development of THz sensing for assessing skin conditions and monitoring
treatment. Imaging could also help compare a lesion with the surrounding skin
when investigating skin cancer margins~\cite{Young2025PicoBotImaging}.
This requires repeatable measurements across the area of interest.

The THz probe used here measures skin through a flat quartz window pressed
against the surface. Its response depends on contact pressure, and air gaps
between the window and skin can distort the reflected signal
\cite{Wang2018Pressure,Karimi2025AirGaps}.
Handheld measurements are affected by small movements and changes in applied
force. PicoBot addresses these problems by mounting the THz probe on a
KUKA LBR Med robotic arm and using force feedback to maintain contact
\cite{Dogra2025PicoBot}. An internal XY stage moves the measurement spot
across the window while the robot holds the probe in place
\cite{Young2025PicoBotImaging}, as shown in Fig.~\ref{fig:setup}.
```

## I2 — 从选点到接触，再说明为什么需要 THz 反馈

文件：`sections/01_introduction.tex`。对应新增评论：#40, #42, #43。

第一次出现 ROI/control 就解释并引用。解释表面法向和轴向力；只说横向力并不总能指出间隙位置，不把它写成完全无用。

需要替换的原文：

```latex
The probe has a flat quartz window that contacts the skin
(Fig.~\ref{fig:setup}(b)). Maintaining a normal contact force does not ensure
contact across the full 22-mm window. The surface normal is estimated from
RGB-D data before the skin is loaded; local curvature, depth error, and skin
deformation can therefore leave gaps between the window and skin after contact
has been detected. These gaps alter the reflected THz signal and can degrade
the resulting image or confound its interpretation
\cite{Sun2018Occlusion,Karimi2025AirGaps,Zaytsev2015SkinVariation}.
Contact must therefore be assessed within the window while the probe is loaded,
where the external camera cannot directly observe the interface.

The force feedback available on the robot detects initial contact and maintains
the selected load along the probe axis. Transverse force components can also
provide a cue to uneven contact, but their direction was not consistently
informative in our measurements. Related work in robotic ultrasound uses
image confidence and force measurements to adjust probe orientation
\cite{Chatelain2017Confidence,Jiang2020NormalPositioning}.
In the present THz system, spatial contact information is acquired sequentially
by an internal XY stage. Obtaining feedback for orientation correction therefore
requires a decision about how much of the interface to scan.
```

替换文本：

```latex
For clinical measurements, a clinician identifies the lesion region of
interest (ROI) and a healthy control site~\cite{Young2025InVivo}.
The operator selects the target in the RGB image. Depth data provide its
position and the local surface normal, which is the direction perpendicular
to the skin surface. The robot uses this estimate to approach the target,
detects contact, and maintains the selected force along the probe axis.
This force is perpendicular to the flat window, but it does not guarantee
contact across the whole window. The pose is estimated before the skin is
pressed, so local curvature, depth error, and skin deformation can leave
residual gaps. Once the probe is in contact, the external camera cannot
directly inspect the interface beneath it.

We also examined whether the transverse force components, acting parallel to
the window, could indicate which side was out of contact. Related work in
robotic ultrasound combines force measurements with image feedback to improve
probe orientation~\cite{Chatelain2017Confidence,Jiang2020NormalPositioning}.
In our measurements, transverse force sometimes indicated uneven contact,
but did not consistently identify the gap location. We therefore use it as
an additional directional cue when it is reliable and obtain spatial contact
information from the THz measurements themselves.
```

## I3 — 从扫描耗时引出 GP 预测

文件：`sections/01_introduction.tex`。对应新增评论：#32, #35, #43。

明确完整扫描指 22-line zig-zag。将为什么慢、为什么需要预测、GP 能利用什么信息连成一段；幅相和训练细节留给方法。

需要替换的原文：

```latex
A complete dense scan follows a zig-zag path across the measurement field and
takes approximately five minutes because the XY stage moves slowly. Waiting
for this scan delays identification of an air gap. If contact then requires
correction, measurements must be repeated at the corrected pose. Our objective
is to obtain enough spatial contact information to guide robot reorientation
before completing the dense scan.

We formulate this spatial prediction problem using Gaussian process (GP)
regression. Measurements at nearby positions are correlated because the THz
beam samples a finite area and a gap can extend across several positions.
The GP uses these local correlations to predict the contact field and quantify
its uncertainty as measurements arrive. This builds on GP methods for spatial
sensing and informative path planning
\cite{Rasmussen2006GPML,Krause2008SensorPlacement,Marchant2014PathPlanning}.
Here, the prediction must support both a stopping decision for the scanning
stage and an orientation correction for the robot.

Amplitude and phase features provide complementary evidence of an air gap in
the THz signal. We model them with separate GPs and combine their predictions
to estimate contact quality. The stage follows a sparse path beginning near
the window boundary, where a gap caused by probe tilt is likely to appear.
GP uncertainty bounds and the stability of the estimated contact state determine
when the scan can stop. A local gap with a reliable direction then triggers
probe orientation correction: the robot lifts the probe away from the skin,
applies a bounded tilt, restores the selected contact force, and repeats the
contact assessment. Lifting before tilting avoids sliding the loaded window
across the skin.
```

替换文本：

```latex
Collecting this information takes time. A complete dense scan follows a
22-line zig-zag across the measurement field and takes approximately five
minutes, mainly because of the slow XY stage. If a gap is found, the probe
must be repositioned and contact checked again. We aim to obtain enough
information for this decision before completing the scan. Nearby THz
measurements can describe the same gap because the beam samples a finite
area and a gap can extend across several positions. Gaussian process (GP)
regression uses this spatial correlation to predict unmeasured locations and
estimate uncertainty~\cite{Rasmussen2006GPML}. GP prediction has also been
used to select informative measurements in spatial sensing and path planning
\cite{Krause2008SensorPlacement,Marchant2014PathPlanning}.
```

## I4 — 两项主要贡献与验证范围

文件：`sections/01_introduction.tex`。对应新增评论：#44, #45。

将预测/提前停止和反馈修正分为两点。区分床面 12 次、两位志愿者共 12 次，以及医院数据回放；markerless 工作移到 S3 并保留本研究实现的归属。

需要替换的原文：

```latex
The main contribution is a method that uses sparse THz measurements to decide
when to stop scanning and how to correct probe orientation. We also developed
a markerless RGB-D initializer for operator selected targets beyond the facial
sites considered in previous work~\cite{Chakraborty2026Face}.
We evaluated scanning time and physical contact correction on a compliant bed
surface and two volunteers. We separately tested contact detection on archived
hospital scans using the kernels learned from the bed surface.
```

替换文本：

```latex
We make two main contributions:
\begin{enumerate}
    \item A contact prediction and early stopping method that reconstructs
    local contact quality from sparse THz measurements. It uses prediction
    uncertainty and the stability of the contact estimate to decide when
    enough of the path has been scanned.
    \item A feedback correction procedure that uses the estimated gap location
    to adjust probe orientation and then checks contact again. The robot
    lifts the probe before tilting to avoid dragging the loaded window
    across the skin.
\end{enumerate}
Both use the sensing hardware already installed in PicoBot. We evaluated the
complete procedure in 12 trials on a compliant bed surface and 12 trials with
two volunteers. Separately, we tested contact prediction on 132 archived
hospital scans without retraining the model. The experiments measure scanning
time, agreement with the previous contact detector, and the change in
estimated gap area after correction.
```

## S1 — 系统硬件：补充扫描探头的来源

文件：`sections/03_system.tex`。对应新增评论：#40, #41。

保留原有系统描述，只补充直接介绍内部 XY stage 的文献。

需要替换的原文：

```latex
Experiments use the previously reported PicoBot platform
(Fig.~\ref{fig:setup})~\cite{Dogra2025PicoBot}. It comprises a KUKA LBR Med
manipulator, a RealSense D435i camera mounted near the probe, force and torque
feedback, and a THz probe with an internal XY scanning stage. The stage moves
the THz measurement spot across the quartz window while the robot holds the
probe against the skin.
```

替换文本：

```latex
Experiments use the previously reported PicoBot platform
(Fig.~\ref{fig:setup})~\cite{Dogra2025PicoBot,Young2025PicoBotImaging}. It comprises a KUKA LBR Med
manipulator, a RealSense D435i camera mounted near the probe, force and torque
feedback, and a THz probe with an internal XY scanning stage. The stage moves
the THz measurement spot across the quartz window while the robot holds the
probe against the skin.
```

## S2 — 操作流程：补充空气参考，解释轴向力

文件：`sections/03_system.tex`。对应新增评论：#42, #43。

THz 空气参考与相机到机器人手眼标定是两件事；此处只说明已核对的空气参考和接触流程，不增加未经核对的石英贴合 baseline 或统一等待时长。

需要替换的原文：

```latex
The measurement procedure starts when an operator selects a target in the RGB
image. Aligned depth provides its three-dimensional position, and a local
surface normal specifies the initial probe orientation. The robot approaches
this target, detects contact from the change in axial force, and uses the
existing force controller to maintain a selected contact force within the
0--5~N operating range. This force acts along the probe axis. The proposed
contact assessment starts once this load has been established.
```

替换文本：

```latex
Before skin measurements, a THz reference is acquired with air against the
quartz window. Skin waveforms are compared with this reference to compute the
features described in Sec.~\ref{sec:methods}. For clinical measurements, the
clinician identifies the lesion ROI and a healthy control site. The operator
selects the target in the RGB image. Aligned depth provides its
three-dimensional position, and a local surface normal specifies the initial
probe orientation. The robot approaches the target, detects contact from the
change in axial force, and uses the existing force controller to maintain a
selected force within the 0--5~N operating range. Axial force acts along the
probe axis, perpendicular to the window; the correction experiments used
3~N. The proposed contact assessment starts once this load has been
established.
```

## S3 — 保留 markerless 和身体部位扩展的工作归属

文件：`sections/03_system.tex`。对应新增评论：#44。

不再把姿态初始化列为第三个主要 air-gap 贡献，但明确写 we implemented，不把你的实现归给前作。后面的计算步骤和验证保持不变。

需要替换的原文：

```latex
The markerless pose initialization step in Fig.~\ref{fig:workflow} allows an
operator to select an accessible body target without attaching a marker or
choosing a predefined facial landmark. The operator clicks an RGB pixel and
CoTracker3-Online follows it
\cite{Karaev2025CoTracker3}. Aligned depth $d$ back-projects pixel $(u,v)$ as
\begin{equation}
\mathbf p_c=d[(u-c_x)/f_x,\;(v-c_y)/f_y,\;1]^\top .
\end{equation}
```

替换文本：

```latex
To initialise the probe pose, we implemented markerless target selection
and tracking for accessible body sites beyond the facial targets considered
in previous work~\cite{Chakraborty2026Face}. This lets an operator select a
target without attaching a marker or choosing a predefined facial landmark.
The operator clicks an RGB pixel and CoTracker3-Online follows it
\cite{Karaev2025CoTracker3}. Aligned depth $d$ back-projects pixel $(u,v)$ as
\begin{equation}
\mathbf p_c=d[(u-c_x)/f_x,\;(v-c_y)/f_y,\;1]^\top .
\end{equation}
```

## B1 — 追加一条已核对的参考文献

文件：`references.bib`。对应新增评论：#39, #40, #41。

这是 PicoBot 从单点到 XY-stage 成像的论文，不是你之前提供的皮肤癌患者论文；两篇分别承担硬件与临床背景引用。

追加到参考文献文件末尾，不删除原有条目。

替换文本：

```bibtex
@article{Young2025PicoBotImaging,
  author  = {Jacob J. Young and Agrima Agarwal and Benjamin G. Page and
             Anubhav Dogra and Arturo I. Hernandez-Serrano and
             Joseph Hardwicke and Emma Pickwell-MacPherson},
  title   = {Robotically Controlled Terahertz Probe for In Vivo Skin
             Evaluation: Imaging with the {PicoBot}},
  journal = {Journal of Infrared, Millimeter, and Terahertz Waves},
  volume  = {46},
  pages   = {36},
  year    = {2025},
  doi     = {10.1007/s10762-025-01055-7}
}
```

