"""Create a manual-review package; never edit or push the Overleaf checkout."""
from pathlib import Path
import difflib
import hashlib
import json
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
SOURCE = WORKSPACE / 'paper_icra2027_overleaf'
EXPECTED = 'a87fa95915e68999d87691c493710b5eb1cd2910'
DOWNLOADS = Path('/home/xg/Downloads')
NEW_COMMENTS = DOWNLOADS / 'overleaf_comments_ICRA_2027_2026-09-08T10-46-06-131Z.json'
OLD_COMMENTS = DOWNLOADS / 'overleaf_comments_ICRA_2027_2026-09-05T11-04-18-523Z.json'
ACTIVE = ['root.tex', 'sections/01_introduction.tex', 'sections/03_system.tex',
          'sections/04_method.tex', 'sections/05_experiments.tex',
          'sections/07_conclusion.tex', 'references.bib']


def git(*args):
    return subprocess.check_output(['git', '-C', str(SOURCE), *args], text=True).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def span(text, start, end):
    lo = text.index(start)
    hi = text.index(end, lo) if end else len(text)
    return text[lo:hi]


def main():
    assert git('rev-parse', 'HEAD') == EXPECTED
    assert not git('status', '--porcelain'), 'Keep the fetched version unchanged.'
    old = {name: (SOURCE / name).read_text() for name in ACTIVE}
    new = dict(old)
    edits = []

    def edit(code, file, title, before, after, comments, explanation):
        assert new[file].count(before) == 1, (code, 'anchor is not unique')
        new[file] = new[file].replace(before, after, 1)
        edits.append(dict(code=code, file=file, title=title, before=before,
                          after=after, comments=comments, explanation=explanation))

    abstract = span(old['root.tex'], '\\begin{abstract}\n', '\\end{abstract}')
    edit('A1', 'root.tex', '摘要：临床目的、问题、方法、两个结果', abstract,
         '\\begin{abstract}\n' + (HERE / 'abstract.tex').read_text(), list(range(32, 39)),
         '保留 GP，移出双 GP、kernel 学习细节。10/15 写成间隙比例减小；86% 明确是已记录扫描组的中位耗时差，不是整次检查或机器人修正耗时。')

    intro_file = 'sections/01_introduction.tex'
    proposed_intro = (HERE / 'introduction.tex').read_text()
    old_starts = ['Terahertz (THz)', 'The probe has a flat quartz window',
                  'A complete dense scan follows', 'The main contribution is']
    new_starts = ['Terahertz (THz)', 'For clinical measurements, a clinician',
                  'Collecting this information takes time.', 'We make two main contributions:']
    titles = ['临床用途与 PicoBot 硬件', '从选点到接触，再说明为什么需要 THz 反馈',
              '从扫描耗时引出 GP 预测', '两项主要贡献与验证范围']
    groups = [[33, 39, 40, 41], [40, 42, 43], [32, 35, 43], [44, 45]]
    explanations = [
        '用已有临床研究具体说明 eczema、psoriasis、skin cancer，再说明接触式探头的压力和间隙问题。补充 PicoBot 成像扩展的直接引用。',
        '第一次出现 ROI/control 就解释并引用。解释表面法向和轴向力；只说横向力并不总能指出间隙位置，不把它写成完全无用。',
        '明确完整扫描指 22-line zig-zag。将为什么慢、为什么需要预测、GP 能利用什么信息连成一段；幅相和训练细节留给方法。',
        '将预测/提前停止和反馈修正分为两点。区分床面 12 次、两位志愿者共 12 次，以及医院数据回放；markerless 工作移到 S3 并保留本研究实现的归属。'
    ]
    for i in range(4):
        before = span(old[intro_file], old_starts[i], old_starts[i + 1] if i < 3 else None)
        after = span(proposed_intro, new_starts[i], new_starts[i + 1] if i < 3 else None)
        edit(f'I{i + 1}', intro_file, titles[i], before, after, groups[i], explanations[i])
    assert new[intro_file] == proposed_intro

    system_file = 'sections/03_system.tex'
    original_setup = span(old[system_file], 'Experiments use the previously reported',
                          'The measurement procedure starts')
    revised_setup = original_setup.replace('~\\cite{Dogra2025PicoBot}',
                      '~\\cite{Dogra2025PicoBot,Young2025PicoBotImaging}')
    edit('S1', system_file, '系统硬件：补充扫描探头的来源', original_setup,
         revised_setup, [40, 41], '保留原有系统描述，只补充直接介绍内部 XY stage 的文献。')
    original_workflow = span(old[system_file], 'The measurement procedure starts',
                             '\\begin{figure*}')
    edit('S2', system_file, '操作流程：补充空气参考，解释轴向力', original_workflow,
         (HERE / 'system_workflow.tex').read_text() + '\n', [42, 43],
         'THz 空气参考与相机到机器人手眼标定是两件事；此处只说明已核对的空气参考和接触流程，不增加未经核对的石英贴合 baseline 或统一等待时长。')
    original_markerless = span(old[system_file], 'The markerless pose initialization step',
                               'For valid depth')
    marker_end = original_markerless[original_markerless.index('Aligned depth $d$'):]
    revised_markerless = (
        'To initialise the probe pose, we implemented markerless target selection\n'
        'and tracking for accessible body sites beyond the facial targets considered\n'
        'in previous work~\\cite{Chakraborty2026Face}. This lets an operator select a\n'
        'target without attaching a marker or choosing a predefined facial landmark.\n'
        'The operator clicks an RGB pixel and CoTracker3-Online follows it\n'
        '\\cite{Karaev2025CoTracker3}. ' + marker_end)
    edit('S3', system_file, '保留 markerless 和身体部位扩展的工作归属',
         original_markerless, revised_markerless, [44],
         '不再把姿态初始化列为第三个主要 air-gap 贡献，但明确写 we implemented，不把你的实现归给前作。后面的计算步骤和验证保持不变。')

    extra_bib = (HERE / 'additional_reference.bib').read_text()
    assert 'Young2025PicoBotImaging' not in old['references.bib']
    new['references.bib'] = old['references.bib'].rstrip() + '\n\n' + extra_bib
    edits.append(dict(code='B1', file='references.bib', title='追加一条已核对的参考文献',
                      before=None, after=extra_bib, comments=[39, 40, 41],
                      explanation='这是 PicoBot 从单点到 XY-stage 成像的论文，不是你之前提供的皮肤癌患者论文；两篇分别承担硬件与临床背景引用。'))

    comments = json.loads(NEW_COMMENTS.read_text())
    previous = json.loads(OLD_COMMENTS.read_text())
    previous_by_id = {r['threadId']: r for r in previous['records']}
    new_threads, old_threads = [], []
    for index, record in enumerate(comments['records'], 1):
        result = {'number': index, **record}
        if record['threadId'] not in previous_by_id:
            new_threads.append(result)
        else:
            result['export_unchanged'] = record == previous_by_id[record['threadId']]
            old_threads.append(result)
    assert len(new_threads) == 14 and len(old_threads) == 31
    assert all(r['export_unchanged'] for r in old_threads)

    changed = [f for f in ACTIVE if old[f] != new[f]]
    assert changed == ['root.tex', intro_file, system_file, 'references.bib']
    combined = '\n'.join(new[f] for f in ACTIVE if f.endswith('.tex'))
    labels = re.findall(r'\\label\{([^}]+)\}', combined)
    refs = re.findall(r'\\(?:ref|eqref)\{([^}]+)\}', combined)
    assert len(labels) == len(set(labels))
    assert not set(refs) - set(labels)
    bibkeys = set(re.findall(r'@\w+\{([^,]+),', new['references.bib']))
    cites = {k.strip() for group in re.findall(r'\\cite\{([^}]+)\}', combined)
             for k in group.split(',')}
    assert not cites - bibkeys
    for file in ACTIVE:
        if not file.endswith('.tex'):
            continue
        stack = []
        for kind, name in re.findall(r'\\(begin|end)\{([^}]+)\}', new[file]):
            if kind == 'begin':
                stack.append(name)
            else:
                assert stack and stack.pop() == name, (file, name)
        assert not stack

    preview = HERE / 'preview_source'
    preview.mkdir(exist_ok=True)
    for file in ACTIVE:
        target = preview / file
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(new[file])
    for file in ['ieeeconf.cls', 'IEEEtran.bst']:
        shutil.copy2(SOURCE / file, preview / file)
    shutil.copytree(SOURCE / 'figures', preview / 'figures', dirs_exist_ok=True)
    (preview / 'preview_driver.tex').write_text(
        '% Local font-encoding wrapper; not an Overleaf replacement.\n'
        '\\RequirePackage[T1]{fontenc}\n\\input{root.tex}\n')

    diff = ''.join(line for f in changed for line in difflib.unified_diff(
        old[f].splitlines(True), new[f].splitlines(True),
        fromfile='a/' + f, tofile='b/' + f))
    (HERE / 'proposed_changes.patch').write_text(diff)
    subprocess.run(['git', '-C', str(SOURCE), 'apply', '--check',
                    str(HERE / 'proposed_changes.patch')], check=True)

    manual = [
        '# 9 月 8 日：手动替换稿\n\n',
        f'基于最新 Overleaf `{EXPECTED[:7]}`，提交时间 {git("log", "-1", "--format=%cI")}。\n\n',
        '这一版取代此前对摘要和引言的修改建议；第三节起的现有方法、实验、图表和结论保留。'
        '请打开 Overleaf Track Changes，只替换下面指定范围。不要上传整份预览源码覆盖协作者的修改。\n\n',
        '推荐顺序：先追加 B1 参考文献，再应用 A1、I1–I4、S1–S3。'
        '每段的查找锚点来自此次拉取版本。若线上已再修改，先比对原文，不强行替换。\n\n'
    ]
    for e in edits:
        manual.extend([f'## {e["code"]} — {e["title"]}\n\n',
                       f'文件：`{e["file"]}`。对应新增评论：' + ', '.join('#' + str(n) for n in e['comments']) + '。\n\n',
                       e['explanation'] + '\n\n'])
        if e['before'] is not None:
            manual.extend(['需要替换的原文：\n\n```latex\n', e['before'].rstrip(), '\n```\n\n'])
        else:
            manual.append('追加到参考文献文件末尾，不删除原有条目。\n\n')
        manual.extend(['替换文本：\n\n```' + ('bibtex' if e['file'].endswith('.bib') else 'latex') + '\n',
                       e['after'].rstrip(), '\n```\n\n'])
    (HERE / '01_manual_replacement.md').write_text(''.join(manual))
    (HERE / 'edit_manifest.json').write_text(json.dumps(edits, ensure_ascii=False, indent=2) + '\n')
    (HERE / 'comment_inventory.json').write_text(json.dumps({
        'source': str(NEW_COMMENTS), 'new_threads': new_threads,
        'previous_threads': old_threads,
        'note': 'No export contains selection anchors. Unresolved is thread state, not proof the prose is unedited.'
    }, ensure_ascii=False, indent=2) + '\n')
    (HERE / 'new_comments_verbatim.md').write_text(''.join(
        f'## #{r["number"]}\n\nThread: `{r["threadId"]}`\n\n' +
        '\n\n'.join(m['author'] + ' — ' + m['timestamp'] + '\n\n' + m['content'] for m in r['messages']) + '\n\n'
        for r in new_threads))
    verification = {
        'overleaf_commit': EXPECTED,
        'commit_time': git('log', '-1', '--format=%cI'),
        'new_threads': len(new_threads), 'unchanged_previous_threads': len(old_threads),
        'total_messages': sum(len(r['messages']) for r in comments['records']),
        'comments_export_sha256': digest(NEW_COMMENTS),
        'missing_selection_anchors': True, 'ambiguous_comment_numbers': [34, 38],
        'changed_files': changed,
        'preserved_files': [f for f in ACTIVE if f not in changed],
        'abstract_word_count_approx': len((HERE / 'abstract.tex').read_text().split()),
        'metrics': {
            'improved_executed_corrections': '10/15 = 66.7%',
            'adequate_contact_executed_corrections': '6/15 = 40.0%',
            'timing_group_medians_seconds': [35.9, 51.2, 252.9],
            'timing_reduction_vs_full_sparse_percent': 100 * (1 - 35.9 / 51.2),
            'timing_reduction_vs_dense_percent': 100 * (1 - 35.9 / 252.9),
            'basis': 'Unchanged values in the fetched Methods/Validation and prior raw-record audit; not a new trial.'
        },
        'checks': ['unique anchors', 'patch applies cleanly', 'all citations resolve',
                   'all cross references resolve', 'balanced environments',
                   'methods, validation and conclusion unchanged', 'figure copies identical'],
        'source_hashes': {f: digest(SOURCE / f) for f in ACTIVE},
        'preview_hashes': {f: digest(preview / f) for f in ACTIVE},
        'online_changes': False
    }
    assert all(digest(f) == digest(preview / 'figures' / f.relative_to(SOURCE / 'figures'))
               for f in (SOURCE / 'figures').rglob('*') if f.is_file())
    (HERE / 'verification.json').write_text(json.dumps(verification, indent=2) + '\n')
    assert not git('status', '--porcelain')
    print(json.dumps({k: verification[k] for k in [
        'overleaf_commit', 'new_threads', 'unchanged_previous_threads',
        'abstract_word_count_approx', 'changed_files', 'online_changes']}, indent=2))


if __name__ == '__main__':
    main()
