# 按最新线上版本逐节替换

基于 Overleaf `13637f88496010abd48765599a4aea7aa8a57216`（2026-09-06 拉取）。这一版取代之前对实验与验证的零散 R/E 建议。它不替代你已经完成的引言和方法修改。

在 Track Changes 中按下面六块处理；每块可继续分成小段粘贴。保留已有评论供合作者复核。行号是快照行号，改动后以原文标题及开头定位。未推送或发布任何评论。

## V1 · Experiments and Validation

源文件：`sections/05_experiments.tex`，原始起始行 1。

实验开头：直接说明测试了哪些部分，不再使用 dependencies、bound 等抽象表述。

定位原文：

```latex
\section{Experiments and Validation}

Evaluation follows the dependencies of the method. We first bound the
secondary camera-guided initializer, then evaluate route selection and GP
kernel optimization. We next test the complete loop in separate contacts on the bed
surface used for development, examine transfer to heterogeneous hospital skin
```

替换范围：从这个标题开始，到下一个 `\subsection` 之前；V6 到文件末尾。块中的图表沿用原文件名和 label，不重复保留旧环境。

建议稿：

```latex
\section{Experiments and Validation}

The experiments evaluated initial pose estimation, the choice of scanning
path, and GP prediction. The complete contact assessment and correction
procedure was then tested on the bed surface and on two volunteers. Archived
hospital scans were used to examine contact detection on more varied skin
conditions.
```

## V2 · Data Roles and Protocol

源文件：`sections/05_experiments.tex`，原始起始行 10。

数据与流程：修正 dense/sparse 参考混淆，提前定义 gap fraction 和前后变化；保留伦理及数据重叠。

定位原文：

```latex
\subsection{Data Roles and Protocol}
\label{sec:protocol}

The data roles are separated in Table~\ref{tab:data_roles}. Route design used
126 hospital complete dense scan from 63 coded subject and acquisition groups. These
rasters were acquired at lesion-centred regions of interest (ROI) and healthy
```

替换范围：从这个标题开始，到下一个 `\subsection` 之前；V6 到文件末尾。块中的图表沿用原文件名和 label，不重复保留旧环境。

建议稿：

```latex
\subsection{Experimental Data and Procedure}
\label{sec:protocol}

Table~\ref{tab:data_roles} summarises the data used for development and
validation. Scanning paths were compared using 126 complete dense scans from
63 subject and acquisition groups. These hospital scans covered lesion-centred
regions of interest (ROI) and healthy control sites, as defined in the clinical
protocol~\cite{Young2025InVivo}. Each complete dense scan provided the reference
for comparing gap direction and centroid location along the candidate paths.

The GP kernels were trained on 32 dense scans of the bed surface, as described
in Sec.~III-C. After training, the kernel parameters, feature scales, force
prior coefficient, contact threshold, and decision conditions were kept
unchanged. Physical correction was evaluated in 12 separate trials on the same
bed surface. This tested the method on new contacts with the material used
for training.

Contact detection was also tested on 132 archived hospital scans from 70
subject and acquisition groups, without further kernel training or threshold
adjustment. Physical correction on skin was evaluated in 12 laboratory trials
with two volunteers. Measurements were taken at the volar forearm, cheek,
forehead, and medial lower leg, where curvature can leave part of the probe
window out of contact. Each trial recorded the initial contact map and the
decision to hold or adjust the probe. When a correction was made, contact was
measured again after the robot restored the 3-N load.

Correction was evaluated using the fraction $a$ of the supported region
classified as air-like. The supported region contains cells within 1.5~mm of
the scanned path, as defined in Sec.~\ref{sec:stopping}. A decrease in $a$ after
correction indicates improvement according to the THz estimate. The controller
treats $a<0.05$ as adequate contact. Reported reductions are the initial value
of $a$ minus its final value, so a negative reduction indicates an increase.

Appropriate informed consent was obtained from every laboratory participant
before measurement, and the study was approved by the Biomedical and
Scientific Research Ethics Committee (BSREC 26/23-24). Historical hospital
data were acquired within the TERABOTICS study under Health Research Authority
(HRA) and Health and Care Research Wales (HCRW) approval (IRAS 270335); all
patients had given informed consent before measurement.

\begin{table}[t]
\caption{Data used for development and validation. The hospital
datasets overlap and their scan counts should not be added.}
\label{tab:data_roles}
\centering
\small
\begin{tabular}{@{}>{\raggedright\arraybackslash}p{0.22\columnwidth}
                    >{\raggedright\arraybackslash}p{0.27\columnwidth}
                    >{\raggedright\arraybackslash}p{0.37\columnwidth}@{}}
\toprule
Study & Data & Purpose \\
\midrule
Pose estimation & 300 estimates on a hand phantom & Position and normal error \\
Path comparison & 126 dense scans, 63 groups & Select sampling order \\
GP training & 32 bed scans & Learn kernels from sparse inputs and dense targets \\
Bed correction & 12 trials & Test correction on new contacts \\
Hospital detection & 132 dense scans; 79 reviewed & Test detection on patient skin \\
Volunteer correction & 12 trials, 2 volunteers & Test correction on skin \\
\bottomrule
\end{tabular}
\end{table}
```

## V3 · Initializer, Route, and Spatial-Model Development

源文件：`sections/05_experiments.tex`，原始起始行 71。

姿态、路线和 GP：每项测试先讲设置与指标，再给结果。保留三种 centroid 比较的区别和训练表面重建的范围。

定位原文：

```latex
\subsection{Initializer, Route, and Spatial-Model Development}

The markerless initializer is evaluated first because it defines the pose from
which every residual-contact trial begins. As detailed in Sec.~II, a CoTracker
pixel is back-projected with aligned depth and the surrounding 3-D points give
the probe normal. Unlike the previous face-specific workflow, this construction
```

替换范围：从这个标题开始，到下一个 `\subsection` 之前；V6 到文件末尾。块中的图表沿用原文件名和 label，不重复保留旧环境。

建议稿：

```latex
\subsection{Initial Pose, Scanning Path, and GP Prediction}

Initial pose accuracy was measured using a rigid PLA hand phantom with five
targets defined in CAD. Each target was estimated 60 times at a camera
distance of approximately 350~mm. An 18.8-mm ArUco marker registered the CAD
frame to the camera frame for the reference measurement. The marker was not
an input to the pose estimator, which used the selected image point and local
depth data described in Sec.~II.

For target $i$, let $\mathbf p_i^{\rm CAD}$ and $\mathbf n_i^{\rm CAD}$ denote
its CAD position and surface normal. The marker-based transform gives
$\mathbf p_i^{\rm gt}=\mathbf R_C^M\mathbf p_i^{\rm CAD}+\mathbf t_C^M$ and
$\mathbf n_i^{\rm gt}=\mathbf R_C^M\mathbf n_i^{\rm CAD}$ in camera coordinates.
Position error is the distance from the estimated target to this reference;
normal error is the angle between the estimated and reference normals:
\begin{equation}
e_p=\|\widehat{\mathbf p}_i-\mathbf p_i^{\rm gt}\|_2,\quad
e_n=\cos^{-1}\!\left(\operatorname{clip}
(\widehat{\mathbf n}_i^\top\mathbf n_i^{\rm gt},-1,1)\right).
\end{equation}
Across 300 estimates, the mean position error was 3.84~mm and the mean normal
error was $3.91^\circ$. The mean normal error at individual targets ranged
from $3.21^\circ$ to $4.47^\circ$. A $4^\circ$ angular error produces a height
difference of approximately 1.5~mm across the 22-mm probe window. The
initializer therefore provides a starting pose, but contact still needs to be
checked after the probe is pressed against the surface.

Scanning paths were compared to identify gaps with less stage travel. The
160 simulated fields described in Sec.~III-B showed that paths starting near
the boundary reached edge gaps sooner, but reached central gaps later. Each
candidate path was then sampled from the 126 hospital dense scans. Direction
agreement was calculated as the percentage of scans for which the gap side
predicted along the path matched the side obtained from the complete field.
We also measured the distance between the two gap centroids. For this path
comparison, centroid positions were weighted by the strength of the gap
evidence. They differ from the cluster centroid used to check stability in
Eq.~\eqref{eq:centroid}.

Figure~\ref{fig:route} shows the compared paths. After 200~mm of stage travel,
the path starting near the perimeter gave 86.5\% direction agreement and a
mean centroid offset of 1.55~mm. The corresponding values for the 12-pass
zig-zag were 81.0\% and 1.82~mm. Although the confidence intervals for direction
agreement overlapped, the observed results favoured sampling near the
perimeter first. This order was used for the shorter 80-mm path in subsequent
experiments. The 12-pass candidate used here differs from the complete
22-line dense scan used for the timing comparison.

The same data were used to examine how the THz gap score changed with distance
within a scan. Correlation was 0.903 at separations of 0--0.75~mm, 0.499 at
2.5--3.5~mm, and 0.044 at 7--10~mm. It decreased to approximately $1/e$ at
4~mm. Nearby measurements therefore contain information about each other,
supporting local GP prediction. The much lower correlation at larger distances
also supports restricting contact decisions to cells close to the scanned
path.

GP reconstruction was evaluated on the 32 bed scans used for training. At
locations withheld from the sparse inputs, the mean normalized root mean
squared error was 0.756 for amplitude and 0.548 for phase. The nominal 95\%
prediction intervals contained 87.4\% and 95.1\% of the corresponding reference
values. These measurements describe reconstruction of the training surfaces;
the physical correction experiments used separate contacts.

Applying the contact threshold to the predicted maps gave an F1 score of 0.702
against the thresholded dense maps. F1 combines precision, the fraction of
predicted air-like cells also present in the reference, and recall, the
fraction of reference air-like cells recovered, using their harmonic mean.
The median offset between the largest gap centroids was 1.15~mm, calculated as
$\|\mathbf c_{\rm GP}^{\rm full}-\mathbf c_{\rm dense}\|_2$.
These comparisons used predictions across the full field, including cells
outside the supported region used by the controller.
```

## V4 · Closed-Loop Bed Surface Validation

源文件：`sections/05_experiments.tex`，原始起始行 138。

床面修正：把执行旋转、面积改善、达到阈值及旧探测器一致性分开解释。

定位原文：

```latex
\subsection{Closed-Loop Bed Surface Validation}

The first complete-loop test used 12 new contacts on the same compliant bed
surface. Seven maps supported a bounded correction. Four updates reduced the
supported gap area, three ended below the 5\% contact adequate boundary, and
the median absolute reduction was 0.0677. The remaining decisions held the
```

替换范围：从这个标题开始，到下一个 `\subsection` 之前；V6 到文件末尾。块中的图表沿用原文件名和 label，不重复保留旧环境。

建议稿：

```latex
\subsection{Contact Correction on the Bed Surface}

The complete correction procedure was first tested in 12 new trials on the
bed surface. The controller applied a rotation in seven trials. The estimated
gap fraction decreased in four of these trials, and three finished below the
5\% criterion for adequate contact. The median reduction in $a$ across the
seven corrections was 0.0677. In the other five trials, the probe was held in
position because contact was already adequate or the estimated gap did not
provide a clear correction direction.

For comparison, five bed trials also used the previous PicoBot contact check.
This check samples a square perimeter with a 7-mm half-width and reports a
gap if any sample satisfies Eq.~\eqref{eq:air_rule}. We refer to it as the
\emph{square scan}. It tests the perimeter without predicting the contact
inside it. Before correction, the two methods gave the same gap/no-gap
decision in four of the five paired trials. Their final decisions also agreed
in all three paired trials that included a rotation. These comparisons test
agreement with the previous detector; the reductions in $a$ evaluate the
contact change after correction.
```

## V5 · Transfer to Heterogeneous Hospital Skin

源文件：`sections/05_experiments.tex`，原始起始行 155。

医院检测：解释历史采样如何得到稀疏输入；不把回放输出写成在患者身上执行过的机器人动作。

定位原文：

```latex
\subsection{Transfer to Heterogeneous Hospital Skin}

\begin{figure*}[!t]
    \centering
    \includegraphics[width=0.99\textwidth]{hospital_case_study.pdf}
    \caption{Two hospital examples with clinical context and outputs from the
```

替换范围：从这个标题开始，到下一个 `\subsection` 之前；V6 到文件末尾。块中的图表沿用原文件名和 label，不重复保留旧环境。

建议稿：

```latex
\subsection{Contact Detection in Hospital Data}

\begin{figure*}[!t]
    \centering
    \includegraphics[width=0.99\textwidth]{hospital_case_study.pdf}
    \caption{Hospital contact examples and predictions using the kernels
    trained on the bed surface. (a)--(d) T065 healthy control on a curved
    forehead; the marked lesion ROI is visible below the contact site. The
    broad air-like response gives no single correction direction, and the
    replay returns a hold decision. (e) A side view of forehead contact,
    included for context. (f)--(h) T067 lesion ROI with a predicted local gap
    on the left. Sparse inputs were extracted from archived dense scans to
    approximate the 80-mm path. Kernels and thresholds were unchanged. The
    cyan plus marks the dense-map centroid and the yellow star the predicted
    centroid. The centroid in the broad-gap example describes its location,
    not a rotation command. Endoscope views are not registered to THz
    coordinates; centroid overlays are therefore confined to the THz maps.}
    \label{fig:hospital_cases}
\end{figure*}

Hospital scans were used to test whether the model trained on the bed surface
could detect gaps on patient skin. The 132 scans include curved, rough, dry,
and locally depressed surfaces, as well as lesions. These conditions affect
both probe contact and the THz response~\cite{Young2025InVivo}. For each
position on the sparse path, we selected the nearest recorded waveform within
one THz spot radius. The model was evaluated on these samples without further
training or adjustment of the decision conditions. No physical correction was
performed as part of this analysis.

Visual review of the THz maps, endoscope images, and external photographs
provided gap/no-gap labels for a subset of 79 scans. The model detected
83.3\% of the scans labelled as having a gap. Agreement with the review labels
was 54.4\%, compared with 41.8\% when the same threshold was applied directly
to the complete dense map. Among scans labelled as good contact, the
proportion correctly classified increased from 6.1\% to 36.7\%.
The GP improved overall agreement in this reviewed subset, although good
contacts were still frequently classified as gaps. The visual labels describe
each scan as a whole and do not provide a gap boundary at each THz position.

Two examples are shown in Fig.~\ref{fig:hospital_cases}. At the T065 control
site, the curved forehead produced a broad response with no clear side for
correction. The replay therefore returned a hold decision. At the T067 ROI,
the model identified a gap on the left, consistent with the reviewed
middle-left location. Its centroid was 1.09~mm from the centroid of the
largest air-like cluster in the dense map. The endoscope views provide visual
context, while this offset measures agreement between the two THz maps.
```

## V6 · Human Pilot and Aggregate Hardware Performance

源文件：`sections/05_experiments.tex`，原始起始行 204。

志愿者和时间：完整重写实验过程、配对检查、误差解释、时间比较、图表说明及总结。

定位原文：

```latex
\subsection{Human Pilot and Aggregate Hardware Performance}

\begin{figure*}[!t]
    \centering
    \includegraphics[width=0.98\textwidth]{validation_evidence_strip.pdf}\\[-1mm]
    \includegraphics[width=0.78\textwidth]{summary_metrics.pdf}
```

替换范围：从这个标题开始，到下一个 `\subsection` 之前；V6 到文件末尾。块中的图表沿用原文件名和 label，不重复保留旧环境。

建议稿：

```latex
\subsection{Volunteer Experiments and Scanning Time}

\begin{figure*}[!t]
    \centering
    \includegraphics[width=0.98\textwidth]{validation_evidence_strip.pdf}\\[-1mm]
    \includegraphics[width=0.78\textwidth]{summary_metrics.pdf}
    \caption{Experimental setup, contact examples, and robot trial results.
    (a) Bed surface used for GP training and separate correction trials.
    (b),(d) Representative photographs showing a visible gap and complete
    contact. (c),(e) Maps from one successful facial correction, for which
    the supported gap fraction $a$ decreased from .111 to 0. The photographs
    illustrate the two contact conditions and are not matched measurements
    of this map pair. Blue, gray, and orange denote contact, uncertainty,
    and an air-like response; $u$ is the uncertain fraction within the
    supported region. (f) Recorded scan durations. (g) All 15 executed
    correction trials. The blue band marks $a<.05$, the controller's
    criterion for adequate contact.}
    \label{fig:evaluation}
\end{figure*}

Physical correction on skin was evaluated in 12 trials with two volunteers.
Eight trials led to a rotation. The estimated gap fraction decreased in six
of these trials, and three finished below 5\%. The median reduction in $a$
across the eight corrections was 0.2335. In three further trials, contact was
already adequate and the robot held position; the square scan gave the same
decision. In the remaining trial, a gap was detected but the fitted plane did
not provide a reliable direction, so no rotation was applied. Contact was
reassessed under the 3-N load, using the same criterion as the bed trials.

The square scan was run in all 12 volunteer trials and the final five bed
trials. Before correction, its decision agreed with the proposed method in
16 of 17 paired checks (94.1\%; 95\% binomial interval 73.0--99.0\%). For
local gaps, centroid positions from both methods were transformed to the
same THz coordinate frame. Their offset was calculated as
\begin{equation}
E_{\rm square}=\|\mathbf c_{\rm GP}^{\rm THz}
-\mathbf c_{\rm square}^{\rm THz}\|_2 .
\end{equation}
Across four paired local-gap cases, the median offset was 1.11~mm. The
interquartile range, from the 25th to the 75th percentile, was 0.56--1.96~mm.
The median is about 37\% of the 3-mm THz spot diameter. This is agreement
between detectors, not an independent measurement of the true gap location.
After rotation, all 11 paired final gap/no-gap decisions agreed.

Scanning time was evaluated by comparing scans that stopped early with scans
that completed the same 80-mm path. The ten shortened scans took a median of
35.9~s, compared with 51.2~s for the 14 complete sparse scans. Eleven complete
dense scans took a median of 252.9~s. The early-stop group median was therefore
30\% lower than the complete sparse group and 86\% lower than the dense group
(Fig.~\ref{fig:evaluation}(f)). These are comparisons between recorded groups,
not paired timing measurements. Waveform acquisition is rapid, so the shorter
times mainly reflect less XY-stage travel. They describe scanning time, not
the duration of positioning, correction, and the full tissue examination.

\begin{table}[t]
\caption{Contact correction results. Reduced gap and final adequate
contact are reported among trials with an executed rotation. Adequate contact
means $a<0.05$. Square agreement refers to paired gap/no-gap checks before
correction.}
\label{tab:hardware_summary}
\centering
\small
\setlength{\tabcolsep}{3pt}
\begin{tabular}{@{}lcccc@{}}
\toprule
Surface & Trials & \shortstack{Reduced\\gap} &
\shortstack{Final\\adequate} & \shortstack{Square\\agreement} \\
\midrule
Bed & 12 & 4/7 & 3/7 & 4/5 \\
Skin & 12 & 6/8 & 3/8 & 12/12 \\
\bottomrule
\end{tabular}
\end{table}

Results from both surfaces are summarised in Table~\ref{tab:hardware_summary}
and Fig.~\ref{fig:evaluation}(g). Ten of the 15 correction trials reduced the
estimated gap fraction. Six finished below 5\% after the 3-N load was restored;
four others improved contact without reaching this threshold. For the six
below-threshold contacts, final $a$ ranged from 0 to 0.041 on the bed and from
0 to 0.00125 on skin. All four of these contacts with a paired square scan had
no air-like samples on the square path. The experiments demonstrate contact
improvement in both settings using the existing THz probe. They also show
that a contact decision can be obtained with less stage travel than a complete
dense scan.

\FloatBarrier
```

## C1 · 可选：让结论与新验证段一致

源文件：`sections/07_conclusion.tex`。原结论仍是之前的密集句式，建议同时更换。没有增加新结果，预览 PDF 使用了此版本。

```latex
\section{Conclusion}

This paper presented a method for detecting and correcting air gaps using the
THz sensor already installed in PicoBot. Separate GPs predict amplitude and
phase from sparse measurements. The predictions and their uncertainty are
used to decide when scanning can stop. When a local gap has a clear correction
direction, the robot lifts the probe, adjusts its orientation, restores contact
force, and measures contact again.

The estimated gap area decreased in 10 of 15 correction trials on the bed
surface and two volunteers, with six reaching the criterion for adequate
contact. Scans that stopped early took a median of 35.9~s, compared with
51.2~s for complete sparse scans and 252.9~s for complete dense scans in the
recorded groups. Testing on archived hospital data also improved agreement
with visual contact labels over direct thresholding, although false gap
decisions remained common. The markerless initializer extends target selection
beyond facial landmarks to accessible body sites. These results show that the
existing probe can provide faster contact feedback and guide robot correction
without an additional contact sensor.
```
