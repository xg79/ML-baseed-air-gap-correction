# 图 3、5、6：同步文字替换

基于最新拉取提交 `a0da58a19f17551878e40a999b778af440d4268b`。先上传同名新版 PDF 到 Overleaf 的 `figures/`，再按以下块修改文字。没有推送或回复评论。

## F3a · `sections/04_method.tex` 原始第 79 行

方法中的路线说明同步去掉方向一致性比较，保留 centroid 的物理解释。

原文：

```latex
we compared the estimated gap direction and spatial center against the
corresponding complete field. The spatial center was calculated as a centroid
weighted by the strength of the gap evidence. This comparison selected the
sampling order for subsequent sparse scans.
```

替换为：

```latex
we compared the weighted gap centroids with those obtained from the complete
field. A centroid describes the spatial centre of the gap evidence, with
stronger evidence receiving greater weight. This comparison informed the
sampling order for subsequent sparse scans.
```

## F3b · `sections/04_method.tex` 原始第 87 行

图 3 只解释路径、起点和示意阴影。图内不再显示百分比或 centroid 数字。

原文：

```latex
\caption{Scanning paths used in design and deployment. (a)--(b) Candidate
    zig-zag and perimeter first paths after 200~mm of travel; gray lines show
    the remaining path. Values report direction agreement and mean centroid
    offset over the 126 dense scans. (c) The final 80-mm sparse path, with
    4-mm spacing and a 4-mm inset from the measurement field boundary.}
```

替换为：

```latex
\caption{Scanning paths. (a)--(b) Zig-zag and perimeter-first paths after
200~mm of travel; gray lines show the remaining path and the shaded strip
illustrates an edge gap. (c) The final 80-mm sparse path, with 4-mm spacing
and a 4-mm inset from the field boundary. Black dots mark the starting
positions; the dashed outline in (c) marks the measurement field.}
```

## F3c · `sections/05_experiments.tex` 原始第 17 行

数据段同步去掉路线的方向比较说法。

原文：

```latex
for comparing gap direction and centroid location along the candidate paths.
```

替换为：

```latex
for comparing centroid locations along the candidate paths.
```

## F3d · `sections/05_experiments.tex` 原始第 98 行

删除路线正文中的 direction agreement 定义和 86.5%/81.0%。保留相同距离下的 centroid 对比；不改动原始分析记录。

原文：

```latex
Scanning paths were compared to identify gaps with less stage travel. The
160 simulated fields described in Sec.~III-B showed that paths starting near
the boundary reached edge gaps sooner, but reached central gaps later. Each
candidate path was then sampled from the 126 hospital dense scans. Direction
agreement was the percentage of scans for which the predicted gap side
matched the side obtained from the complete field. We also measured the
distance between their weighted gap centroids. This tests how closely the
partial scan recovers the gap location in the complete field.

The 12-pass zig-zag provides approximately 2-mm spacing between adjacent
lines. This is smaller than the 3-mm THz spot diameter, retaining overlap
while reducing repeated sampling compared with the complete 22-line scan.
It therefore provides a less densely sampled zig-zag for the path comparison.

At the same 200-mm stage travel, the path starting near the perimeter gave
86.5\% direction agreement and a mean centroid offset of 1.55~mm. The
corresponding values for the 12-pass zig-zag were 81.0\% and 1.82~mm
(Fig.~\ref{fig:route}). These results motivated the perimeter-first order
used in the subsequent 80-mm sparse path. The comparison concerns partial
scans at equal travel distance; the complete 22-line scan is used separately
as the timing reference.
```

替换为：

```latex
Scanning paths were compared to identify gaps with less stage travel. The
160 simulated fields described in Sec.~III-B showed that paths starting near
the boundary reached edge gaps sooner, but reached central gaps later. Each
candidate path was then sampled from the 126 hospital dense scans. We measured
the distance between the gap centroid predicted along the path and the
centroid obtained from the complete field. This tests how closely a partial
scan recovers the gap location.

The 12-pass zig-zag provides approximately 2-mm spacing between adjacent
lines. This is smaller than the 3-mm THz spot diameter, retaining overlap
while reducing repeated sampling compared with the complete 22-line scan.
It therefore provides a less densely sampled zig-zag for the path comparison.

At the same 200-mm stage travel, the mean centroid offset was 1.55~mm for the
path starting near the perimeter and 1.82~mm for the 12-pass zig-zag
(Fig.~\ref{fig:route}). These results informed the sampling order used in
the subsequent 80-mm sparse path. The complete 22-line scan is used
separately as the timing reference.
```

## F5a · `sections/05_experiments.tex` 原始第 145 行

图 5 去掉病人编号、global 术语和 unregistered 说明。保留上下案例、ROI、颜色和质心符号含义。原 processed 图的具体旋转流程待你确认，不猜角度。

原文：

```latex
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
```

替换为：

```latex
\caption{Hospital contact examples. (a)--(d) Contact on a curved forehead:
tilting to close a gap on one side can leave a gap elsewhere. The blue
outline in (a) marks the lesion ROI below the healthy control contact.
(e) A side view of clinical contact. (f)--(h) A local gap at a lesion ROI
with a possible correction direction to the left. (b),(f) Original
endoscope views; (c),(g) processed close-ups. Color denotes the predicted
air-like probability. In (h), the cyan plus and yellow star mark the dense
reference and predicted gap centroids.}
```

## F5b · `sections/05_experiments.tex` 原始第 185 行

医院案例正文与图 5 一致：上例讲曲率限制，下例讲局部方向；不声称在医院执行过物理修正。

原文：

```latex
Two examples are shown in Fig.~\ref{fig:hospital_cases}. At the T065 control
site, the curved forehead produced a broad response with no clear side for
correction. The replay therefore returned a hold decision. At the T067 ROI,
the model identified a gap on the left, consistent with the reviewed
middle-left location. Its centroid was 1.09~mm from the centroid of the
largest air-like cluster in the dense map. The endoscope views provide visual
context, while this offset measures agreement between the two THz maps.
```

替换为：

```latex
Figure~\ref{fig:hospital_cases} illustrates two different contact conditions.
On the curved forehead, tilting the probe to improve contact on one side can
leave an opening on the other. This limits how much of the window can be
brought into contact by a single tilt, and no tilt was proposed for this case.
The second example shows a local gap on the left of the lesion ROI. The model
identified the same side as the visual review, with a centroid offset of
1.09~mm from the largest air-like cluster in the dense map. This local pattern
provides a possible direction for probe correction.
```

## F6 · `sections/05_experiments.tex` 原始第 199 行

按你本轮确认将照片写成修正前后；不再写时间戳或长篇对齐说明。照片与 THz map 来自不同记录，因此只用 separate 区分，不把它们写成同一病例的配准测量。

原文：

```latex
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
```

替换为：

```latex
\caption{Experimental setup and contact correction. (a) Bed surface used
for training and separate validation trials. (b),(d) Photographs taken
before and after probe correction. (c),(e) THz maps before and after a
separate recorded facial correction, with gap fraction $a$ decreasing
from .111 to 0. Blue, gray, and orange denote contact, uncertainty, and
an air-like response; $u$ is the uncertain fraction within the supported
region. (f) Recorded scan durations. (g) All 15 executed correction trials;
the blue band marks the $a<.05$ criterion for adequate contact.}
```

