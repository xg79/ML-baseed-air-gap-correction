# 四方向 Force-Prior 双 GP 训练结果

## 一眼看结论

- 已使用全部 **32 组扫描**完成两个独立的各向异性 Matérn-5/2
  kernel 调参（aroundx_towards_neg_y=8, aroundx_towards_pos_y=8, aroundy_towards_neg_x=5, aroundy_towards_pos_x=11）。GP 直接学习 amplitude 与 phase，不使用 severity。
- 每个 kernel 的 likelihood 只使用 inset outer-in 路线上的 **161 个点**：pitch
  `4 mm`、路线域 `[-7,7] mm`、总路程 `80 mm`。完整 2D surface 只用于回放参照，
  没有拿来训练 kernel。
- force 学的是方向性 **mean prior**，不是 kernel 的额外输入。20 组力
  数据通过实机可用的 SNR/集中度门控，并用于学习可部署的 slope；其中
  11 组还与已知物理方向一致，但这部分标签只作为诊断，不参与实机
  选择。另有 5 个 bag 的尾部索引损坏，已用只读顺序解析恢复完整
  接触区间，没有改动原 bag。
- v2 模型可用于有人监督的实机回放，但自动停止仍关闭。下面是在训练时已经看过的
  32 组数据上回放，因此只是偏乐观的 reconstruction sanity check，不能写成新病人
  或新接触面的泛化准确率。
- 当前 force mean **没有改善**训练集内消融结果。`80 mm` 时，相同 kernel 关闭
  force mean 的 THz-only 平均 F1 为 `0.810`、centroid
  中位 offset 为 `1.069 mm`；真实 runtime
  force 门控下分别为 `0.797` 和
  `1.013 mm`。因此 v2 只能作为 A/B 测试
  候选，不能直接宣称优于或替换 THz-only。

## 调优后的参数

lengthscale 按完整 `22 mm x 22 mm` 预测域归一化。

| feature | Lx 归一化 (mm) | Ly 归一化 (mm) | signal std | noise std | target mean | target std | force slope | beta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| amplitude_error_log | 0.0917 (2.02) | 0.0695 (1.53) | 0.7757 | 0.0100 | -1.5047 | 0.9103 | -0.8302 | 2.863 |
| phase_error_log | 0.1261 (2.77) | 0.0997 (2.19) | 0.7757 | 0.0582 | -1.4763 | 0.9085 | -0.8115 | 2.249 |

force mean 的公式是：

`m_f(q) = mu_f + s_force * b_f * (r_force(q) - 0.5)`。

`r_force` 是沿力所指 air-gap 方向从 0 到 1 的平面斜坡，实机衰减系数
`s_force=0.1`；kernel 对
`(feature - m_f) / target_std` 的 residual 调参。实机 force 质量不通过时，自动
回退到常数 mean `mu_f`。

## 训练集内回放

参照结果是把 original-client 规则应用到完整插值 surface：
`amplitude <= -1.5 OR phase <= -1.5`。

`thz_only` 关闭方向 mean；`runtime_force` 只使用实机可获得的 SNR/集中度门控；
`aligned_force` 借助已知实验方向，只是诊断模式，未知实机扫描无法使用。

| 路程 (mm) | 平均 mask F1 | 平均 IoU | centroid 中位 offset (mm) | 不确定区域 | 确定但错误区域 |
|---:|---:|---:|---:|---:|---:|
| 20 | 0.570 | 0.464 | 3.318 | 94.1% | 0.0% |
| 40 | 0.662 | 0.556 | 1.288 | 89.1% | 0.0% |
| 60 | 0.737 | 0.627 | 1.086 | 83.2% | 0.0% |
| 80 | 0.797 | 0.687 | 1.013 | 74.9% | 0.0% |

暂定监控条件是至少扫描 `40 mm` 后，
`uncertain_fraction <= 0.10`。在这次
训练集内回放中，平均选择 `80.0 mm`，
相对完整路线少 `0.0 mm`。这个阈值只做
显示，必须有独立数据验证后才能真的停止 stage。

## 坐标与力标定

- THz 正视图：右为 `+X`、上为 `+Y`。
- robot/force 到 THz：`(x_thz, y_thz) = (x_robot, -y_robot)`。
- XY 跳变使用首触前 `[-0.25,-0.05] s` 的局部基线和首触后
  `[+0.02,+0.15] s` 的响应窗，不再额外反转 gap 方向。
- 文件夹里的已知方向只用于离线标定。新扫描没有该标签，所以 force 偶尔指错方向
  仍是实机风险；`runtime_force` 回放保留了这个真实风险，没有用标签纠正。

## 文件

- `amplitude_phase_force_prior_v2.json`：实机固定参数模型。
- `tables/kernel_parameters.csv`：两个 tuned covariance kernel。
- `tables/force_mean_parameters.csv`：force mean 与 slope。
- `tables/replay_metrics.csv`：逐扫描、逐路程、逐模式结果。
- `tables/replay_summary.csv`：汇总结果。
- `tables/replay_by_direction.csv`：分别汇总 `+X/-X/+Y/-Y`。
- `tables/monitor_threshold_tradeoff.csv`：uncertainty 停止阈值对比。
- `figures/kernel_optimization.png`：调参 objective 变化。
- `figures/force_prior_fit.png`：force mean 拟合检查。
- `figures/representative_seen_replays.png`：5 个代表性回放。
