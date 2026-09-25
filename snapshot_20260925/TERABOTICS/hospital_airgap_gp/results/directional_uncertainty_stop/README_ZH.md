# Amplitude/Phase GP 不确定性动态重放

## 一眼结论

这次修正后的实验只使用两个 GP：一个预测 `amplitude_error_log`，另一个预测
`phase_error_log`。没有建立或训练 severity field。两个 GP 的 posterior mean
直接送入没有修改的 original client 判定：

```text
air_gap = (amplitude_error_log <= -1.5) OR
          (phase_error_log <= -1.5)
```

全部 `10` 个保留数据都按 `-Y/-X/+Y/+X` 重放，共
`40` 个相关案例。只有 `-Y` 是物理实测，另外三个方向是确定性旋转
surface，不能视为独立物理数据。每个案例每 `0.5 mm` 更新一次，约
`333` 次 posterior update，并生成一个走完整条路线、不会真正提前停止的
uncertainty-only 视频。

两个特征分别计算 latent confidence bounds：

```text
A_L = mean_A - beta_A * latent_std_A
A_U = mean_A + beta_A * latent_std_A
P_L = mean_P - beta_P * latent_std_P
P_U = mean_P + beta_P * latent_std_P
```

其中 `beta_A=1.824`、`beta_P=2.099`，只用真实 `-Y`
的 LOSO held-out residual 标定到 `95.0%` pointwise
coverage。每个 fold 的特征 mean 和 scale 也只由另外九个训练 surface 固定提供，绝不从
当前 prefix 估计 uncertainty scale，否则在尚未看到信号变化时会产生虚假的窄区间。
随后直接按照 original client 的 OR 逻辑确定状态：

```text
确定是 air  = (A_U <= T) OR (P_U <= T)
确定是 good = (A_L >  T) AND (P_L >  T)
不确定       = NOT(确定是 air OR 确定是 good)
```

停止分数就是整个二维平面中黑色不确定像素的比例。回顾性分析给出的候选 threshold
为 `0.5`：在第一次低于该值时，平均节省 `23.5%` 路径，gap/no-gap
一致率为 `1.000`，相对完整 surface 上 original-client centroid 的 median
offset 为 `0.21 mm`、总体 P90 为 `0.49 mm`。选择时要求每个 synthetic
direction 都满足 binary 和 P90 目标（`1.5 mm`）。它只能作为下一轮前瞻实验
的候选值，不能直接作为机器人安全阈值。

| Synthetic direction | 平均节省路径 | Binary 一致率 | Median offset (mm) | P90 offset (mm) |
|---|---:|---:|---:|---:|
| -Y | 22.2% | 1.000 | 0.22 | 0.38 |
| -X | 24.9% | 1.000 | 0.22 | 0.59 |
| +Y | 23.1% | 1.000 | 0.35 | 0.47 |
| +X | 23.7% | 1.000 | 0.20 | 0.31 |

## 计算速度

在本工作站上，全部 posterior update 平均耗时
`84.1 ms/update`，P95 为
`140.5 ms/update`，不包括视频编码。这说明按采样点
离线更新可行；部署到机器人电脑后仍需重新实测 latency。

## 如何理解

视频中黑色表示 original-client 决策仍不确定，白色表示已经可以确定为 air 或 good。
因此 `uncertainty_fraction` 曲线可以直接用于选择时间与定位误差的折中。这里的 reference
是把 original client 应用于完整插值 amplitude/phase surface 的结果，不是机器人修正
成功率，也不是人工确认的 robot-action ground truth。

`final_deployment_gp_parameters.json` 另外保存了使用全部 10 个保留扫描训练的 kernel
和固定特征尺度，用于未来第 11 个新扫描。如果用它重放这 10 个训练扫描中的任意一个，
只能算 in-sample reconstruction，不能算独立准确率测试。

## 输出

- `videos/*.mp4`：全部 `40` 个 uncertainty-only 完整路线视频
- `uncertainty_traces/*.npz`：每一步 binary uncertainty map 和距离
- `tables/checkpoint_uncertainty.csv`：每 `0.5 mm` 一次更新
- `tables/threshold_sweep.csv`：候选 threshold 的时间/误差折中
- `figures/uncertainty_curves.png`：全部 40 条 uncertainty 变化曲线
- `figures/threshold_tradeoff.png`：路径节省、binary 一致率和 centroid offset
- `final_deployment_gp_parameters.json`：供未来新扫描使用的 all-10 参数
