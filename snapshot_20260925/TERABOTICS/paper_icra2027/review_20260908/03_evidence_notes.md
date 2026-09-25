# 给作者的核对说明（不直接放入正文）

## 本轮范围

最新 Overleaf 提交：`a87fa95915e68999d87691c493710b5eb1cd2910`，2026-09-08 11:05:56 UTC。

本轮导出有 45 条评论线程、46 条消息：原有 31 条内容未变，新增 14 条。所有记录均没有正文高亮位置。评论编号沿用导出顺序，不是凭空重编的优先级。

这轮主要是摘要、引言与系统介绍的修改，不重新选择数据，不改 Methods/Validation 的算法或指标，不改图 3、5、6，不改伦理说明。预览文件不含评论或 Review 记录，不能用整份上传代替 Track Changes。

## 三个写作取舍

1. 摘要保留 Gaussian process regression，满足先前 Junlei 关于明确技术方法的意见；双 GP、训练损失和 kernel 细节继续放 Methods，满足此次“摘要讲大图景”的意见。两条要求可以同时做到。
2. 主要贡献分成预测/提前停止与反馈修正。Markerless 及身体部位扩展仍明确写为本研究实现，只放到系统介绍，不把它改写为别人的工作。
3. 继续使用具体、短句，直接说探头、机械臂、轴向力、内置 stage 分别做什么。没有增加 fancy 模块名字，也没有将措辞修改包装成新的实验证据。

## 结果措辞

- 10/15 = 66.7%：全部已执行修正中，THz 估计的间隙比例减小。不能直接称为完全消除间隙的成功率。
- 6/15 = 40%：达到当前 `a < 0.05` 的操作判据。这个判据是 THz 估计，不是独立测得的真实物理间隙面积。
- 35.9 s、51.2 s、252.9 s：现有 Validation 中提前结束、完成同一 80-mm 稀疏路径、完成密集扫描这三个记录组的中位扫描时间。
- `1 - 35.9 / 51.2 = 29.88%`；`1 - 35.9 / 252.9 = 85.80%`，正文分别四舍五入为 30% 和 86%。
- 这些不是配对的全流程耗时比较。没有计算“先提前停止、随后成功修正”的联合成功率，因此没有按 #36 的字面写成该指标。
- 12 次床面和 12 次志愿者试验包括不执行旋转的情况；不要与 15 次已执行修正混为一个分母。

本轮沿用最新稿件和此前原始记录核对结果；没有重新跑一次模型，也没有重新采集或改变实验结果。

## 核对过的直接文献

- [Young et al., In vivo terahertz sensing of psoriasis and eczema patients](https://pmc.ncbi.nlm.nih.gov/articles/PMC11289274/)：支持皮肤水分/疾病和治疗监测的背景，不代表本方法已能诊断疾病。对应已有 `Young2024Skin`。
- [Young et al., In vivo Terahertz Sensing of Skin Cancer Patients](https://advanced.onlinelibrary.wiley.com/doi/full/10.1002/adpr.202400195)：报告健康和癌变皮肤的 THz 差异，也说明不同患者的对比并不一致。因此写成临床研究动机，没有写成已经验证的筛查准确率。对应已有 `Young2025InVivo`。
- [Dogra et al., Towards autonomous robotic THz-based in vivo skin sensing: the PicoBot](https://www.nature.com/articles/s41598-025-88718-6)：支持 KUKA LBR Med、RGB-D 和力控制平台的来源。对应已有 `Dogra2025PicoBot`。
- [Young et al., Robotically Controlled Terahertz Probe for In Vivo Skin Evaluation: Imaging with the PicoBot](https://link.springer.com/article/10.1007/s10762-025-01055-7)：直接介绍内部 XY stage、扫描探头和接触成像。新增 `Young2025PicoBotImaging`，已核对题名、作者、期刊、卷 46、文章号 36、2025 年和 DOI。
- [Chatelain et al., Confidence-driven control of an ultrasound probe](https://portal.fis.tum.de/de/publications/confidence-driven-control-of-an-ultrasound-probe/) 与 [Jiang et al., Automatic Normal Positioning of Robotic Ultrasound Probe](https://campar.in.tum.de/pub/jiang2020ral/jiang2020ral.pdf)：支持结合图像反馈和力测量来调整超声探头的对比背景。没有将它们说成纯力检测 air gap，也没有声称采用了本项目的同型号传感器。

新增成像论文在其原有装置描述里给出的典型 spot size 约 5 mm、窗口直径 25 mm，与你现在实现/测量中采用的约 3 mm 和 22 × 22 mm 测量场不能自动视为同一规格。本轮只用它引用成像机构，没有用它给当前 3-mm 数字背书，也没有擅自改变 Methods 的当前参数。终稿确定 spot size 来源时，应以你当前光学配置或测量为准。

## 空气参考与标定

已核对本地 `xg/picobotsuite_ws/src/picobot_experiments/scripts/airgap_validation_sweep.py`：`_run_phase` 附近先请求并等待 air reference，再进行力偏置与接触；`_wait_for_airgap_contact` 的说明也明确这一顺序。Methods 原文以 quartz–air reference 定义特征。

因此系统流程只补充空气参考的用途，不照搬旧手持 THz 文献中的额外 quartz-on-quartz baseline、固定等待 60 s 或每日执行次数。相机到机器人坐标的 hand–eye calibration 已在姿态计算段保留；它不是这里的 THz 空气参考。

## 仍需看线上高亮的两条

#34 只知道是在摘要，但具体句子不明；#38 只有 “Unnecessary”。回复文档提供条件式草稿，不自动把这两条判成已解决。

此前已明确需要后续补充的阈值选择记录没有被这次评论解决。本轮保留 Methods 里的原 TODO，避免把语言润色当成证据已经补齐。
