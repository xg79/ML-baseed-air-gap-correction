"""Generate a local, escaped side-by-side review of manuscript source changes."""
from pathlib import Path
import subprocess
import difflib
import html
import shutil

out=Path(__file__).resolve().parent
repo=out.parent.parent/'paper_icra2027_new_overleaf'
base='4084047'
files=['root.tex','sections/01_introduction.tex','sections/04_methods.tex',
       'sections/05_experiments.tex','sections/06_discussion.tex','sections/07_conclusion.tex']
parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Junlei review: local changes</title>',
       '<style>body{font:15px sans-serif;margin:24px}table.diff{font:12px monospace; width:100%;border-collapse:collapse;margin-bottom:40px}',
       '.diff_header{background:#e8edf2}.diff_add{background:#d9f0de}.diff_sub{background:#f8d9d9}.diff_chg{background:#fff0b8}',
       '.diff_header,.diff_next{user-select:none;-webkit-user-select:none}',
       'td{vertical-align:top;padding:3px}a{color:#275e8b}h2{margin-top:32px}',
       '.toolbar{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin:12px 0}',
       'button{padding:8px 14px;cursor:pointer;border:1px solid #38678e;border-radius:5px;background:#f0f6fb;color:#234d70}',
       'details{margin:12px 0 20px}summary{cursor:pointer;color:#275e8b;padding:8px 0}',
       'textarea.source{display:block;box-sizing:border-box;width:100%;font:14px/1.55 monospace;padding:14px;border:1px solid #a8b6c2;resize:vertical;tab-size:4}',
       '.status{color:#32604a;font-size:13px}</style>',
       '<h1>本地审阅：未 push</h1><p>与同步版本 4084047 比较。红色：删除；绿色：新增；黄色：行内变化。</p>',
       '<p><strong>复制方式：</strong>每节上方可一键复制新版整文件；如只替换某一段，请展开“新版纯文本”，在文本框内选取。复制内容不含行号、对照标记或额外标题。</p>',
       '<p>这是同一份审阅稿，论文内容未因复制功能而修改。复制按钮若受浏览器限制，可在纯文本框内手动复制。</p>',
       '''<script>
async function copySource(id) {
    const source = document.getElementById(id);
    const status = document.getElementById(id + '-status');
    try {
        if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error('fallback');
        await navigator.clipboard.writeText(source.value);
        status.textContent = '已复制新版整文件（无行号）';
    } catch (_) {
        source.closest('details').open = true;
        source.focus();
        source.select();
        source.setSelectionRange(0, source.value.length);
        let copied = false;
        try { copied = document.execCommand('copy'); } catch (_) {}
        status.textContent = copied ? '已复制新版整文件（无行号）' : '已选中纯文本，请按 Ctrl+C 或 Cmd+C 复制';
    }
}
</script>''']
d=difflib.HtmlDiff(wrapcolumn=78)
for index,name in enumerate(files):
    before=subprocess.check_output(['git','show',f'{base}:{name}'],cwd=repo,text=True)
    after=(repo/name).read_text()
    parts.append('<h2>'+html.escape(name)+'</h2>')
    source_id=f'source-{index}'
    destination=out/'copy_sources'/name
    destination.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(repo/name,destination)
    parts.append(f'<div class="toolbar"><button type="button" onclick="copySource(\'{source_id}\')">复制新版整文件</button>'
                 f'<a href="copy_sources/{html.escape(name,quote=True)}" download>下载无行号 .tex 文件</a>'
                 f'<span class="status" id="{source_id}-status" role="status" aria-live="polite"></span></div>')
    parts.append(f'<details><summary>展开新版纯文本（可按段复制，无行号）</summary>'
                 f'<textarea class="source" id="{source_id}" rows="20" readonly spellcheck="false" '
                 f'aria-label="{html.escape(name,quote=True)} 新版完整 LaTeX">{html.escape(after)}</textarea></details>')
    parts.append(d.make_table(before.splitlines(),after.splitlines(),
                              fromdesc='Overleaf 同步版',todesc='本地候选版',context=True,numlines=3))
parts.append('</html>')
(out/'changes.html').write_text('\n'.join(parts))
print('Created changes.html')
