# Overleaf 手动替换稿 · 2026-09-05

基于 2026-09-05 从 Overleaf 拉取的提交 `c669a5b2aa02d54973e9ff0d6d286fd59920ddef`。线上提交时间为 2026-09-03 17:41:21 UTC。
原始镜像位于 `/home/xg/Documents/TERABOTICS/paper_icra2027_overleaf`。本包只生成本地建议，没有推送、回复或 resolve 任何线上评论。

导出中有 31 个讨论串、32 条消息；`filesScanned=0`，所有 file 均为 `(unlocated)`，fragment/context/position 为空。
下面的正文位置由最新源文件和评论内容推断；行号、原文可核验，但不是导出工具恢复的评论锚点。

用法：先看每项原文，确认 Overleaf 中评论所指位置，在 Reviewing 模式按句或小段应用替换文字。
重复意见已合并，同一个 A1/I1 等块只应用一次。M4 与 E1 是同一张路线图的移动，需一起完成。
不要整篇覆盖文件。行号对应本次拉取快照；后续改动后以原文为定位依据。
完成后到 `02_comment_replies.md` 复制对应回复。回复中的完成时态仅在你实际应用修改后使用。

本轮主要改摘要、Introduction、系统说明与方法开头；保留 markerless 次要贡献。
意见 #4、#6、#14、#19、#29、#31 的对象无法从导出文件确定，回复文件分别给出核对提示。
其中 #4 的匿名审查仍未完成，不应直接 resolve。

## 替换目录

- A1：摘要：曲面接触问题 → GP → 提前停止 → 机器人修正 → 结果（`root.tex`，原始第 42 行）
- I1：解释 probe window、曲率与 THz 测量质量（`sections/01_introduction.tex`，原始第 15 行）
- I2：明确力反馈的来源及与超声探头修正的区别（`sections/01_introduction.tex`，原始第 25 行）
- I3：用统一的 complete dense scan 引出时间成本和 GP 空间预测（`sections/01_introduction.tex`，原始第 36 行）
- I4：先解释双通道，再串联 uncertainty、提前停止与倾转动作（`sections/01_introduction.tex`，原始第 47 行）
- I5：把机器人贡献聚焦为 when to stop 与 how to correct（`sections/01_introduction.tex`，原始第 56 行）
- S1：解释平台、力反馈和从选点到接触的过程（`sections/03_system.tex`，原始第 1 行）
- S2：解释 stable normal force、局部测量与提前停止（`sections/03_system.tex`，原始第 25 行）
- S3：图注明确 top/bottom row 指 Fig. 2，并补提前停止说明（`sections/03_system.tex`，原始第 34 行）
- S4：明确 markerless initializer 所在位置（`sections/03_system.tex`，原始第 44 行）
- S5：用 previous work 明确已有方法（`sections/03_system.tex`，原始第 60 行）
- S6：直接给出问题、输入和两类决策（`sections/03_system.tex`，原始第 63 行）
- M1：明确第三节是方法，按计算与控制顺序介绍（`sections/04_method.tex`，原始第 1 行）
- M2：用直接的标题介绍 amplitude 和 phase（`sections/04_method.tex`，原始第 10 行）
- M3：定义三种扫描用语与路径长度，首次描述路线时引图（`sections/04_method.tex`，原始第 48 行）
- M4：清楚描述路径选择的模拟与已有数据回放，并移动已有路线图（`sections/04_method.tex`，原始第 67 行）
- M5：解释 outer-in、inset、pitch、测量支持，减少术语堆叠（`sections/04_method.tex`，原始第 81 行）
- M6：区分 kernel optimization 与采集时的 GP inference（`sections/04_method.tex`，原始第 97 行）
- M7：把自监督说成从稀疏输入预测保留的密集信号，并定义公式符号（`sections/04_method.tex`，原始第 109 行）
- M8：给停止策略明确的小节名与可自动更新的引用（`sections/04_method.tex`，原始第 176 行）
- E1：删除验证节中的旧路线图环境，图已在 M4 移入方法（`sections/05_experiments.tex`，原始第 124 行）
- E2：同步实验开头的 kernel optimization 用语（`sections/05_experiments.tex`，原始第 4 行）
- E3：清理验证节残留 footprint（`sections/05_experiments.tex`，原始第 95 行）
- E4：让摘要中的时间优势有对应定义和数据范围（`sections/05_experiments.tex`，原始第 256 行）
- T1：保留段落中的扫描术语同步（`sections/04_method.tex`，原始第 220 行）
- T2：保留段落中的扫描术语同步（`sections/05_experiments.tex`，原始第 14 行）
- T3：保留段落中的扫描术语同步（`sections/05_experiments.tex`，原始第 189 行）
- T4：保留段落中的扫描术语同步（`sections/07_conclusion.tex`，原始第 11 行）

## A1 · 摘要：曲面接触问题 → GP → 提前停止 → 机器人修正 → 结果

文件：`root.tex`；快照起始行：42；对应意见：#1, #2, #3, #4, #5, #6, #7, #8。

摘要中重新定义 GP；正文 Introduction 也独立定义。86% 是两组已记录中位数的相对差，不是患者吞吐量或整套检查用时。保留 10/15，以免只展示成功案例。#4、#6 缺少高亮，需核对其具体对象。替换时保留 abstract 环境，在 Reviewing 模式分句应用。

原文（用来定位）：

```latex
\begin{abstract}
Reliable robotic terahertz (THz) skin sensing requires uniform contact between
the probe window and skin. 
RGB-D guidance and regulated normal force can bring
the probe into contact, but cannot reveal a residual air gap hidden within its
footprint. 
Although an additional distance or contact-imaging sensor could
measure this interface, we ask whether the THz transceiver already present can
assess its own contact and guide corrective reorientation. 
Our method reconstructs a spatial
contact-quality map from a short internal THz scan and uses it to decide whether
the contact is adequate or the probe orientation should be corrected. 
For a supported correction, the robot unloads and retracts the probe, reorients it,
re-establishes force-controlled contact, and verifies the interface. 
The loop extends the existing camera-guided robotic workflow without additional sensing
hardware. 
Across the current bed surface and human records, model-supported gap area
decreased in 10 of 15 executed corrections, with six ending below the
pre-specified 5\% supported-gap criterion. Genuinely shortened scans had a
median duration of 35.9~s versus 51.2~s for full-distance sparse scans. These
results demonstrate an efficient closed loop for improving THz probe contact
without additional sensing hardware.
\end{abstract}
```

替换为：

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
\end{abstract}
```

## I1 · 解释 probe window、曲率与 THz 测量质量

文件：`sections/01_introduction.tex`；快照起始行：15；对应意见：#3, #5, #9。

沿用线上最新稿新增的 Fig. 1 引用；这里具体指向已有图中的 quartz window。

原文（用来定位）：

```latex
Uniform normal load does not, however, guarantee uniform contact across the
22-mm probe window. The RGB-D normal is estimated before deformable skin is
loaded, so depth noise, local curvature, and deformation can leave one side of
the footprint open after the robot has detected contact. Window contact,
occlusion, and trapped air are known to alter reflected THz signals
\cite{Sun2018Occlusion,Karimi2025AirGaps}; the artifact can therefore be
confused with genuine tissue variation, which itself changes across body sites
\cite{Zaytsev2015SkinVariation}. The required quantity is the post-contact
spatial interface, which the external camera can no longer see.
```

替换为：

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
```

## I2 · 明确力反馈的来源及与超声探头修正的区别

文件：`sections/01_introduction.tex`；快照起始行：25；对应意见：#10。

复用已核查的 Chatelain 2017 与 Jiang 2020 引用。不会把两篇超声方法描述成仅凭力反馈就能完成所有方向的修正。

原文（用来定位）：

```latex
Axial force solves a different problem: it detects contact and regulates normal
load. We tested whether the transient transverse ($x$--$y$) force at first
contact also identifies the open side of a partially contacting probe. It is
occasionally informative, but neither sufficiently sensitive nor directionally
consistent to be a standalone air-gap sensor. Robotic ultrasound has used
modality-derived confidence and force feedback to improve probe orientation
\cite{Jiang2023Ultrasound,Chatelain2017Confidence,Jiang2020NormalPositioning}.
THz differs in one
important respect: the contact field is not available as a video-rate image but
must be sampled by the probe's internal XY stage.
```

替换为：

```latex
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

## I3 · 用统一的 complete dense scan 引出时间成本和 GP 空间预测

文件：`sections/01_introduction.tex`；快照起始行：36；对应意见：#11, #12, #13, #14, #28。

#14 只有问号，没有可恢复的指向。这里只按相邻评论重写了 GP 过渡，不把这一推断当作准确定位。重复测量指修正后重新采集，并不声称丢弃已有实验数据。

原文（用来定位）：

```latex
A complete dense zig-zag takes approximately five minutes because this stage
moves slowly, making exhaustive inspection impractical during an
acquisition. Adding a laser or another contact sensor would introduce hardware,
calibration, and line-of-sight constraints at the robotic end effector. We
instead ask whether a travel-limited subset of measurements from the existing
THz transceiver can reconstruct enough of the interface to decide both
\emph{whether} and \emph{how} the probe should be reoriented. This links the
problem to GP spatial sensing and informative path planning
\cite{Krause2008SensorPlacement,Marchant2014PathPlanning}, but adds a physical
contact decision and correction loop.
```

替换为：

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
```

## I4 · 先解释双通道，再串联 uncertainty、提前停止与倾转动作

文件：`sections/01_introduction.tex`；快照起始行：47；对应意见：#7, #15, #16, #17, #24。

统一总动作名称 probe orientation correction；lift 是其中的卸载步骤。force regulation 指恢复和保持轴向接触力，不将这两个不同的动作都叫 force correction。

原文（用来定位）：

```latex
Our solution samples the perimeter first, reconstructs continuous amplitude-
and phase-based contact-quality fields, and retains uncertainty so that
unvisited regions cannot generate an unsupported command. A confident gap
causes the robot to unload and retract the probe, apply a bounded orientation
update, re-establish the selected normal force, and verify contact again.
Retraction avoids sliding the loaded window laterally across skin. The loop is
integrated after a markerless RGB-D landing initializer, but its evidence comes
from the post-contact THz interface itself.
```

替换为：

```latex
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

## I5 · 把机器人贡献聚焦为 when to stop 与 how to correct

文件：`sections/01_introduction.tex`；快照起始行：56；对应意见：#18, #23。

保留你的 markerless 和面部以外目标选择贡献，但用一句话交代。这里不声称 GP 本身是一种全新的算法。

原文（用来定位）：

```latex
The primary contribution is a THz-native residual-contact method that combines
experimentally selected sparse sampling, masked self-supervised spatial
learning, uncertainty based decision conditions, and bounded physical correction without
additional sensing hardware. As a secondary contribution, we develop and
validate a markerless RGB-D target tracking and pose initialization pipeline
that removes fiducial marker and predefined facial landmark requirements,
extending the earlier face-specific workflow~\cite{Chakraborty2026Face} to
operator selected targets across accessible body regions.

We next identify where this residual-contact loop enters the existing PicoBot
acquisition.

```

替换为：

```latex
The main contribution is a method that connects GP prediction from sparse THz
measurements to two robot decisions: when to stop scanning and how to adjust
probe orientation. The stopping rule combines prediction uncertainty with
contact state and direction stability. The correction uses the estimated gap
distribution to select a bounded tilt, followed by a new contact assessment.
We evaluate scanning time and contact correction on a compliant bed surface
and two volunteers, and examine prediction on historical hospital measurements.
A secondary contribution is a markerless RGB-D target tracking and pose
initialization method for operator selected sites across accessible body
regions, extending the facial targeting scope of previous
work~\cite{Chakraborty2026Face}.

```

## S1 · 解释平台、力反馈和从选点到接触的过程

文件：`sections/03_system.tex`；快照起始行：1；对应意见：#19, #20, #21。

#19 的 kinematics 无原文位置，可能针对 wrench 或 pose。这里用 force and torque feedback 明确 wrench；如果高亮实际指向坐标变换，使用回复文件中的对应解释。measurement procedure 表示全流程，complete dense scan 专指完整扫描。

原文（用来定位）：

```latex
\section{System Overview and Residual-Contact Problem}

Experiments use PicoBot (Fig.~\ref{fig:setup}), which integrates a KUKA LBR Med
manipulator, an eye-in-hand RealSense D435i camera, a contact THz probe, robot
wrench feedback, and an XY stage that moves the THz spot within the probe
window~\cite{Dogra2025PicoBot}. The complete acquisition begins when an
operator selects a target in the RGB image. The target is reconstructed in 3-D
and converted to a normal-aligned robot pose; the manipulator then approaches,
detects initial contact from axial force, and regulates a chosen normal-force
setpoint within an operating range of 0--5~N. THz acquisition starts only after
this force-controlled contact is established.
```

替换为：

```latex
\section{System Overview and Problem Formulation}

Experiments use the previously reported PicoBot platform
(Fig.~\ref{fig:setup})~\cite{Dogra2025PicoBot}. It comprises a KUKA LBR Med
manipulator, a RealSense D435i camera mounted near the probe, force and torque
feedback, and a THz probe with an internal XY scanning stage. The stage moves
the THz measurement spot across the quartz window while the robot holds the
probe against the skin.

The measurement procedure starts when an operator selects a target in the RGB
image. Aligned depth provides its three-dimensional position, and a local
surface normal specifies the initial probe orientation. The robot approaches
this target, detects contact from the change in axial force, and uses the
existing force controller to maintain a selected contact force within the
0--5~N operating range. This force acts along the probe axis. The proposed
contact assessment starts once this load has been established.
```

## S2 · 解释 stable normal force、局部测量与提前停止

文件：`sections/03_system.tex`；快照起始行：25；对应意见：#20, #21, #24。

原文（用来定位）：

```latex
Fig.~\ref{fig:workflow} places the proposed loop inside this sequence. Stable
normal force marks the \emph{input} to our method, not evidence that the full
window is in contact. The internal stage first gathers a sparse diagnostic THz
prefix. A supported gap leads to reorientation and verification; adequate
contact releases the system to continue the intended THz measurement.
```

替换为：

```latex
Figure~\ref{fig:workflow} shows where contact assessment enters the measurement
procedure. With the robot maintaining the selected contact force, the internal
stage begins a sparse scan. The GP contact estimate is updated as each new
measurement arrives, and scanning can stop once uncertainty and decision
stability meet the conditions in Sec.~\ref{sec:stopping}. A reliable local gap
direction leads to probe orientation correction and another contact assessment.
When contact is adequate, the system proceeds with the intended tissue
measurement. Maintaining the axial force supplies the load for this procedure;
the THz measurements reveal how contact is distributed across the window.
```

## S3 · 图注明确 top/bottom row 指 Fig. 2，并补提前停止说明

文件：`sections/03_system.tex`；快照起始行：34；对应意见：#16, #20, #22。

本轮沿用已有流程图，图注补明 early stopping；没有声称已在图中新增停止判定节点。

原文（用来定位）：

```latex
\caption{End-to-end acquisition and residual-contact loop. The upper lane
    summarizes target selection, markerless pose initialization, axial contact
    detection, and regulation of the selected normal-force setpoint. The lower
    lane is the proposed THz-native verification: sparse acquisition supports a
    spatial contact map and uses measured support and uncertainty to decide
    whether to hold or correct; a
    commanded correction retracts, rotates, recontacts, and verifies.}
```

替换为：

```latex
\caption{Robot measurement procedure and THz contact assessment. The top row
shows target selection, markerless pose initialization, initial contact
detection, and regulation of the selected axial force. The bottom row shows
the proposed sparse scan, GP contact estimation, and probe orientation
correction. Scanning stops when the uncertainty and stability conditions in
Sec.~\ref{sec:stopping} are met. A correction lifts the probe, changes its
orientation, restores contact force, and repeats the contact assessment.}
```

## S4 · 明确 markerless initializer 所在位置

文件：`sections/03_system.tex`；快照起始行：44；对应意见：#22。

原文（用来定位）：

```latex
The upper lane uses a markerless initializer so that an accessible body target
does not require an adhesive marker or predefined facial landmark. The
operator clicks an RGB pixel and CoTracker3-Online follows it
```

替换为：

```latex
The markerless pose initialization step in Fig.~\ref{fig:workflow} allows an
operator to select an accessible body target without attaching a marker or
choosing a predefined facial landmark. The operator clicks an RGB pixel and
CoTracker3-Online follows it
```

## S5 · 用 previous work 明确已有方法

文件：`sections/03_system.tex`；快照起始行：60；对应意见：#23。

原文（用来定位）：

```latex
generalizes the earlier facial-landmark approach
```

替换为：

```latex
generalizes the previously reported method for facial targeting
```

## S6 · 直接给出问题、输入和两类决策

文件：`sections/03_system.tex`；快照起始行：63；对应意见：#25, #26。

原文（用来定位）：

```latex
The downstream interface problem can now be stated independently of how the
initial pose was obtained. Let
$\mathcal D_t=\{(\mathbf x_i,\mathbf y_i)\}_{i=1}^{N_t}$ be the observations
acquired along a route prefix at stage coordinate
$\mathbf x_i=[x_i,y_i]^\top$, where $\mathbf y_i$ contains two THz features. The
residual-contact problem is to infer an air-gap probability field and its
support, decide whether the direction is reliable enough to act on, and compute
a bounded roll and pitch update. ROS carries robot state and correction commands;
an HTTP/Flask bridge aligns THz stage coordinates with the tool frame and logs
every decision before and after correction.
```

替换为：

```latex
The problem addressed here is the delay in obtaining contact feedback for probe
positioning: a complete dense scan takes several minutes, while axial force
alone does not reveal the location of residual gaps. Given an initial pose and
a maintained contact force, the objective is to reduce the stage travel needed
to decide whether contact is adequate or a bounded orientation correction is
appropriate.

Let $\mathcal D_t=\{(\mathbf x_i,\mathbf y_i)\}_{i=1}^{N_t}$ denote the
measurements acquired so far, where $\mathbf x_i=[x_i,y_i]^\top$ is the stage
position and $\mathbf y_i$ contains the amplitude and phase features. The method
estimates the spatial contact field and its uncertainty from $\mathcal D_t$,
decides when to stop scanning, and selects a small roll and pitch update when
the estimated gap has a reliable correction direction. ROS transfers robot
state and commands; an HTTP/Flask bridge exchanges THz data and aligns stage
coordinates with the probe frame.
```

## M1 · 明确第三节是方法，按计算与控制顺序介绍

文件：`sections/04_method.tex`；快照起始行：1；对应意见：#26。

本方案保留第 II 节的平台和短篇幅姿态初始化，将 THz 信号、路线、GP、停止和修正统一置于 III Methods，避免改动现有所有小节编号。若评论明确要求把姿态算法也移入 Methods，可在下一轮结构压缩时一起移动。

原文（用来定位）：

```latex
\section{Sparse THz Contact Mapping and Correction}

Stable normal force is the starting condition for the proposed method, not
proof that the complete probe window touches skin. The method must first make
the hidden interface observable with the installed THz transceiver, then infer
only locally supported parts of the contact field, and finally distinguish a
detectable air-like response from one that can be reduced safely by tilting the
probe.

```

替换为：

```latex
\section{Methods}
\label{sec:methods}

Starting from the pose and contact load described in Sec.~II, the proposed
method estimates the contact field from sparse THz measurements, stops scanning
when the estimate is sufficiently stable, and uses a reliable local gap
direction to correct probe orientation. The following subsections describe
the THz features, scanning path, GP kernel optimization, stopping conditions,
and robot correction.

```

## M2 · 用直接的标题介绍 amplitude 和 phase

文件：`sections/04_method.tex`；快照起始行：10；对应意见：#15, #31。

原文（用来定位）：

```latex
\subsection{Dual-Feature THz Contact Field}
```

替换为：

```latex
\subsection{THz Features for Contact Estimation}
```

## M3 · 定义三种扫描用语与路径长度，首次描述路线时引图

文件：`sections/04_method.tex`；快照起始行：48；对应意见：#20, #27, #28, #29, #31。

图使用已在 Overleaf 中的 route_selection.pdf。M4 将它的 figure 环境移到方法部分；原图中的 200 mm 候选路径不等于 484.5 mm 完整扫描。

原文（用来定位）：

```latex
\subsection{Perimeter-First Sparse Acquisition}

The preceding PicoBot client inspected the $22\times22$-mm field with a full
22-line dense zig-zag, hereafter the \emph{dense raster}. A waveform can be
recorded rapidly, so its approximately five-minute wall time is dominated by
mechanical XY-stage travel. For route vertices $\mathbf x_1,\ldots,\mathbf
x_t$, we define scanned distance as the stage-polyline length
\begin{equation}
L_t=\sum_{i=2}^{t}\|\mathbf x_i-\mathbf x_{i-1}\|_2 .
\label{eq:path_length}
\end{equation}
It is neither the straight-line displacement to a target nor robot-arm travel;
nominal route lengths below exclude the stage move from home to the first
vertex. Even a near-coverage route spaced at approximately the 3-mm spot scale
requires about 200~mm, while the full dense raster traverses 484.5~mm. The
proposed method seeks enough local evidence for a contact decision and a
correction direction, allowing the stage to stop before complete electromagnetic
coverage.

```

替换为：

```latex
\subsection{Sparse Scanning Path}

We use \emph{complete dense scan} for the 22-line zig-zag covering the
$22\times22$-mm measurement field. Its approximately five-minute duration is
dominated by movement of the XY stage. A \emph{sparse scan} follows a shorter
path to assess contact; a \emph{scan prefix} is the part of this path already
measured when a decision is made. Figure~\ref{fig:route} shows the candidate
scanning patterns and the final sparse path.

For successive stage positions $\mathbf x_1,\ldots,\mathbf x_t$, the scanned
distance is the total length travelled along the path:
\begin{equation}
L_t=\sum_{i=2}^{t}\|\mathbf x_i-\mathbf x_{i-1}\|_2 .
\label{eq:path_length}
\end{equation}
Reported path lengths measure motion of the internal XY stage and exclude its
initial move to the first scan position. The complete dense scan requires
484.5~mm of travel. Even a path with spacing comparable to the 3-mm THz spot
requires about 200~mm to sample across the field. The proposed method therefore
uses local prediction to obtain a contact decision from a shorter path.

```

## M4 · 清楚描述路径选择的模拟与已有数据回放，并移动已有路线图

文件：`sections/04_method.tex`；快照起始行：67；对应意见：#27, #29, #30, #31。

需与 E1 配套：图从验证节移来，label 保持不变，只保留一份 figure 环境。移动环境不等于重新上传图片。

原文（用来定位）：

```latex
Route design preceded GP fitting in two explicit stages. First, 160 simulated
fields (20 each for good contact, a dry-only response, four edge-gap
directions, a central gap, and a global gap) exposed the ordering trade-off:
sampling the boundary first detects an edge-entering gap earlier but delays a
purely central gap. Second, five continuous candidate paths were replayed on
126 coded hospital dense rasters by sampling their already measured surfaces:
a perimeter-plus-zig-zag hybrid, two outer-in spirals with different overlap,
and 12- and 8-pass zig-zags.
The complete continuous field supplied an algorithmic reference for direction
and an evidence-weighted centroid, defined here as the spatial center of the
air-gap evidence. Candidates were compared after the same 200-mm stage budget.
This was retrospective path selection, not prospective clinical acquisition
and not manual air-gap ground truth.
```

替换为：

```latex
We selected the scanning path before optimizing the GP kernel parameters.
First, 160 simulated fields represented good contact, a response due to dryness,
gaps at four edges, a central gap, and a gap across most of the field, with 20
fields per case. These tests showed that visiting the boundary first finds an
edge gap sooner, while reaching a central gap later. We then compared five
candidate paths using 126 previously acquired hospital dense scans: a path
combining the perimeter and a zig-zag, two spirals progressing inward from the
boundary, and zig-zags with 12 or 8 passes. Measurements along each candidate
path were extracted from the stored scans. At the same 200-mm travel distance,
we compared the estimated gap direction and spatial center against the
corresponding complete field. The spatial center was calculated as a centroid
weighted by the strength of the gap evidence. This comparison selected the
sampling order for subsequent sparse scans.

\begin{figure}[t]
    \centering
    \includegraphics[width=\columnwidth]{route_selection.pdf}
    \caption{Scanning paths used in design and deployment. (a)--(b) Candidate
    zig-zag and perimeter first paths after 200~mm of travel; gray lines show
    the remaining path. Values report direction agreement and mean centroid
    offset over the 126 dense scans. (c) The final 80-mm sparse path, with
    4-mm spacing and a 4-mm inset from the measurement field boundary.}
    \label{fig:route}
\end{figure}
```

## M5 · 解释 outer-in、inset、pitch、测量支持，减少术语堆叠

文件：`sections/04_method.tex`；快照起始行：81；对应意见：#28, #29, #31。

原文（用来定位）：

```latex
A correctable partial gap usually enters from one side of the probe, motivating
the selected perimeter-first ordering. The 200-mm replay selected this
\emph{ordering}, not the final route geometry. We subsequently shortened its
deployed realization and inset it by 4~mm: if an edge-connected gap extends
inward, tracing the exact border is unnecessary for determining its side. This
assumption accelerates the targeted partial-gap case but does not guarantee that
every possible interior gap is observed.

The selected continuous rectangular outer-in route has 4-mm pitch and spans
$[-7,7]$~mm inside the full $[-11,11]$-mm field. Its nominal travel is 80~mm,
with 161 feature observations at 0.5-mm monitoring intervals. The 4-mm pitch
limits redundant travel at the spot scale, while posterior support records the
small regions that are not reached closely enough. This geometry defines the
retrospectively sampled context during training and the physical path during
deployment.

```

替换为：

```latex
A gap caused by probe tilt often begins at one side of the window. We therefore
use a path that starts near the boundary and proceeds inward. Following the
path comparison, we shortened the deployed path and placed its outermost loop
4~mm inside the measurement field. A gap extending inward from an edge can
then be detected without following the exact window border. Gaps confined to
unmeasured regions remain outside the scope of this contact decision.

The final rectangular path spans $[-7,7]$~mm within the full $[-11,11]$-mm
field and has 4-mm spacing between successive loops. Its total length is
80~mm, providing 161 observations at 0.5-mm intervals. The spacing reduces
repeated sampling of nearby positions. Only predictions within one THz spot
radius of acquired measurements can influence the contact decision, as defined
in Sec.~\ref{sec:stopping}. The same path is sampled from stored dense data for
kernel optimization and followed physically during robot experiments.

```

## M6 · 区分 kernel optimization 与采集时的 GP inference

文件：`sections/04_method.tex`；快照起始行：97；对应意见：#30, #31。

原文（用来定位）：

```latex
\subsection{Masked Self-Supervised Dual-GP Learning}
```

替换为：

```latex
\subsection{Self-Supervised GP Kernel Optimization}
```

## M7 · 把自监督说成从稀疏输入预测保留的密集信号，并定义公式符号

文件：`sections/04_method.tex`；快照起始行：109；对应意见：#30, #31。

保持原训练逻辑和 loss：先算 scalar features，再插值和提取路径。这里没有把阈值 mask 说成 GP 回归目标。

原文（用来定位）：

```latex
The training data flow is as follows. At every physically measured
dense-raster coordinate, we
first compute $e_A$ and $e_\phi$. Each scalar feature map---not its raw
waveforms---is then linearly interpolated to a $161\times161$ surface, with
nearest-neighbour fill only outside the measured convex hull. For scan $s$, the
161 values sampled from this surface along the selected route form context
$C_s$. During fitting, the same surface is queried on a $45\times45$ grid at
0.5-mm spacing. Linearly supported query locations farther than one spot
radius (1.5~mm) from every route sample form targets $T_{sb}$, divided into
$1.5$--$2.5$~mm, $2.5$--$4$~mm, and
$>4$~mm distance bands. Thus the same scan teaches each GP to predict a dense
continuous feature from a sparse route without a manually drawn binary mask.
Because route values were extracted retrospectively from interpolated dense
surfaces, this fit can inherit interpolation smoothing; it is masked
self-supervision, not a prospective sparse-acquisition test. In the later
hardware experiments, by contrast, the stage physically acquires only the
route prefix.

Independent anisotropic Mat\'ern-$5/2$ GPs model the two features
\cite{Rasmussen2006GPML},
\begin{equation}
e_j(\mathbf{x})\sim
\mathcal{GP}\!\left(m_j(\mathbf{x}),k_j(\mathbf{x},\mathbf{x}')\right),
\quad j\in\{A,\phi\}.
\end{equation}
For normalized target $\tilde e_{js}$, kernel parameters minimize the
off-route predictive loss
\begin{equation}
\begin{split}
\mathcal L_j=\Bigg[\frac1S\sum_{s=1}^S\frac1{|B_s|}
\sum_{b\in B_s}\frac1{|T_{sb}|} \qquad & \\
{}\times\sum_{\mathbf x\in T_{sb}}
\bigl(\mu_{j,\theta}(\mathbf x\mid C_s)-
\tilde e_{js}(\mathbf x)\bigr)^2&\Bigg]^{1/2}.
\end{split}
\label{eq:predictive_loss}
\end{equation}
Equal weight for each scan and each non-empty distance band prevents scans with
more valid pixels, or easy near-route targets, from dominating. A conditional
Gaussian likelihood subsequently calibrates the absolute predictive scale.
The same 32 scans supply route context and withheld spatial targets, so this is
masked spatial self-supervision; separate later acquisitions provide the
hardware evaluation.

```

替换为：

```latex
For each dense training scan, we first compute the amplitude and phase
features at every measured stage position. We interpolate each feature map to
a $161\times161$ surface and sample the selected sparse path on that surface.
These path samples provide the GP inputs during training. Values away from the
path are withheld from the inputs and used as prediction targets. The
supervision thus comes from the measured THz features themselves, without
requiring manually drawn air-gap labels.

Each feature is modelled by an independent GP with an anisotropic
Mat\'ern-$5/2$ kernel~\cite{Rasmussen2006GPML}:
\begin{equation}
e_j(\mathbf x)\sim\mathcal{GP}
\left(m_j(\mathbf x),k_j(\mathbf x,\mathbf x')\right),
\quad j\in\{A,\phi\}.
\end{equation}
For scan $s$, let $C_s$ contain the feature values sampled along the sparse
path. Prediction targets are queried on a $45\times45$ grid at 0.5-mm spacing,
restricted to locations supported by linear interpolation of the dense scan
and more than 1.5~mm from the path. Targets are grouped by their distance from
the path into $1.5$--$2.5$~mm, $2.5$--$4$~mm, and $>4$~mm bands.
Writing $T_{sb}$ for the targets in band $b$ and $B_s$ for the nonempty bands,
we optimize the kernel parameters $\theta$ to minimize
\begin{equation}
\begin{split}
\mathcal L_j=\Bigg[\frac1S\sum_{s=1}^S\frac1{|B_s|}
\sum_{b\in B_s}\frac1{|T_{sb}|}\qquad &\\
{}\times\sum_{\mathbf x\in T_{sb}}
\bigl(\mu_{j,\theta}(\mathbf x\mid C_s)-
\tilde e_{js}(\mathbf x)\bigr)^2&\Bigg]^{1/2},
\end{split}
\label{eq:predictive_loss}
\end{equation}
where $\tilde e_{js}$ is the normalized feature value from the dense scan.
Equal weighting of scans and distance bands prevents abundant nearby targets
from dominating the objective. A conditional Gaussian likelihood then
calibrates the predictive scale. The 32 dense scans supply both the sparse
inputs and the withheld targets for this self-supervised learning step.
During deployment, the learned kernel parameters are kept fixed and GP
regression updates the predicted field as the stage acquires new measurements.
Separate contact acquisitions are used for hardware validation.

```

## M8 · 给停止策略明确的小节名与可自动更新的引用

文件：`sections/04_method.tex`；快照起始行：176；对应意见：#16, #28。

原文（用来定位）：

```latex
\subsection{Progressive Reconstruction and Early Stopping}
```

替换为：

```latex
\subsection{Contact Prediction and Early Stopping}
\label{sec:stopping}
```

## E1 · 删除验证节中的旧路线图环境，图已在 M4 移入方法

文件：`sections/05_experiments.tex`；快照起始行：124；对应意见：#27。

只删除这一段 figure 环境；保留 route_selection.pdf 文件与验证节的路线结果分析。

原文（用来定位）：

```latex
\begin{figure}[t]
    \centering
    \includegraphics[width=\columnwidth]{route_selection.pdf}
    \caption{Route design before model fitting. (a)--(b) Candidate paths at
    equal 200-mm travel on 126 coded raster entries; gray segments were not
    yet acquired and in-panel pairs report direction agreement/mean centroid
    error. (c) The selected ordering deployed as the shorter 4-mm-inset,
    4-mm-pitch, nominal 80-mm route.}
    \label{fig:route}
\end{figure}
```

操作：删除上面这一段，不粘贴其他内容。

## E2 · 同步实验开头的 kernel optimization 用语

文件：`sections/05_experiments.tex`；快照起始行：4；对应意见：#30。

原文（用来定位）：

```latex
secondary camera-guided initializer, then select the route before fitting the
spatial model.
```

替换为：

```latex
secondary camera-guided initializer, then evaluate route selection and GP
kernel optimization.
```

## E3 · 清理验证节残留 footprint

文件：`sections/05_experiments.tex`；快照起始行：95；对应意见：#5。

原文（用来定位）：

```latex
to approximately 1.5~mm height change across the probe footprint.
```

替换为：

```latex
to approximately 1.5~mm height change across the probe window.
```

## E4 · 让摘要中的时间优势有对应定义和数据范围

文件：`sections/05_experiments.tex`；快照起始行：256；对应意见：#8, #11。

没有把 disabled early-stop 记录变成执行过 early stop；没有把非配对组间中位数差写成随机对照效果。

原文（用来定位）：

```latex
Early stopping is evaluated against completion of the same 80-mm route. Median
diagnostic time was 51.2~s for full-distance sparse scans and 35.9~s for the ten
shortened scans, a 30\% reduction. The dense 22-line raster traverses 484.5~mm
and required a median 252.9~s, so the shortened diagnostic reduced scan time by
86\%. Waveform acquisition is rapid; these gains primarily come from avoiding
mechanical stage travel.
```

替换为：

```latex
The recorded scans that stopped early had a median diagnostic duration of
35.9~s ($n=10$), compared with 51.2~s for scans that completed the same 80-mm
sparse path ($n=14$) and 252.9~s for complete dense scans ($n=11$). These
correspond to reductions of 30\% and 86\% between the recorded group medians.
The comparison describes scan duration in the collected datasets; total
examination time also includes positioning, correction, and tissue measurement.
Because waveform acquisition is rapid, reducing stage travel shortens the
delay before a contact decision and any subsequent correction.
```

## T1 · 保留段落中的扫描术语同步

文件：`sections/04_method.tex`；快照起始行：220；对应意见：#28。

只替换这一处；在 Overleaf 中逐项核对，不对已接受/待接受修订做盲目全局替换。

原文（用来定位）：

```latex
dense raster
```

替换为：

```latex
complete dense scan
```

## T2 · 保留段落中的扫描术语同步

文件：`sections/05_experiments.tex`；快照起始行：14；对应意见：#28。

只替换这一处；在 Overleaf 中逐项核对，不对已接受/待接受修订做盲目全局替换。

原文（用来定位）：

```latex
dense raster
```

替换为：

```latex
complete dense scan
```

## T3 · 保留段落中的扫描术语同步

文件：`sections/05_experiments.tex`；快照起始行：189；对应意见：#28。

只替换这一处；在 Overleaf 中逐项核对，不对已接受/待接受修订做盲目全局替换。

原文（用来定位）：

```latex
dense raster
```

替换为：

```latex
complete dense scan
```

## T4 · 保留段落中的扫描术语同步

文件：`sections/07_conclusion.tex`；快照起始行：11；对应意见：#28。

只替换这一处；在 Overleaf 中逐项核对，不对已接受/待接受修订做盲目全局替换。

原文（用来定位）：

```latex
full-distance sparse scans
```

替换为：

```latex
complete sparse scans
```
