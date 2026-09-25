"""Write manual changes and a review patch, without editing Overleaf sources."""
from pathlib import Path
import difflib
import hashlib
import json
import re
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / 'paper_icra2027_overleaf'
COMMIT = 'a0da58a19f17551878e40a999b778af440d4268b'
assert subprocess.check_output(['git','-C',str(SOURCE),'rev-parse','HEAD'],text=True).strip() == COMMIT
assert not subprocess.check_output(['git','-C',str(SOURCE),'status','--porcelain'],text=True).strip()
original = {name: (SOURCE/name).read_text() for name in
            ['sections/04_method.tex','sections/05_experiments.tex']}
edits=[]


def replace(key,file,start,end,new,note):
    text=original[file]
    assert text.count(start)==1, (key,start)
    lo=text.index(start)
    hi=lo+len(start) if end is None else text.index(end,lo)+len(end)
    before=text[lo:hi]
    edits.append(dict(key=key,file=file,lo=lo,hi=hi,old=before,new=new.strip(),
                      line=text.count('\n',0,lo)+1,note=note))


replace('F3a','sections/04_method.tex',
    'we compared the estimated gap direction and spatial center against the',
    'sampling order for subsequent sparse scans.',r'''
we compared the weighted gap centroids with those obtained from the complete
field. A centroid describes the spatial centre of the gap evidence, with
stronger evidence receiving greater weight. This comparison informed the
sampling order for subsequent sparse scans.
''','方法中的路线说明同步去掉方向一致性比较，保留 centroid 的物理解释。')

replace('F3b','sections/04_method.tex',
    r'\caption{Scanning paths used in design and deployment.',
    '4-mm spacing and a 4-mm inset from the measurement field boundary.}',r'''
\caption{Scanning paths. (a)--(b) Zig-zag and perimeter-first paths after
200~mm of travel; gray lines show the remaining path and the shaded strip
illustrates an edge gap. (c) The final 80-mm sparse path, with 4-mm spacing
and a 4-mm inset from the field boundary. Black dots mark the starting
positions; the dashed outline in (c) marks the measurement field.}
''','图 3 只解释路径、起点和示意阴影。图内不再显示百分比或 centroid 数字。')

replace('F3c','sections/05_experiments.tex',
    'for comparing gap direction and centroid location along the candidate paths.',None,
    'for comparing centroid locations along the candidate paths.',
    '数据段同步去掉路线的方向比较说法。')

replace('F3d','sections/05_experiments.tex',
    'Scanning paths were compared to identify gaps with less stage travel.',
    'as the timing reference.',r'''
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
''','删除路线正文中的 direction agreement 定义和 86.5%/81.0%。保留相同距离下的 centroid 对比；不改动原始分析记录。')

replace('F5a','sections/05_experiments.tex',
    r'\caption{Hospital contact examples and predictions using the kernels',
    'coordinates; centroid overlays are therefore confined to the THz maps.}',r'''
\caption{Hospital contact examples. (a)--(d) Contact on a curved forehead:
tilting to close a gap on one side can leave a gap elsewhere. The blue
outline in (a) marks the lesion ROI below the healthy control contact.
(e) A side view of clinical contact. (f)--(h) A local gap at a lesion ROI
with a possible correction direction to the left. (b),(f) Original
endoscope views; (c),(g) processed close-ups. Color denotes the predicted
air-like probability. In (h), the cyan plus and yellow star mark the dense
reference and predicted gap centroids.}
''','图 5 去掉病人编号、global 术语和 unregistered 说明。保留上下案例、ROI、颜色和质心符号含义。原 processed 图的具体旋转流程待你确认，不猜角度。')

replace('F5b','sections/05_experiments.tex',
    'Two examples are shown in Fig.~\\ref{fig:hospital_cases}. At the T065 control',
    'context, while this offset measures agreement between the two THz maps.',r'''
Figure~\ref{fig:hospital_cases} illustrates two different contact conditions.
On the curved forehead, tilting the probe to improve contact on one side can
leave an opening on the other. This limits how much of the window can be
brought into contact by a single tilt, and no tilt was proposed for this case.
The second example shows a local gap on the left of the lesion ROI. The model
identified the same side as the visual review, with a centroid offset of
1.09~mm from the largest air-like cluster in the dense map. This local pattern
provides a possible direction for probe correction.
''','医院案例正文与图 5 一致：上例讲曲率限制，下例讲局部方向；不声称在医院执行过物理修正。')

replace('F6','sections/05_experiments.tex',
    r'\caption{Experimental setup, contact examples, and robot trial results.',
    'criterion for adequate contact.}',r'''
\caption{Experimental setup and contact correction. (a) Bed surface used
for training and separate validation trials. (b),(d) Photographs taken
before and after probe correction. (c),(e) THz maps before and after a
separate recorded facial correction, with gap fraction $a$ decreasing
from .111 to 0. Blue, gray, and orange denote contact, uncertainty, and
an air-like response; $u$ is the uncertain fraction within the supported
region. (f) Recorded scan durations. (g) All 15 executed correction trials;
the blue band marks the $a<.05$ criterion for adequate contact.}
''','按你本轮确认将照片写成修正前后；不再写时间戳或长篇对齐说明。照片与 THz map 来自不同记录，因此只用 separate 区分，不把它们写成同一病例的配准测量。')


def main():
    revised=dict(original)
    for file,text in original.items():
        group=sorted([e for e in edits if e['file']==file],key=lambda e:e['lo'])
        for a,b in zip(group,group[1:]):
            assert a['hi']<=b['lo']
        for e in reversed(group):
            text=text[:e['lo']]+e['new']+text[e['hi']:]
        revised[file]=text
        target=HERE/'proposed_source'/file
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(text)
    patch=[]
    for file in original:
        for line in difflib.unified_diff(original[file].splitlines(True),revised[file].splitlines(True),
                                         fromfile='a/'+file,tofile='b/'+file):
            patch.append(line if line.endswith('\n') else line+'\n\\ No newline at end of file\n')
    (HERE/'proposed_changes.patch').write_text(''.join(patch))
    subprocess.run(['git','-C',str(SOURCE),'apply','--check',str(HERE/'proposed_changes.patch')],check=True)
    assert 'direction agreement' not in '\n'.join(revised.values()).lower()
    for text in revised.values():
        stack=[]
        for kind,name in re.findall(r'\\(begin|end)\{([^}]+)\}',text):
            if kind=='begin':stack.append(name)
            else:assert stack.pop()==name
        assert not stack
    docs=[f'# 图 3、5、6：同步文字替换\n\n基于最新拉取提交 `{COMMIT}`。先上传同名新版 PDF 到 Overleaf 的 `figures/`，再按以下块修改文字。没有推送或回复评论。\n\n']
    for e in edits:
        docs.append(f"## {e['key']} · `{e['file']}` 原始第 {e['line']} 行\n\n{e['note']}\n\n原文：\n\n```latex\n{e['old']}\n```\n\n替换为：\n\n```latex\n{e['new']}\n```\n\n")
    (HERE/'01_caption_and_text_edits.md').write_text(''.join(docs))
    # Only the three changed assets, with their original relative paths.
    with zipfile.ZipFile(HERE/'replacement_figures.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ['route_selection','hospital_case_study','validation_evidence_strip']:
            path=HERE/'figures'/(name+'.pdf')
            assert path.exists()
            archive.write(path,'figures/'+path.name)
    manifest=dict(source_commit=COMMIT,source_hashes={f:hashlib.sha256((SOURCE/f).read_bytes()).hexdigest() for f in original},
                  changed_figure_names=['route_selection.pdf','hospital_case_study.pdf','validation_evidence_strip.pdf'],
                  text_edits=len(edits),checks=['exact source anchors','non-overlapping edits','LaTeX environments',
                                               'git apply --check','route direction-agreement wording removed'],
                  overleaf_writes=False,full_manuscript_compiled=False,
                  unresolved='Historical transformations for the two supplied processed endoscope views require author confirmation.')
    (HERE/'verification.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('Prepared seven text blocks and replacement_figures.zip')


if __name__=='__main__':main()
