# 图 3、5、6 更新包

已拉取最新 Overleaf 提交 `a0da58a19f17551878e40a999b778af440d4268b`（2026-09-07 16:19:42 UTC）。没有修改线上文件、发布评论或 resolve 讨论。

## 怎么应用

1. 下载并解压 [三个替换图 PDF](replacement_figures.zip)。将其中的文件上传到 Overleaf 的 `figures/`，覆盖同名旧图。
2. 按 [图注和正文替换稿](01_caption_and_text_edits.md) 应用七处小修改。不用重新上传整篇文章，也不要重复应用旧的整章修改建议。

图 6 的 `summary_metrics.pdf` 没有变化，不需要替换。ZIP 只含以下三个文件：

- [图 3：route_selection.pdf](figures/route_selection.pdf)
- [图 5：hospital_case_study.pdf](figures/hospital_case_study.pdf)
- [图 6 上半部分：validation_evidence_strip.pdf](figures/validation_evidence_strip.pdf)

PNG 预览也放在同一 `figures/` 文件夹。印刷和论文请优先使用 PDF。

## 本轮修改

图 3：图内去掉方向一致性百分比和 centroid 数值，只显示扫描路径、起点、已走过/未走过的部分以及边缘间隙示意。正文同步删除路线研究的方向一致性指标，保留 1.55/1.82 mm 的 centroid 对比。方法中的方向选择和停止稳定性仍保留，它们是控制逻辑，不是这里删除的评估指标。

图 5：显示文字不再包含 T065/T067；编号继续保留在内部来源记录中。保留同一张额头侧视图及相同模型输出，没有换成另一个病例。上例用曲率限制解释：倾斜以贴合一侧，可能在另一侧留下间隙。去掉 global 术语及上例的诊断性质心，保留“不建议倾斜”的输出。下例保留左侧局部间隙及其 1.09 mm centroid offset，不声称已在患者身上执行了成功修正。

图中的 `unregistered` 原意是没有建立内窥镜像素与 THz 坐标的一一对应关系。本轮移除了该标签和对应图注句子；没有因此新增内窥镜上的 THz 质心叠加。THz 质心仍只标在 THz 图上。

图 6：根据你本轮对拍摄顺序的确认，照片标为 Before correction / After correction。没有再次按时间戳否定这组照片的前后用途。THz 图对仍沿用已记录的另一条修正试验，图注只用 `a separate recorded facial correction` 简短区分，避免暗示照片和数值图是同一条采集记录。

## 内窥镜裁切和旋转：还有一项待确认

本轮没有对照片新增旋转或修改接触区域。原绘图程序直接读取两张 `*_endoscope_processed.jpg`；这里同样复用它们，标签改成 `Processed close-up`，不再将已经处理的图简单称为 cropped。

找到的 `/home/xg/Documents/TERABOTICS_inc_photos/image_transformation.py` 包含椭圆窗口几何变换、90°旋转及左右镜像，但该脚本当前指向另一幅 T023 图像，不能据此断言这两幅 processed 图使用了同样参数。已向你询问。确认流程后，可以在图注的 processed close-ups 后补充对应处理步骤；现在没有编造角度或坐标标定。

## 检查

已重新渲染并查看三张图，检查色条、标签与布局；对 PDF 提取文本确认编号、unregistered、global response 和方向一致性百分比已移除。原始照片、既有裁切范围、训练模型及预测数据输入没有改变。来源哈希与医院回放概率哈希记录在 [figure_provenance.json](figure_provenance.json)。

文字补丁已通过原文匹配、无重叠、LaTeX 环境配对和 `git apply --check`。拉取镜像保持干净。没有重编整篇论文，上传后请在 Overleaf 检查图注引起的分页变化。
