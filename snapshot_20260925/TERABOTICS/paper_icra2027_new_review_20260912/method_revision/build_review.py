"""Generate a copy-friendly source comparison, without line numbers."""
from pathlib import Path
import subprocess
import difflib
import html

repo=Path('/home/xg/Documents/TERABOTICS/paper_icra2027_new_overleaf')
out=Path(__file__).resolve().parent
files=['sections/01_introduction.tex','sections/03_problem_setup.tex',
       'sections/04_methods.tex','sections/05_experiments.tex',
       'sections/06_discussion.tex','references.bib']
head='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>Methods and references review</title>
<style>body{font-family:system-ui,sans-serif;max-width:1500px;margin:28px auto;padding:0 20px;color:#233645}section{margin:36px 0}.cols{display:grid;grid-template-columns:1fr 1fr;gap:20px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 ui-monospace,monospace;background:#f5f7f9;padding:18px}mark{background:#e0f1e8;color:inherit}.old mark{background:#fbe8e6}button{padding:8px 15px;cursor:pointer}h2{font-size:21px}.copy{display:none}@media(max-width:850px){.cols{grid-template-columns:1fr}}</style>
<h1>方法压缩、文献和评论修改</h1><p>左：Overleaf 最新版本 5d5f6cb；右：本轮候选。无行号，可直接选择文字；“复制新版”复制完整 LaTeX，不含标题或编号。本轮未推送。</p>
<p><a href="root.pdf">审阅 PDF</a> · <a href="CHANGES.md">修改说明与评论回复</a></p>'''
parts=[head]
for i,f in enumerate(files):
    old=subprocess.check_output(['git','show','5d5f6cb:'+f],cwd=repo,text=True).splitlines(keepends=True)
    new=(repo/f).read_text().splitlines(keepends=True)
    a,b=[],[]
    for tag,a0,a1,b0,b1 in difflib.SequenceMatcher(None,old,new).get_opcodes():
        for dest,lines in [(a,old[a0:a1]),(b,new[b0:b1])]:
            s=html.escape(''.join(lines))
            dest.append(s if tag=='equal' else '<mark>'+s+'</mark>')
    parts.append(f'<section><h2>{html.escape(f)}</h2><button onclick="copyNew({i},this)">复制新版 LaTeX</button><textarea class="copy" id="src{i}">{html.escape("".join(new))}</textarea><div class="cols"><div><h3>修改前</h3><pre class="old">{"".join(a)}</pre></div><div><h3>修改后</h3><pre>{"".join(b)}</pre></div></div></section>')
parts.append('''<script>async function copyNew(i,b){const t=document.getElementById('src'+i);try{await navigator.clipboard.writeText(t.value)}catch(e){t.style.display='block';t.select();document.execCommand('copy');t.style.display='none'}b.textContent='已复制';setTimeout(()=>b.textContent='复制新版 LaTeX',1600)}</script></html>''')
(out/'comparison.html').write_text(''.join(parts))
print(out/'comparison.html')
