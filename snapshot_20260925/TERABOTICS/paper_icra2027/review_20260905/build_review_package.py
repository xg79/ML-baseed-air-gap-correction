"""Prepare manual Overleaf edits against the authenticated 2026-09-05 snapshot.

The Overleaf checkout is read only. Outputs are review artifacts, never pushed.
"""
from pathlib import Path
import csv
import difflib
import hashlib
import json
import re
import subprocess

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "paper_icra2027_overleaf"
EXPORT = Path("/home/xg/Downloads/overleaf_comments_ICRA_2027_2026-09-05T11-04-18-523Z.json")
EXPECTED = "c669a5b2aa02d54973e9ff0d6d286fd59920ddef"
commit = subprocess.check_output(["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True).strip()
assert commit == EXPECTED, "Source revision changed: recheck all anchors before regenerating."
data = json.loads(EXPORT.read_text())
originals = {str(p.relative_to(SOURCE)): p.read_text() for p in SOURCE.rglob("*.tex")}
edits = []


def edit(code, file, start, end, new, title, comments, note=""):
    text = originals[file]
    assert text.count(start) == 1, (code, "start is not unique")
    lo = text.index(start)
    if end is None:
        hi = lo + len(start)
    else:
        assert text.count(end) == 1, (code, "end is not unique")
        hi = text.index(end, lo) + len(end)
    old = text[lo:hi]
    replacement = new.strip()
    if replacement and old.endswith("\n"):
        replacement += "\n"
    edits.append(dict(id=code, file=file, start=lo, end=hi,
                      line=text.count("\n", 0, lo) + 1,
                      old=old, new=replacement, title=title,
                      comments=comments, note=note))


edit("A1", "root.tex", r"\begin{abstract}", r"\end{abstract}", r"""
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
""", "摘要：曲面接触问题 → GP → 提前停止 → 机器人修正 → 结果", list(range(1, 9)),
"摘要中重新定义 GP；正文 Introduction 也独立定义。86% 是两组已记录中位数的相对差，不是患者吞吐量或整套检查用时。保留 10/15，以免只展示成功案例。#4、#6 缺少高亮，需核对其具体对象。替换时保留 abstract 环境，在 Reviewing 模式分句应用。")

edit("I1", "sections/01_introduction.tex", "Uniform normal load does not, however,", "spatial interface, which the external camera can no longer see.", r"""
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
""", "解释 probe window、曲率与 THz 测量质量", [3, 5, 9],
"沿用线上最新稿新增的 Fig. 1 引用；这里具体指向已有图中的 quartz window。")

edit("I2", "sections/01_introduction.tex", "Axial force solves a different problem:", "must be sampled by the probe's internal XY stage.", r"""
The force feedback available on the robot detects initial contact and maintains
the selected load along the probe axis. Transverse force components can also
provide a cue to uneven contact, but their direction was not consistently
informative in our measurements. Related work in robotic ultrasound uses
image confidence and force measurements to adjust probe orientation
\cite{Chatelain2017Confidence,Jiang2020NormalPositioning}.
In the present THz system, spatial contact information is acquired sequentially
by an internal XY stage. Obtaining feedback for orientation correction therefore
requires a decision about how much of the interface to scan.
""", "明确力反馈的来源及与超声探头修正的区别", [10],
"复用已核查的 Chatelain 2017 与 Jiang 2020 引用。不会把两篇超声方法描述成仅凭力反馈就能完成所有方向的修正。")

edit("I3", "sections/01_introduction.tex", "A complete dense zig-zag takes", "contact decision and correction loop.", r"""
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
""", "用统一的 complete dense scan 引出时间成本和 GP 空间预测", [11, 12, 13, 14, 28],
"#14 只有问号，没有可恢复的指向。这里只按相邻评论重写了 GP 过渡，不把这一推断当作准确定位。重复测量指修正后重新采集，并不声称丢弃已有实验数据。")

edit("I4", "sections/01_introduction.tex", "Our solution samples the perimeter first,", "from the post-contact THz interface itself.", r"""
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
""", "先解释双通道，再串联 uncertainty、提前停止与倾转动作", [7, 15, 16, 17, 24],
"统一总动作名称 probe orientation correction；lift 是其中的卸载步骤。force regulation 指恢复和保持轴向接触力，不将这两个不同的动作都叫 force correction。")

edit("I5", "sections/01_introduction.tex", "The primary contribution is", "acquisition.\n", r"""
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
""", "把机器人贡献聚焦为 when to stop 与 how to correct", [18, 23],
"保留你的 markerless 和面部以外目标选择贡献，但用一句话交代。这里不声称 GP 本身是一种全新的算法。")

edit("S1", "sections/03_system.tex", r"\section{System Overview and Residual-Contact Problem}", "this force-controlled contact is established.", r"""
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
""", "解释平台、力反馈和从选点到接触的过程", [19, 20, 21],
"#19 的 kinematics 无原文位置，可能针对 wrench 或 pose。这里用 force and torque feedback 明确 wrench；如果高亮实际指向坐标变换，使用回复文件中的对应解释。measurement procedure 表示全流程，complete dense scan 专指完整扫描。")

edit("S2", "sections/03_system.tex", "Fig.~\\ref{fig:workflow} places", "contact releases the system to continue the intended THz measurement.", r"""
Figure~\ref{fig:workflow} shows where contact assessment enters the measurement
procedure. With the robot maintaining the selected contact force, the internal
stage begins a sparse scan. The GP contact estimate is updated as each new
measurement arrives, and scanning can stop once uncertainty and decision
stability meet the conditions in Sec.~\ref{sec:stopping}. A reliable local gap
direction leads to probe orientation correction and another contact assessment.
When contact is adequate, the system proceeds with the intended tissue
measurement. Maintaining the axial force supplies the load for this procedure;
the THz measurements reveal how contact is distributed across the window.
""", "解释 stable normal force、局部测量与提前停止", [20, 21, 24])

edit("S3", "sections/03_system.tex", r"\caption{End-to-end acquisition and residual-contact loop.", "commanded correction retracts, rotates, recontacts, and verifies.}", r"""
\caption{Robot measurement procedure and THz contact assessment. The top row
shows target selection, markerless pose initialization, initial contact
detection, and regulation of the selected axial force. The bottom row shows
the proposed sparse scan, GP contact estimation, and probe orientation
correction. Scanning stops when the uncertainty and stability conditions in
Sec.~\ref{sec:stopping} are met. A correction lifts the probe, changes its
orientation, restores contact force, and repeats the contact assessment.}
""", "图注明确 top/bottom row 指 Fig. 2，并补提前停止说明", [16, 20, 22],
"本轮沿用已有流程图，图注补明 early stopping；没有声称已在图中新增停止判定节点。")

edit("S4", "sections/03_system.tex", "The upper lane uses a markerless initializer", "operator clicks an RGB pixel and CoTracker3-Online follows it", r"""
The markerless pose initialization step in Fig.~\ref{fig:workflow} allows an
operator to select an accessible body target without attaching a marker or
choosing a predefined facial landmark. The operator clicks an RGB pixel and
CoTracker3-Online follows it
""", "明确 markerless initializer 所在位置", [22])

edit("S5", "sections/03_system.tex", "generalizes the earlier facial-landmark approach", None,
"generalizes the previously reported method for facial targeting", "用 previous work 明确已有方法", [23])

edit("S6", "sections/03_system.tex", "The downstream interface problem can now be stated", "every decision before and after correction.", r"""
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
""", "直接给出问题、输入和两类决策", [25, 26])

edit("M1", "sections/04_method.tex", r"\section{Sparse THz Contact Mapping and Correction}", "probe.\n", r"""
\section{Methods}
\label{sec:methods}

Starting from the pose and contact load described in Sec.~II, the proposed
method estimates the contact field from sparse THz measurements, stops scanning
when the estimate is sufficiently stable, and uses a reliable local gap
direction to correct probe orientation. The following subsections describe
the THz features, scanning path, GP kernel optimization, stopping conditions,
and robot correction.
""", "明确第三节是方法，按计算与控制顺序介绍", [26],
"本方案保留第 II 节的平台和短篇幅姿态初始化，将 THz 信号、路线、GP、停止和修正统一置于 III Methods，避免改动现有所有小节编号。若评论明确要求把姿态算法也移入 Methods，可在下一轮结构压缩时一起移动。")

edit("M2", "sections/04_method.tex", r"\subsection{Dual-Feature THz Contact Field}", None,
r"\subsection{THz Features for Contact Estimation}", "用直接的标题介绍 amplitude 和 phase", [15, 31])

edit("M3", "sections/04_method.tex", r"\subsection{Perimeter-First Sparse Acquisition}", "coverage.\n", r"""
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
""", "定义三种扫描用语与路径长度，首次描述路线时引图", [20, 27, 28, 29, 31],
"图使用已在 Overleaf 中的 route_selection.pdf。M4 将它的 figure 环境移到方法部分；原图中的 200 mm 候选路径不等于 484.5 mm 完整扫描。")

edit("M4", "sections/04_method.tex", "Route design preceded GP fitting in two explicit stages.", "and not manual air-gap ground truth.", r"""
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
""", "清楚描述路径选择的模拟与已有数据回放，并移动已有路线图", [27, 29, 30, 31],
"需与 E1 配套：图从验证节移来，label 保持不变，只保留一份 figure 环境。移动环境不等于重新上传图片。")

edit("M5", "sections/04_method.tex", "A correctable partial gap usually enters", "deployment.\n", r"""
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
""", "解释 outer-in、inset、pitch、测量支持，减少术语堆叠", [28, 29, 31])

edit("M6", "sections/04_method.tex", r"\subsection{Masked Self-Supervised Dual-GP Learning}", None,
r"\subsection{Self-Supervised GP Kernel Optimization}", "区分 kernel optimization 与采集时的 GP inference", [30, 31])

edit("M7", "sections/04_method.tex", "The training data flow is as follows.", "hardware evaluation.\n", r"""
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
""", "把自监督说成从稀疏输入预测保留的密集信号，并定义公式符号", [30, 31],
"保持原训练逻辑和 loss：先算 scalar features，再插值和提取路径。这里没有把阈值 mask 说成 GP 回归目标。")

edit("M8", "sections/04_method.tex", r"\subsection{Progressive Reconstruction and Early Stopping}", None,
r"\subsection{Contact Prediction and Early Stopping}" + "\n" + r"\label{sec:stopping}",
"给停止策略明确的小节名与可自动更新的引用", [16, 28])

edit("E1", "sections/05_experiments.tex", "\\begin{figure}[t]\n    \\centering\n    \\includegraphics[width=\\columnwidth]{route_selection.pdf}",
"\\label{fig:route}\n\\end{figure}", "", "删除验证节中的旧路线图环境，图已在 M4 移入方法", [27],
"只删除这一段 figure 环境；保留 route_selection.pdf 文件与验证节的路线结果分析。")

edit("E2", "sections/05_experiments.tex", "secondary camera-guided initializer, then select the route before fitting the\nspatial model.", None,
"secondary camera-guided initializer, then evaluate route selection and GP\nkernel optimization.", "同步实验开头的 kernel optimization 用语", [30])

edit("E3", "sections/05_experiments.tex", "to approximately 1.5~mm height change across the probe footprint.", None,
"to approximately 1.5~mm height change across the probe window.", "清理验证节残留 footprint", [5])

edit("E4", "sections/05_experiments.tex", "Early stopping is evaluated against completion of the same 80-mm route.",
"mechanical stage travel.", r"""
The recorded scans that stopped early had a median diagnostic duration of
35.9~s ($n=10$), compared with 51.2~s for scans that completed the same 80-mm
sparse path ($n=14$) and 252.9~s for complete dense scans ($n=11$). These
correspond to reductions of 30\% and 86\% between the recorded group medians.
The comparison describes scan duration in the collected datasets; total
examination time also includes positioning, correction, and tissue measurement.
Because waveform acquisition is rapid, reducing stage travel shortens the
delay before a contact decision and any subsequent correction.
""", "让摘要中的时间优势有对应定义和数据范围", [8, 11],
"没有把 disabled early-stop 记录变成执行过 early stop；没有把非配对组间中位数差写成随机对照效果。")

# Keep a single spelling for complete-field diagnostic acquisition in the
# retained manuscript without altering formulas or file names.
for file in ("sections/04_method.tex", "sections/05_experiments.tex", "sections/07_conclusion.tex"):
    text = originals[file]
    replacements = [("dense raster", "complete dense scan"), ("dense-raster", "dense scan"),
                    ("full-distance sparse scans", "complete sparse scans"),
                    ("full-distance 80-mm sparse scans", "complete 80-mm sparse scans")]
    for old, new in replacements:
        for match in re.finditer(re.escape(old), text):
            lo, hi = match.span()
            if any(e["file"] == file and lo < e["end"] and hi > e["start"] for e in edits):
                continue
            edits.append(dict(id=f"T{sum(e['id'].startswith('T') for e in edits)+1}",
                              file=file, start=lo, end=hi,
                              line=text.count("\n", 0, lo)+1, old=old, new=new,
                              title="保留段落中的扫描术语同步", comments=[28],
                              note="只替换这一处；在 Overleaf 中逐项核对，不对已接受/待接受修订做盲目全局替换。"))

# Each reply is a draft to post AFTER applying its linked edits.
replies = [
(["A1"], "较高", "The abstract now starts with skin curvature and surface irregularities as the cause of residual contact gaps. I have removed the comparison with additional distance and contact imaging sensors and framed the question around obtaining contact feedback before a complete scan."),
(["A1", "I3", "I5"], "较高", "I have made the technical contribution explicit: GP regression predicts the spatial contact field, its uncertainty and decision stability determine early stopping, and the estimated gap direction guides robot orientation correction."),
(["A1", "I1"], "中等", "I have added that residual gaps distort the measured THz response and can degrade image quality or confound its interpretation."),
(["A1", "I5"], "待核对", "I agree that the abstract should focus on the method and findings. I have removed the platform integration sentence there and described previous work through citations in the main text. The submission version will also need a separate check of identifying text, figures, and study details under the RAS double-anonymous rules."),
(["A1", "I1", "E3"], "较高", "I have replaced 'footprint' with 'probe window' or 'interface between the window and skin', depending on the sentence, and added a pointer to the quartz window in Fig. 1(b)."),
(["A1"], "待核对", "I have removed the additional-sensor comparison and the platform integration detail from the abstract so that it focuses on the problem, GP method, and results."),
(["A1", "I4", "S2"], "较高", "I have rewritten the sequence explicitly: establish contact, perform a sparse THz scan, estimate the gap, lift and tilt the probe when a reliable local direction is available, restore contact force, and reassess contact. I have also removed the undefined phrase 'supported correction'."),
(["A1", "E4"], "较高", "I have simplified the abstract to report the scan-time reduction and its practical meaning: a shorter delay before contact assessment and correction. The 86% figure compares recorded median scan durations. I have not converted this into patients per session because total examination time was not measured."),
(["I1"], "较高", "I have defined the flat quartz window at its first introduction and explicitly referred the reader to Fig. 1(b), where the window is labelled."),
(["I2", "S1"], "较高", "I have clarified that this is the force and torque feedback available on the robot. I now explain how axial force establishes and maintains contact, cite ultrasound work combining image confidence and force measurements for orientation control, and distinguish the sequential spatial acquisition required by our THz stage."),
(["I3", "E4"], "较高", "I have explained the delay directly: waiting for a complete scan postpones gap identification, and correction requires a new measurement at the adjusted pose. This motivates assessing contact and deciding on correction earlier."),
(["A1", "I3"], "较高", "Gaussian process (GP) is now expanded at first use in the abstract and again at first use in the main text."),
(["I3"], "较高", "I now state directly that we formulate contact mapping as a spatial prediction problem using GP regression, and explain the local correlation that makes this prediction possible."),
(["I3"], "待核对", "I have rewritten the transition to state the spatial prediction problem and explain how GP prediction supports both early stopping and probe orientation correction. Could you confirm whether this addresses the phrase you marked?"),
(["I4", "M2"], "较高", "I have introduced amplitude and phase as complementary indicators of an air gap before describing the two GPs and their combined contact estimate."),
(["I4", "S2", "S3", "M8"], "较高", "I have made the stopping logic explicit in the overview: the GP uncertainty bounds are used together with stability of the contact state and gap direction to decide when scanning can stop. The numerical conditions remain in the Methods section."),
(["A1", "I4", "S3"], "较高", "I have standardized the overall action as 'probe orientation correction' and described lifting, tilting, and restoring contact force as its steps. Lifting is needed to avoid sliding the loaded window over skin; force regulation is the separate step that restores and maintains the contact load."),
(["I5", "M1"], "较高", "I have rewritten the contribution around the robot decisions enabled by the method: when to stop the stage and how to correct probe orientation from incomplete THz measurements. The markerless initializer is retained as a short secondary contribution."),
(["S1", "S6"], "待核对", "Here I mean the measured force and torque at the probe, so I have replaced 'wrench feedback' with 'force and torque feedback'. The target pose computation and coordinate transformation are described separately."),
(["S1", "S2", "M3"], "较高", "I have replaced 'complete acquisition' with 'measurement procedure' for the overall workflow. I now use 'complete dense scan' for the full zig-zag, 'sparse scan' for the shorter diagnostic path, and 'scan prefix' for the part acquired so far. The workflow description explicitly includes early stopping."),
(["S1", "S2"], "较高", "I have defined this as the axial contact force maintained by the existing robot force controller after initial contact. The text now gives its direction and selected operating range before introducing THz contact assessment."),
(["S3", "S4"], "较高", "I have replaced the standalone 'upper lane' wording with the named markerless pose initialization step in Fig. 2. The caption now explicitly refers to the top and bottom rows of that figure."),
(["I5", "S5"], "中等", "I have replaced 'earlier' with 'previously reported' and kept the reference immediately next to the method being discussed."),
(["A1", "I4", "S2"], "较高", "I have removed 'supported gap' from the introductory workflow. The text now says that a local gap requires a reliable correction direction. The precise definition of measurement support is introduced later, together with the GP decision rule."),
(["I3", "S6"], "较高", "I have made the problem statement explicit: complete spatial scans are slow, and axial force alone does not provide the gap location needed for probe positioning. The method seeks enough contact information to stop scanning and select a bounded orientation correction."),
(["S6", "M1"], "中等", "I have marked the start of the proposed method with a Methods section and grouped the THz features, sparse path, GP kernel optimization, early stopping, and correction under it. The preceding section now defines the platform, initialization, and problem inputs."),
(["M3", "M4", "E1"], "较高", "I have moved the existing scanning-path figure to the Methods section and cited it when the patterns are first introduced. The caption distinguishes the 200-mm candidate-path comparison from the final 80-mm deployed path."),
(["M3", "M5", "E4"], "较高", "I have standardized the scan terminology and defined it at the start of the path subsection. In particular, a complete dense scan and completion of the shorter sparse path are now named separately, so the early-stopping comparison is clear."),
(["M3", "M4", "M5"], "待核对", "I have rewritten this passage to describe the actual stage path, what its length measures, how candidate paths were compared, and how the final shorter path was obtained."),
(["M4", "M6", "M7", "E2"], "较高", "I have replaced the loose 'GP fitting' description with 'GP kernel optimization' for the training stage. I also explain separately that deployment uses the learned kernels for GP regression as new measurements arrive."),
(["M2", "M3", "M5", "M6", "M7"], "待核对", "I have simplified the subsection names and introduced each quantity through its physical meaning before using the term. The training description now starts with sparse inputs and withheld dense measurements, followed by the definition of self-supervised kernel optimization."),
]
assert len(replies) == len(data["records"]) == 31


def main():
    revised = dict(originals)
    for file in originals:
        group = sorted((e for e in edits if e["file"] == file), key=lambda e: e["start"])
        for left, right in zip(group, group[1:]):
            assert left["end"] <= right["start"], (left["id"], right["id"], "overlap")
        for e in reversed(group):
            assert revised[file][e["start"]:e["end"]] == e["old"]
            revised[file] = revised[file][:e["start"]] + e["new"] + revised[file][e["end"]:]

    # Verify proposed LaTeX cross references and bibliography keys without
    # modifying the fetched manuscript or invoking any remote writes.
    active = ["root.tex", "sections/01_introduction.tex", "sections/03_system.tex",
              "sections/04_method.tex", "sections/05_experiments.tex", "sections/07_conclusion.tex"]
    combined = "\n".join(revised[f] for f in active)
    labels = re.findall(r"\\label\{([^}]+)\}", combined)
    refs = re.findall(r"\\(?:eqref|ref)\{([^}]+)\}", combined)
    assert len(set(labels)) == len(labels), "Duplicate label"
    assert not set(refs) - set(labels), set(refs) - set(labels)
    bibkeys = set(re.findall(r"@\w+\{([^,]+),", (SOURCE / "references.bib").read_text()))
    cites = {k.strip() for group in re.findall(r"\\cite\{([^}]+)\}", combined) for k in group.split(",")}
    assert not cites - bibkeys, cites - bibkeys
    assert combined.count(r"\label{fig:route}") == 1
    for file in active:
        stack = []
        for match in re.finditer(r"\\(begin|end)\{([^}]+)\}", revised[file]):
            kind, name = match.groups()
            if kind == "begin":
                stack.append(name)
            else:
                assert stack and stack.pop() == name, (file, name)
        assert not stack, (file, stack)

    header = f"""# Overleaf 手动替换稿 · 2026-09-05

基于 2026-09-05 从 Overleaf 拉取的提交 `{commit}`。线上提交时间为 2026-09-03 17:41:21 UTC。
原始镜像位于 `{SOURCE}`。本包只生成本地建议，没有推送、回复或 resolve 任何线上评论。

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

"""
    for e in edits:
        header += f"- {e['id']}：{e['title']}（`{e['file']}`，原始第 {e['line']} 行）\n"
    parts = [header]
    for e in edits:
        parts.append(f"\n## {e['id']} · {e['title']}\n\n"
                     f"文件：`{e['file']}`；快照起始行：{e['line']}；对应意见："
                     + ", ".join(f"#{n}" for n in e["comments"]) + "。\n\n"
                     + (e["note"] + "\n\n" if e["note"] else "")
                     + "原文（用来定位）：\n\n```latex\n" + e["old"] + "\n```\n\n"
                     + ("替换为：\n\n```latex\n" + e["new"] + "\n```\n" if e["new"]
                        else "操作：删除上面这一段，不粘贴其他内容。\n"))
    (HERE / "01_manual_replacements.md").write_text("".join(parts))

    cautions = {
        4: "高亮丢失。可能针对摘要平台句、身份信息或其他内容。A1 只能处理摘要措辞，不能算完成匿名审查。请核对高亮；不要把本条标为 fully addressed。",
        6: "高亮丢失，无法知道应移入 discussion 的究竟是哪一句。下面回复只适用于高亮指向额外传感器比较/平台整合时；如果指向其他内容，先不发送。",
        14: "只有问号，没有可恢复的对象。建议在原线程用下面回复确认；不能把 I3 推断成确定答案。",
        19: "只有 kinematics 提问，没有高亮。下面回复适用于指向 wrench feedback 的情况；若指向三维姿态生成，改用下方备用回复。",
        29: "Unclear 没有对象。按相邻评论推测位于路径长度/选择段；请核对后再用下面回复。",
        31: "SO MANY TERMS 没有对象。按顺序推测涉及方法开头/路线/训练；替换包已有统一简化，但请核对实际高亮。",
    }
    out = ["# 逐条英文回复草稿 · 2026-09-05\n\n"
           "编号与原始评论导出的 #1–#31 完全一致；保留 thread ID 便于核对。"
           "所有回复均为草稿，尚未提交。先应用对应替换，再回复；"
           "标为待核对的条目需要查看原线程高亮。定位置信度仅是依据文本的判断。\n\n"]
    reply_records = []
    for i, (record, (blocks, confidence, reply)) in enumerate(zip(data["records"], replies), 1):
        first = record["messages"][0]
        out.append(f"## #{i} · {first['author']} · {first['timestamp']}\n\n"
                   f"Thread: `{record['threadId']}`\n\n"
                   f"对应替换：{', '.join(blocks)}；定位判断：{confidence}。\n\n")
        for msg in record["messages"]:
            out.append(f"> {msg['content']}\n\n")
        if i in cautions:
            out.append("给你的说明：" + cautions[i] + "\n\n")
        out.append("英文回复：\n\n```text\n" + reply + "\n```\n\n")
        if i == 19:
            out.append("如果高亮指向 pose generation/坐标变换，使用这个备用回复：\n\n```text\n"
                       "Here I mean geometric target pose estimation: the RGB-D point gives the target position, the local surface normal specifies its orientation, and hand-eye calibration transforms the pose into robot coordinates. I have stated these steps explicitly to distinguish them from the robot kinematics used to execute the motion.\n```\n\n")
        reply_records.append(dict(number=i, thread_id=record["threadId"], blocks=blocks,
                                  anchor_status="inferred; export has no anchors", confidence=confidence,
                                  reply=reply, note=cautions.get(i, ""), posted=False))
    (HERE / "02_comment_replies.md").write_text("".join(out))

    preview = HERE / "proposed_source"
    preview.mkdir(exist_ok=True)
    patch = []
    for file in active:
        target = preview / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(revised[file])
        for line in difflib.unified_diff(originals[file].splitlines(True), revised[file].splitlines(True),
                                         fromfile="a/"+file, tofile="b/"+file):
            patch.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    # Local, reproducible compile assets. Symlinks do not upload or change the
    # authenticated source checkout; generated TeX and compile outputs stay here.
    for name in ("figures", "references.bib", "ieeeconf.cls", "IEEEtran.bst"):
        target = preview / name
        if not target.exists():
            target.symlink_to(SOURCE / name, target_is_directory=(SOURCE / name).is_dir())
    (HERE / "proposed_changes.patch").write_text("".join(patch))
    subprocess.run(["git", "-C", str(SOURCE), "apply", "--check",
                    str(HERE / "proposed_changes.patch")], check=True)
    assert subprocess.check_output(["git", "-C", str(SOURCE), "status", "--porcelain"],
                                   text=True) == "", "Fetched source was modified"
    (HERE / "reply_index.json").write_text(json.dumps(reply_records, ensure_ascii=False, indent=2)+"\n")
    manifest = dict(source_commit=commit, export_file=str(EXPORT),
                    export_sha256=hashlib.sha256(EXPORT.read_bytes()).hexdigest(),
                    threads=len(data["records"]), messages=sum(len(r["messages"]) for r in data["records"]),
                    exact_comment_anchors_available=False, proposed_edits=len(edits),
                    source_hashes={file:hashlib.sha256(originals[file].encode()).hexdigest() for file in active},
                    checks=["source revision", "non-overlapping edits", "exact source matches",
                            "all 31 threads covered", "unique labels", "resolved references",
                            "existing bibliography keys", "balanced LaTeX environments",
                            "git apply --check", "fetched source remains clean"],
                    external_writes=False, compile_status="not yet compiled")
    (HERE / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({"source":commit, "threads":31, "messages":manifest["messages"],
                      "edits":len(edits), "checks":"passed", "output":str(HERE)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
