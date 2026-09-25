"""Build source comparison without line numbers, plus a lightweight audit."""
from pathlib import Path
import subprocess,html,difflib,json,re,zipfile
import pymupdf

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
BASE='69a371016d978d75adfe95911c11302eaa4aed71'
files=['sections/01_introduction.tex','sections/04_methods.tex',
       'sections/05_experiments.tex','sections/06_discussion.tex','sections/07_conclusion.tex']
parts=['''<!doctype html><html lang="zh"><meta charset="utf-8"><title>实验与验证修订对照</title>
<style>body{font-family:system-ui,sans-serif;max-width:1480px;margin:30px auto;padding:0 20px;color:#233645}h2{font-size:21px}section{margin:38px 0}.cols{display:grid;grid-template-columns:1fr 1fr;gap:20px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.65 ui-monospace,monospace;background:#f5f7f9;padding:18px}mark{background:#def0e5;color:inherit}.old mark{background:#fce7e5}button{padding:8px 16px;cursor:pointer}.copy{display:none}@media(max-width:850px){.cols{grid-template-columns:1fr}}</style>
<h1>实验与验证修订</h1><p>左：Overleaf 最新版 69a3710；右：本轮修改。无行号，可直接选择文字。按钮复制完整新版 LaTeX，不含标题或编号。未推送。</p>
<p><a href="root.pdf">新版 PDF</a> · <a href="before/root.pdf">修改前 PDF</a> · <a href="REVIEW_NOTES.md">修改说明与评论回复</a></p>''']
counts={}
for i,f in enumerate(files):
 old=subprocess.check_output(['git','show',BASE+':'+f],cwd=REPO,text=True)
 new=(REPO/f).read_text()
 counts[f]={'before_whitespace_tokens':len(old.split()),'after_whitespace_tokens':len(new.split())}
 a,b=[],[]
 ol,nl=old.splitlines(keepends=True),new.splitlines(keepends=True)
 for tag,a0,a1,b0,b1 in difflib.SequenceMatcher(None,ol,nl).get_opcodes():
  for dest,lines in [(a,ol[a0:a1]),(b,nl[b0:b1])]:
   s=html.escape(''.join(lines));dest.append(s if tag=='equal' else '<mark>'+s+'</mark>')
 parts.append(f'<section><h2>{html.escape(f)}</h2><button onclick="copyNew({i},this)">复制新版 LaTeX</button><textarea class="copy" id="src{i}">{html.escape(new)}</textarea><div class="cols"><div><h3>修改前</h3><pre class="old">{"".join(a)}</pre></div><div><h3>修改后</h3><pre>{"".join(b)}</pre></div></div></section>')
parts.append('''<script>async function copyNew(i,b){const t=document.getElementById('src'+i);try{await navigator.clipboard.writeText(t.value)}catch(e){t.style.display='block';t.select();document.execCommand('copy');t.style.display='none'}b.textContent='已复制';setTimeout(()=>b.textContent='复制新版 LaTeX',1600)}</script></html>''')
(HERE/'comparison.html').write_text(''.join(parts))

source='\n'.join((REPO/f).read_text() for f in ['root.tex','sections/03_problem_setup.tex',*files])
labels=re.findall(r'\\label\{([^}]+)\}',source)
refs=re.findall(r'\\(?:eqref|ref)\{([^}]+)\}',source)
assert len(labels)==len(set(labels)), 'Duplicate labels'
assert not set(refs)-set(labels), ('Undefined refs',set(refs)-set(labels))
assert not re.search(r'^(<<<<<<<|=======|>>>>>>>)',source,re.M)
original_root=subprocess.check_output(['git','show',BASE+':root.tex'],cwd=REPO,text=True)
assert (REPO/'root.tex').read_text()==original_root, 'Root/abstract changed'
original_intro=subprocess.check_output(['git','show',BASE+':sections/01_introduction.tex'],cwd=REPO,text=True)
assert (REPO/'sections/01_introduction.tex').read_text().split('The contribution is')[0]==original_intro.split('The contribution is')[0]
metrics=json.loads((HERE/'comparison_metrics.json').read_text())
exp=(REPO/'sections/05_experiments.tex').read_text()
for cohort in ['planar','human']:
 for method in ['gp','linear','nearest']:
  m=metrics[cohort][method]
  assert f"{m['mean']:.2f}\\pm{m['sd']:.2f}" in exp
assert 'tab:settings' not in source
assert 'Operating Settings' not in exp
assert 'increments of $x$' not in exp
audit={'base':BASE,'word_counts_including_tex':counts,'checks':'passed','pages':{}}
for name,p in [('before',HERE/'before/root.pdf'),('after',HERE/'root.pdf')]:
 d=pymupdf.open(p);audit['pages'][name]=len(d)
 if name=='after':
  for page in d:
   assert '??' not in page.get_text(), f'Unresolved reference in {name}'
(HERE/'audit.json').write_text(json.dumps(audit,indent=2)+'\n')
with zipfile.ZipFile(HERE/'changed_files.zip','w',zipfile.ZIP_DEFLATED) as z:
 for f in [*files,'figures/predictor_comparison_review.pdf']:
  z.write(REPO/f,f)
print(json.dumps(audit,indent=2))
