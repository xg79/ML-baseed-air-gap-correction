# 路径与素材索引

原电脑工作区：`/home/xg/Documents/TERABOTICS`。这些绝对路径在另一台机器不会自动存在。

## 已打包

`paper_snapshot_cdf07ac.tar.gz` 是 `paper_icra2027_fullroute_20260913` 的Git tracked文件归档，不是最新版Overleaf验证，不是实际投稿文件证明。没有包含认证helper、review目录、Git数据库或患者原始记录。

入口root.tex；active sections为01_introduction、03_problem_setup、04_methods、05_experiments、06_discussion、07_conclusion；02_related_work虽然存在但未input。引用在references.bib。

实际使用的图件以root/sections中的includegraphics为准；目录内存在旧PDF和不同版本PNG，不能仅按类似文件名选取：

- figures/setup_panel.png：首图；远端最后更新被保留。setup_panel (1).png为同时存在的旧/备份资产，不是默认使用版本。
- figures/picobot_setup.png：系统setup及柔性平面。
- figures/contact_workflow.png：方法流程；同名PDF可能较旧。
- figures/runtime_gp_fields.pdf：特征、uncertainty和contact示例。
- figures/route_selection.pdf：路线图；2026-09-15已将Type3重新导出为嵌入TrueType，数据/几何不变。
- figures/predictor_comparison_compact.pdf：等行程全gap队列均值±SD。
- figures/validation_results.pdf：误差与修正结果。
- figures/human_examples.png：人体修正前后近景及map示例，不自动视为可制作精确同步动画的数据。
- scripts/plot_equal_travel.py：群体曲线重绘与80mm端点口径。
- scripts/plot_route_selection.py：只重绘路线图，PDF字体设为42。

快照内含人体照片等研究资料，仅用于作者自己的项目迁移，不代表公开传播许可。

## 未打包：原始记录/视频/旧项目

- `/home/xg/Documents/TERABOTICS/2026-08-11 10-47-34.mp4`
- `/home/xg/Documents/TERABOTICS/2026-08-11 10-59-22.mp4`

以上只确认文件存在，未查看内容或确认适用于哪次试验，不要凭文件名给它们编故事。

- `hospital_airgap_gp/`：历史训练、部署与医院回放。
- `hospital_airgap_gp/deployment/README_ONLINE_AIRGAP_CLIENT.md`
- `hospital_airgap_gp/results/four_direction_predictive_loss_gp_v3/`：历史v3训练/代表性回放，包含一些旧角度命名；不等同最终统计口径。
- `table_scan/`、`table_scan2/`：床面早期/后期试验；不能因为路径相似就认定全部纳入最终25次。
- `xg/`、`xg2/`：从其他电脑复制的工作区；可能有picobot_ws与roi_detection，运行前自行定位。
- `paper_icra2027/`：原始大项目与旧制图脚本；多个rewrite/review/overleaf文件夹均为历史版本，不优先于cdf07ac或作者提交稿。
- 本地 `paper_icra2027_fullroute_20260913/review/COHORT_CURVE_CORRECTION_20260914.md` 与 `EXPERIMENT_CLARIFICATIONS_20260914.md` 的关键口径已整理到RESULTS_AND_PROVENANCE，不打包review整目录以免带入过期文件或认证工具。

原Overleaf项目ID：6aa28639d571a86dcca3892c。只有用户另行授权同步时才连接；凭据通过安全方式单独配置，本交接包不包含任何token。不要从旧聊天或旧配置中复制密钥进入脚本或文档。

## 版本状态

最后已成功push：cdf07ac，包含正文ground truth统一、8次初始good-contact表述、稀疏路线理由与图5字体修复，合并了远端首图更新。

旧review/root.pdf不是提交稿，且生成时间可能早于最后一次首图合并，因此不打包作为final.pdf。另一台电脑若编译快照，应标working snapshot而非submitted paper。
