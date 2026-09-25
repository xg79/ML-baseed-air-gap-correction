# 2026-09-13 实验与验证修订

基于刚拉取的 Overleaf `69a3710`。本轮在独立工作目录 `paper_icra2027_review_20260913` 修改，未提交、未推送。你手动更换的首图、setup 图和 methodology 图保留。

## 先看哪里

- [修改后的 PDF](root.pdf)
- [逐段对照：无行号，可复制完整新版 LaTeX](comparison.html)
- [本轮统计数值](comparison_metrics.json)
- [数据与计算脚本](analyse_comparisons.py)
- [仅修改文件的压缩包](changed_files.zip)：5 个 LaTeX 小节和新版预测比较图，不是完整 Overleaf 项目。

如果手动替换正文，请同时上传 `figures/predictor_comparison_review.pdf`。旧图文件仍保留；没有覆盖你手动替换的其他图片。

## 主要变化

实验从原先分散的六个小节合并为四个：

1. **Data and Test Procedure**：32 次训练扫描与独立的 25 + 18 次验证接触；共同的采集流程；实验采用的数值。
2. **Comparison Methods and Contact Measures**：比较方法只在这里定义一次；解释 centroid offset、逐点特征阈值和整体接触接受标准。
3. **Gap Localisation and Scan Time**：一张总表报告两种表面的定位误差和时间；保留两个同路程示例；力先验用一段对应条件的比较说明。
4. **Contact Correction**：合并原来的平面和人体修正小节，只报告机器人移动后的接触变化，不重复定位误差的均值、范围、中位数。

全文从 10 页降为 9 页；正文未缩字号或页边距。Methods 仍约 2 页（含方法图）。主要删去重复定义、重复统计和两张独立参数/force 表；不是靠删除修正结果压缩。

## 本轮新增人体结果

| 方法 | 平面 centroid offset，n=17 | 人体 centroid offset，n=11 |
|---|---:|---:|
| GP | 1.44 ± 0.93 mm | 1.25 ± 0.79 mm |
| 二维线性插值 | 2.24 ± 1.03 mm | 1.97 ± 1.37 mm |
| 最近邻预测 | 2.33 ± 1.57 mm | 2.26 ± 1.76 mm |

均值按接触次数计算，标准差使用样本标准差（n−1）。人体按三位志愿者 4、3、4 次排列；第一位二维线性插值的第四个值为你补充的 2.2 mm。数据来自你提供的已处理结果，本轮没有重新处理原始波形。

总体比较包含 GP 的提前停止策略，插值完成 80 mm；因此没有把这张表说成完全相同扫描预算下的纯算法比较。原有的两个同路程例子另外保留，且仍明确是例子而非总体平均。

## 参数表：如何兼顾两位合作者的建议

- 删除 **Operating Settings** 小节和参数表。
- Methods 用 τ、a_max、L_min、u_max、δ_c 表示特征阈值、接触接受比例、最小行程、不确定比例上限及质心稳定容差；不是再引入新算法名。
- 具体数值留在实验的 Data and Test Procedure 中，按地图/训练、力判断、停止条件三小段说明。
- 使用 “selected through exploratory tests and used for this evaluation”。这表达你实际进行过选择和调试，但没有声称有可展示的最优性证明。
- Discussion 仅加一句参数敏感性仍有待系统分析。不要求你本轮补做或承诺提交新数据。
- −1.5 是逐点判断 air-like 响应的特征阈值；5% 是整片接触的经验接受标准。3-mm spot size 描述适用的探头设置，本轮没有据此声称残余 gap 对皮肤分析完全无影响。

## 对 comments 的处理与可直接回复的英文

### Baselines 不清楚、命名反复（5、7、14、15、17、18）

集中列出 dense scan、complete sparse scan、square scan、linear interpolation / nearest-neighbour prediction，以及 GP without force prior。各自比较的是接触参考、扫描量、预测方法或力先验。插值实现只解释一次，图例也统一名称。

> I have defined the comparisons once in “Comparison Methods and Contact Measures” and used the same names throughout. The dense scan provides the contact reference. The sparse and square scans compare acquisition effort, while interpolation and GP without the force prior test the predictor and force cue.

保留在实验部分而没有全部塞入我们的方法部分，是因为这里描述的是评价用的比较方法，不是又提出一组新算法。

### 32 次训练扫描与 25 次测试的关系（3、4、5）

训练角度按本轮确认写成四方向各 8 次，0–14°，步长 2°。32 次用于学习；25 次是之后的新接触，用来验证。人体另有 18 次接触。

> I have specified the four tilt directions and the 2-degree increments from 0 to 14 degrees. The 32 scans are used for training; the 25 planar contacts are a separate validation collection.

### 参数节与表格（6、25）

> I have removed the separate settings section and table. The method explains the decision rules using symbols, and the experimental procedure states the values used. I describe these as settings selected through exploratory tests, without claiming a systematic optimum.

### 误差、17/11 与时间平均的范围（8、9、10、19）

总表同时报告 offset 和时间。17 = 25−8，11 = 18−7，只有最初存在 gap 的接触进入定位误差统计；时间包含全部 25/18 次。58 mm 明确仅是人体 15 次提前停止的平均，而全部 18 次的平均为 61.7 mm。

> The table now reports localisation error and scan time together. Offset statistics use the 17 planar and 11 volunteer contacts with an initial gap. Time averages include all 25 and 18 contacts, including scans that reached the endpoint. I have also clarified that 58 mm is the mean for the early-stopping volunteer scans only.

稀疏时间仍明确来自行程换算，252.9 s 为记录到的 dense scan 平均值；没有把估计时间改称为独立计时实测值，也没有把一个总体 dense 时间拆成未提供的两组均值。

### 两个阈值被混淆（11）

> I have separated the two thresholds. The feature threshold of −1.5 classifies individual measurements as air-like. The 5% criterion is applied to the resulting gap fraction to decide whether contact is adequate.

### 力先验比较是否重复（12、13、20）

删除单独 force 表，但保留对应条件下的 on/off 结果。这也回应 Junlei 要求的 ablation。没有 force 消融就难以支撑“力先验有帮助”，因此不把结果本身删掉。

> I have removed the separate force table and condensed the result into one paragraph. The matched on/off comparison is retained to show what the force cue contributes beyond THz prediction.

### 删除最后两个修正小节（21、22）

合并两个小节，删除其中重复的 centroid 统计；保留 gap fraction 和实际修正次数。开头明确这与前面的预测评估使用同一批验证接触，但评价的是移动后的物理结果。

> I have merged the two correction subsections and removed the repeated localisation statistics. The remaining section reports the change in contact after robot motion. It uses the same validation contacts and is distinct from evaluating the prediction before correction.

### 引言最后一段（33 和截图）

最后一段现在说明各比较的用途，明确 16.3% / 22.9% 是相对 **complete sparse route** 的平均行程节省，并简要给出 17/17 与 10/11 的修正结果。不把这些百分比归到 dense scan 上。

> I have made the evaluation summary explicit: prediction is compared with interpolation against the dense reference, scanning effort is compared with the complete sparse and square routes, and physical correction is assessed afterwards. The reported percentage saving now names its reference route.

## 没有机械照搬的地方

- 没有删除实际修正结果；它是本文机器人的核心验证。
- 没有将 dense scan 与 GP 都写成等价的预测算法，也没有把相对自身参考的误差列成 0 来冒充准确度证据。
- 没有声称 GP 是所有算法中最优；只报告本次比较的平均结果。
- 没有声称参数已完成系统最优性或敏感性验证。
- 未定位的旧评论（例如 “this figure need to be more informative”“Not very necessary”）不被用来猜测并删除某张图。本轮仅统一已有预测比较图的命名，保持其数据不变。
- 摘要、参考文献、其他引言段落、你手动修改的图均未更改。Discussion 和 Conclusion 只做新人体结果及参数说明所需的少量同步。
