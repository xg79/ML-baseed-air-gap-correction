# 本轮审阅说明

基于拉取后的 Overleaf 最新版本 `5d5f6cb`。仅本地修改，未 commit、未 push。

## 范围与结果

- Methods：约 3 页压到约 2 页，含方法总览和实时 GP 图。不缩字体、不改页边距。由四个小节改为三个：空间预测、停止决策、物理修正。
- 去掉标准 GP 后验矩阵公式及逐项符号解释，改引 Rasmussen & Williams；保留特征、力先验、概率、质心与旋转公式。
- 保留 sparse inputs / dense targets、自监督训练、训练时距离分组、力可靠性与 THz-only 分支、实时地图、停止条件及 lift–tilt–recontact。
- 路线探索的比较说明与路线图移到实验的 Scan Comparisons 小节；Methods 保留采用的路线、内缩/间距和理由。
- 正文实际引用从 11 篇增至 23 篇。不是用未引用的 BibTeX 条目凑数。现有 Related Work 文件未被 root.tex 引入，因此新增背景文献放在当前实际编译的 Introduction、Problem Setup 和 Discussion 中，没有恢复一个额外 Related Work 大节。
- 摘要、实验数字和结论不变。训练段只修正了新版本的拼写及 training/validation 混淆；实验处另外接收了从 Methods 移来的路线说明。
- 全文暂仍为 10 页，参考文献扩大。前文整体与实验/讨论还没有做下一轮压缩。

## 截图评论的处理和建议回复

### “Unclear. Are you defining your baselines?”

引言最后一段现在明确分开：

1. GP vs linear interpolation / nearest neighbour：gap localisation；dense scan 提供参考。
2. GP early stopping vs complete sparse / square scan：acquisition effort。
3. Force prior enabled / disabled：力先验贡献。
4. 最后评价实际 correction。

可回复：

> I have clarified the comparisons. Linear interpolation and nearest-neighbour prediction are the localisation baselines, with dense scans as the reference. The complete sparse and square scans are the acquisition-effort comparisons. I have also separated the force-prior comparison and physical correction tests.

### “Human volunteers? …” 与 “assess transfer … unclear”

改为 “on skin at six sites on each of three volunteers”，避免抽象的 transfer 表述，也不需要重复 human volunteers。

可回复：

> I have replaced this with “on skin at six sites on each of three volunteers” and stated what each comparison measures.

### 控制器引用

在 Problem Setup 首次提到 PicoBot compliant impedance controller 的句子末尾引用 Dogra et al.；该论文描述了 Cartesian impedance 与间接 set-point force controller，不是引用一个泛泛的控制理论出处代替平台来源。

可回复：

> I have added the original PicoBot reference where the compliant impedance controller is introduced. Our contact prediction and correction procedure uses that controller.

## 文献补在何处、为什么

| 位置 | 新增至正文的文献 | 支持内容 |
|---|---|---|
| Intro 开头 | Lindley-Hatcher 2021; Hernandez-Serrano 2024 | 皮肤水分与 THz 测量背景 |
| Intro 开头 | Wallace 2006 | 皮肤肿瘤对比的早期实验证据 |
| Intro 接触问题 | Wang 2018; Sun 2018 | 压力及接触时长也影响 THz 响应 |
| Intro 医学机器人相关工作 | Virga 2016; Welleweerd 2020 | 用超声反馈维持/调整探头接触 |
| Intro GP 理由 | Dragiev 2011; Driess 2017 | GP 不确定表面表示与触觉探索 |
| Setup 初始定位 | Chakraborty 2026 | 既有面部定位工作，不重新列为本文贡献 |
| Discussion 临床复杂性 | Young 2024; Ding 2024 | 皮肤状况与水分变化影响信号 |

前人两份 abstracts 用作找文献的线索；优先引用正式研究论文。20–30 篇不是硬性配额，本轮以相关性为依据选到 23 篇。

## 可核查的一手来源

- [PicoBot 与控制器](https://www.nature.com/articles/s41598-025-88718-6)；正文另经 Europe PMC 的全文 XML 核对。
- [THz skin hydration evaluation](https://doi.org/10.1117/1.APN.3.1.016012)
- [Hydration study, Warwick author repository](https://wrap.warwick.ac.uk/id/eprint/144060/)；在线日期为 2020，使用卷 3 第 1 期的 2021 年出版信息。
- [Pressure and skin reflectivity](https://pmc.ncbi.nlm.nih.gov/articles/PMC6491008/)
- [Occlusion effects](https://onlinelibrary.wiley.com/doi/10.1002/jbio.201700111)
- [Basal cell carcinoma spectroscopy](https://pubmed.ncbi.nlm.nih.gov/17059664/)
- [Ultrasound feedback, University of Twente](https://research.utwente.nl/en/publications/automated-robotic-breast-ultrasound-acquisition-using-ultrasound-/)
- [Force-compliant ultrasound, author institution](https://dev.cris.fau-dev.tf.fau.de/publications/291110115/)
- [GP implicit surfaces, author PDF](https://argmin.lis.tu-berlin.de/papers/11-dragiev-ICRA.pdf)
- [GP tactile exploration, author PDF](https://dannydriess.github.io/papers/17-driess-IROS.pdf)
- [Skin hydration variation](https://pmc.ncbi.nlm.nih.gov/articles/PMC11407259/)

## 图 3

先使用内置 imagegen 生成两版候选，再用 SVG/PDF 对紧凑布局做确定性重绘。生成候选存在箭头或漏项问题，没有直接用来表达算法。定稿为矢量图，文字、连线和 schematic feature maps 均可编辑。

- 稿件使用：`figures/contact_workflow_compact.pdf`
- 可编辑：`figures/contact_workflow_compact.svg`
- 重绘脚本：`tools/draw_method_workflow.py`
- 本目录保留两张 imagegen 候选和 `IMAGE_PROMPTS.md`，记录模式与原始提示词。
- 原 `contact_workflow.pdf` 保留，方便回退。

本轮没有重算或改动任何实验测量，也没有把示意地图作为实验结果。
