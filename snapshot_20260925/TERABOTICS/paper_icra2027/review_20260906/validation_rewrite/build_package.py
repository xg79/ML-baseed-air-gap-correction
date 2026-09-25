"""Build a local manual-edit package against the fetched September 6 revision.

No credential handling, network writes, or modification of the source checkout.
"""
from pathlib import Path
import ast
import csv
import difflib
import glob
import hashlib
import json
import re
import shutil
import statistics
import subprocess

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
SOURCE = WORKSPACE / 'paper_icra2027_overleaf'
EXPECTED = '13637f88496010abd48765599a4aea7aa8a57216'
ACTIVE = ['root.tex', 'sections/01_introduction.tex', 'sections/03_system.tex',
          'sections/04_method.tex', 'sections/05_experiments.tex',
          'sections/07_conclusion.tex']
CHANGED = ['sections/05_experiments.tex', 'sections/07_conclusion.tex']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_git(*args):
    return subprocess.check_output(['git', '-C', str(SOURCE), *args], text=True).strip()


def main():
    assert run_git('rev-parse', 'HEAD') == EXPECTED
    assert not run_git('status', '--porcelain'), 'Source checkout is not clean'
    old = {f: (SOURCE / f).read_text() for f in ACTIVE}
    new = {f: (HERE / f).read_text() if f in CHANGED else old[f] for f in ACTIVE}
    combined = '\n'.join(new.values())
    labels = re.findall(r'\\label\{([^}]+)\}', combined)
    refs = re.findall(r'\\(?:eqref|ref)\{([^}]+)\}', combined)
    assert len(labels) == len(set(labels))
    assert not set(refs) - set(labels), set(refs) - set(labels)
    bibkeys = set(re.findall(r'@\w+\{([^,]+),', (SOURCE / 'references.bib').read_text()))
    cites = {k.strip() for group in re.findall(r'\\cite\{([^}]+)\}', combined)
             for k in group.split(',')}
    assert not cites - bibkeys
    for f in ACTIVE:
        stack = []
        for kind, name in re.findall(r'\\(begin|end)\{([^}]+)\}', new[f]):
            if kind == 'begin':
                stack.append(name)
            else:
                assert stack and stack.pop() == name, (f, name)
        assert not stack
    figures = re.findall(r'\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}', combined)
    assert all((SOURCE / 'figures' / f).exists() for f in figures)
    assert re.findall(r'\\label\{([^}]+)\}', old[CHANGED[0]]) == re.findall(
        r'\\label\{([^}]+)\}', new[CHANGED[0]])
    assert re.findall(r'\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}', old[CHANGED[0]]) == re.findall(
        r'\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}', new[CHANGED[0]])
    ethics_start = 'Appropriate informed consent'
    ethics_end = 'patients had given informed consent before measurement.'
    def ethics(text):
        return text[text.index(ethics_start):text.index(ethics_end)+len(ethics_end)]
    assert ethics(old[CHANGED[0]]) == ethics(new[CHANGED[0]])

    patch = []
    for f in CHANGED:
        for line in difflib.unified_diff(old[f].splitlines(True), new[f].splitlines(True),
                                         fromfile='a/'+f, tofile='b/'+f):
            patch.append(line if line.endswith('\n') else line+'\n\\ No newline at end of file\n')
    (HERE / 'proposed_changes.patch').write_text(''.join(patch))
    subprocess.run(['git', '-C', str(SOURCE), 'apply', '--check',
                    str(HERE / 'proposed_changes.patch')], check=True)

    preview = HERE / 'preview_source'
    preview.mkdir(exist_ok=True)
    for f in ACTIVE:
        dst = preview / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(new[f])
    for name in ['references.bib', 'ieeeconf.cls', 'IEEEtran.bst']:
        shutil.copy2(SOURCE / name, preview / name)
    shutil.copytree(SOURCE / 'figures', preview / 'figures', dirs_exist_ok=True)

    original_sections = re.split(r'(?=\\subsection\{)', old[CHANGED[0]])
    revised_sections = re.split(r'(?=\\subsection\{)', new[CHANGED[0]])
    assert len(original_sections) == len(revised_sections) == 6
    explanations = [
        '实验开头：直接说明测试了哪些部分，不再使用 dependencies、bound 等抽象表述。',
        '数据与流程：修正 dense/sparse 参考混淆，提前定义 gap fraction 和前后变化；保留伦理及数据重叠。',
        '姿态、路线和 GP：每项测试先讲设置与指标，再给结果。保留三种 centroid 比较的区别和训练表面重建的范围。',
        '床面修正：把执行旋转、面积改善、达到阈值及旧探测器一致性分开解释。',
        '医院检测：解释历史采样如何得到稀疏输入；不把回放输出写成在患者身上执行过的机器人动作。',
        '志愿者和时间：完整重写实验过程、配对检查、误差解释、时间比较、图表说明及总结。'
    ]
    doc = ['# 按最新线上版本逐节替换\n\n',
           f'基于 Overleaf `{EXPECTED}`（2026-09-06 拉取）。这一版取代之前对实验与验证的零散 R/E 建议。'
           '它不替代你已经完成的引言和方法修改。\n\n'
           '在 Track Changes 中按下面六块处理；每块可继续分成小段粘贴。保留已有评论供合作者复核。'
           '行号是快照行号，改动后以原文标题及开头定位。未推送或发布任何评论。\n\n']
    cursor = 0
    for i, (before, after, note) in enumerate(zip(original_sections, revised_sections, explanations), 1):
        line = old[CHANGED[0]].count('\n', 0, cursor) + 1
        title = re.search(r'\\(?:subsection|section)\{([^}]+)\}', before).group(1)
        first = '\n'.join(before.splitlines()[:6])
        doc.append(f'## V{i} · {title}\n\n源文件：`sections/05_experiments.tex`，原始起始行 {line}。\n\n'
                   + note + '\n\n定位原文：\n\n```latex\n'+first+'\n```\n\n'
                   '替换范围：从这个标题开始，到下一个 `\\subsection` 之前；V6 到文件末尾。'
                   '块中的图表沿用原文件名和 label，不重复保留旧环境。\n\n'
                   '建议稿：\n\n```latex\n'+after.rstrip()+'\n```\n\n')
        cursor += len(before)
    doc.append('## C1 · 可选：让结论与新验证段一致\n\n'
               '源文件：`sections/07_conclusion.tex`。原结论仍是之前的密集句式，建议同时更换。'
               '没有增加新结果，预览 PDF 使用了此版本。\n\n```latex\n'
               +new[CHANGED[1]].rstrip()+'\n```\n')
    (HERE / '01_manual_replacement.md').write_text(''.join(doc))

    # Recheck the particular signed statistic whose old name was ambiguous.
    plotting = WORKSPACE / 'paper_icra2027/scripts/build_figures.py'
    tree = ast.parse(plotting.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
              and n.name == 'completed_correction_pairs')
    ns = {'WORKSPACE': WORKSPACE, 'csv': csv, 'glob': glob}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(plotting), 'exec'), ns)
    numeric = {}
    for name in ['airgap_validation', 'human_airgap_validation']:
        pairs = ns['completed_correction_pairs'](name)
        changes = [a-b for a,b in pairs]
        numeric[name] = dict(n=len(pairs), improved=sum(d>0 for d in changes),
                             final_adequate=sum(b<.05 for a,b in pairs),
                             median_initial_minus_final=statistics.median(changes),
                             median_absolute_magnitude=statistics.median(map(abs, changes)))
    assert numeric['airgap_validation']['n'] == 7
    assert numeric['human_airgap_validation']['n'] == 8
    assert round(numeric['airgap_validation']['median_initial_minus_final'],4) == .0677
    assert round(numeric['human_airgap_validation']['median_initial_minus_final'],4) == .2335
    manifest = dict(source_commit=EXPECTED, source_commit_date=run_git('log','-1','--format=%cI'),
                    style_reference='/home/xg/Downloads/Xiangyu_TAROS_paper (1).pdf',
                    style_reference_pages_used=[4,5,6],
                    files={f:dict(before_sha256=sha(SOURCE/f),
                                 proposed_sha256=sha(HERE/f)) for f in CHANGED},
                    unchanged_front_files={f:sha(SOURCE/f) for f in ACTIVE if f not in CHANGED},
                    manual_blocks=6, optional_conclusion=True, numeric_recheck=numeric,
                    checks=['source revision and clean checkout','references','unique labels',
                            'citation keys','LaTeX environment balance','figure files',
                            'same experiment figure assets and labels','ethics unchanged',
                            'git apply --check','signed reduction recomputed from original CSVs'],
                    overleaf_writes=False, compilation='pending')
    (HERE / 'verification.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':'passed','source':EXPECTED,'blocks':6,'directory':str(HERE)},ensure_ascii=False))


if __name__ == '__main__':
    main()
