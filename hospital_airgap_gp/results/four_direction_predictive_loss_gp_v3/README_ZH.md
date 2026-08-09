# 基于预测损失的双 GP Kernel 调参

## 一眼看结论

- GP 的实机输入仍然只是 **4 mm pitch 的 inset outer-in 路线上 161 个测量点**；
  预测时不会把完整 surface 输入模型。
- 离线调参时，使用同一扫描对应的完整 amplitude 和 phase surface 监督路线外预测，
  并排除路线周围 `1.5 mm` 的 THz spot 半径。Amplitude 与
  phase 仍是两个独立的 Matérn-5/2 GP。
- loss 对全部 **32 组扫描**等权，并对三档路线外距离等权，避免数量多的
  远处像素或容易预测的路线附近像素主导调参。
- v3 目前只是候选模型，**没有覆盖 live client**。训练 context 和完整目标来自同样
  的扫描，所以这里是 seen-scan predictive-fit 检查，不是新病人泛化准确率。
- 路线外连续 feature RMSE 虽然改善，但 original-client 的 `-1.5` mask 没有改善：
  mean F1 从 `0.804` 变为
  `0.702`。因此单独使用 predictive RMSE 还不能
  作为最终任务 loss。
- **Amplitude, Phase** 达到了搜索边界。因此这些参数是受约束的候选值，不是无约束
  optimum；这也是不能直接安装 v3 的另一个原因。

## 与 Route-Likelihood v2 对比

| feature | v2 路线外 RMSE | v3 路线外 RMSE | 变化 | v2 95% coverage | v3 95% coverage |
|---|---:|---:|---:|---:|---:|
| amplitude_error_log | 0.9508 | 0.7557 | +20.5% | 0.826 | 0.874 |
| phase_error_log | 0.7180 | 0.5477 | +23.7% | 0.904 | 0.951 |

这里“路线外”指距离任一路线测量点超过 `1.5 mm` 且完整
surface 插值有效的位置。表格是逐扫描 RMSE 的平均值；优化 loss 还会对三个距离档
分别等权。

## 80 mm 时的 Original-Client 决策检查

两个模型都输入完整 80 mm outer-in 路线，最终 mask 保持原规则：
`amplitude <= -1.5 OR phase <= -1.5`。

| model | mean mask F1 | mean IoU | centroid 中位 offset (mm) | p90 offset (mm) | gap presence agreement |
|---|---:|---:|---:|---:|---:|
| route_nll_v2 | 0.804 | 0.694 | 0.959 | 4.495 | 1.000 |
| predictive_loss_v3 | 0.702 | 0.613 | 1.151 | 2.661 | 0.906 |

v3 更擅长减小数值较大的连续 surface error，但这种平滑也让一部分值跨过固定阈值，
所以 mask 变差。不能只按 RMSE 选择它。下一版 objective 应继续保留 amplitude/phase
predictive RMSE，同时平衡 decision boundary 两侧的目标；权重必须由独立扫描集确定。

## 调参结果

坐标按完整 22 mm 扫描域归一化，括号内是 mm。

| feature | Lx 归一化 (mm) | Ly 归一化 (mm) | signal std | noise std | 平衡 raw RMSE | 各向同性 normalized RMSE | beta95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| amplitude_error_log | 0.3076 (6.77) | 1.0000 (22.00) | 3.0000 | 0.2869 | 0.9892 | 1.1220 | 3.642 |
| phase_error_log | 1.0000 (22.00) | 1.0000 (22.00) | 2.7902 | 0.6009 | 0.7060 | 0.8553 | 3.787 |

## Predictive Loss 原理

对于 feature `f` 和扫描 `s`，outer-in 路线数据作为 GP context：

`y_s = (f_s(X_route) - m_s(X_route)) / sigma_f`。

给定候选 kernel 参数后，在完整网格上的条件均值为：

`mu_s(X_full) = K_fr (K_rr + sigma_n^2 I)^(-1) y_s`。

优化目标是带权完整 surface 误差的平方根：

`L_RMSE = sqrt(sum_s sum_q w_sq (mu_s(q) - y_s_full(q))^2)`。

权重总和为 1；每组扫描等权；每组扫描中的 `1.5-2.5 mm`、`2.5-4 mm`、
`>4 mm` 三个距离档等权。无效插值点和已经被 spot 覆盖的区域不进入 loss。

仅靠 posterior mean RMSE 可以确定 `Lx`、`Ly` 和 nugget ratio
`sigma_n/sigma_f`，但无法唯一确定 covariance 的绝对尺度。因此 RMSE 调参后，再用
conditional Gaussian predictive likelihood 标定 signal/noise 绝对尺度；最后用路线外
误差除以 latent standard deviation 的加权 95% 分位数标定 `beta95`。

力仍然只是较弱的方向性 mean prior，不是 covariance kernel 的输入。强度为
`0.05`；力质量不合格时 client 仍回退到常数 mean。

lengthscale 搜索上限被有意限制为一个归一化完整视野（`22 mm`），signal standard
deviation 上限为 `3.0`。达到边界只说明 plain predictive objective 在当前数据内偏好
更平滑、更大尺度的模型，并不能证明继续增大 lengthscale 可以泛化。

## 输出文件

- `amplitude_phase_predictive_loss_v3_candidate.json`：可加载的候选参数，未安装到实机。
- `tables/kernel_parameters.csv`：v3 kernel 和 objective 结果。
- `tables/predictive_metrics.csv`：逐扫描完整 surface 预测指标。
- `tables/predictive_summary.csv`：v2/v3 汇总对比。
- `tables/decision_metrics.csv`：逐扫描 original-client mask/centroid 检查。
- `tables/decision_summary.csv`：80 mm 时的 v2/v3 任务指标。
- `tables/optimizer_trace.csv`：所有调参 objective evaluation。
- `figures/kernel_optimization.png`：RMSE 优化过程。
- `figures/rmse_by_route_distance.png`：误差随距路线距离的变化。
- `figures/representative_prediction.png`：一个完整目标、预测和误差示例。

## 局限与下一步验证

当前路线 feature 是从完整插值 surface 上回采的，因此插值预处理本身可能使用了物理
路线外的原始测量。排除一个 spot 半径可以减少直接重叠，但不能把它变成前瞻性实机
验证。下一步应冻结 v3 参数，在一组全新的真实 outer-in 扫描上预测，再用该次 withheld
完整扫描作 reference；通过后才能考虑替换 v2。
