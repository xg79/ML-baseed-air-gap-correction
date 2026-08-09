# Table Scan 2：Force Directional Prior 回放

## 一眼看结论

- 这次新增内容全部位于本目录，**没有覆盖**原来的 client、kernel、结果或视频。
- 六个 `table_scan2` force bag 均已解析；按照之前的 THz 质量筛选，只对可用的 12/16/20° 做 GP 回放，0/4/8° 仅保留力诊断。
- 每个回放使用**自己对应的 force bag**实时式计算方向：12° 用 12° bag，16° 用 16° bag，20° 用 20° bag。
- 力的绝对大小不映射成 air-gap severity。只使用归一化方向；力幅值仅用于相对 SNR 质量门控。
- 使用相同的 amplitude/phase 双 GP、4 mm outer-in route、0.5 mm 一次更新及 original-client `OR` 规则。没有使用 severity，也没有真正执行 early stop。
- force prior 仅带来很小的改善：三组 centroid-error route AUC 平均改善 `0.024 mm`，但 `uncertainty <= 0.5` 没有更早达到。因此现阶段不能声称 force prior 缩短了扫描。
- 这仍是回放实验，不是机器人安全验证。联合 kernel 包含这三组 `table_scan2`，所以本结果还是 in-sample 对照，不是独立泛化准确率。

## Force contact 提取

Bag 中 `/force_xyz/original` 和 `/force_xyz/biased` 的动态变化一致，只差零偏。本实验读取 `biased`，但所有量都先减接触前基线，因此方向不依赖绝对零点。

1. 对 Fz 平滑，在有效时间窗内找最强负斜率作为接触开始：

   `t_onset = argmin d(smooth(Fz))/dt`

2. 在随后 0.6 s 内找 Fz 最低点作为 PID 接触过冲。
3. 基线使用接触开始前 `0.25...0.05 s` 的中位数；接触响应使用 Fz 最低点后 `0.15...0.35 s` 的中位数：

   `Delta F = median(F_settled) - median(F_baseline)`

4. 图像约定为右侧 `+X`、上方 `+Y`。根据本次已知坐标关系：

   `[Delta Fx_image, Delta Fy_image] = [Delta Fx_sensor, -Delta Fy_sensor]`

5. 先接触方向为归一化后的 `Delta F_image_xy`；air-gap 方向取其反方向。

| 角度 | Delta Fx | Delta Fy | Delta Fz | 推断 gap 方向 (image) | XY SNR | 用于回放 |
|---:|---:|---:|---:|---:|---:|:---:|
| 0° | 0.214 | -0.474 | -1.462 | (-0.411, -0.912) | 20.99 | 否 |
| 4° | 0.037 | -0.317 | -1.048 | (-0.115, -0.993) | 31.74 | 否 |
| 8° | 0.138 | -0.232 | -1.588 | (-0.511, -0.860) | 30.47 | 否 |
| 12° | 0.088 | 0.278 | -1.171 | (-0.302, +0.953) | 21.95 | 是 |
| 16° | 0.039 | 0.362 | -1.713 | (-0.107, +0.994) | 9.16 | 是 |
| 20° | 0.045 | 0.067 | -1.655 | (-0.561, +0.828) | 2.07 | 是，低置信度 |

12/16/20° 的 force 方向都指向图像 `+Y`，与完整 THz original-client mask 的主要 air 区域一致。20° 的方向集中度仍为 0.971，但 XY SNR 只有 2.07。旧候选 adapter 使用 SNR 3；新的监督实机客户端默认使用 SNR 2，使 20° 仍可启用 prior，并在图和输出中明确显示低质量信息。这个门槛仍需独立数据验证。

## Force prior 如何进入 GP

### 方向场

对每个网格点 `q=(x,y)`，把它在 gap 单位方向 `d` 上的投影归一化成 `[0,1]`：接触侧为 0，推断 gap 侧为 1，记为 `r_force(q)`。

### Feature mean

amplitude 与 phase 仍各有一个独立 GP。force 只改变它们的 deterministic mean：

`m_f(q) = mu_f + alpha * s_f * (r_force(q) - 0.5)`

- `mu_f`：联合 10 个有效扫描得到的固定 target mean。
- `r_force(q)`：当前 `table_scan2` 对应 bag 在接触时实时式计算的方向场。
- `alpha=1`：当前临时 trust weight，与绝对力大小无关。
- `s_f`：把无单位方向场换算到 feature 单位的固定斜率。为避免把待回放的完整 `table_scan2` 真值泄漏进 prior，只用第一批 7 个 `table_scan` THz surface 拟合：
  - amplitude：`s_A = -0.171636`
  - phase：`s_P = -0.772117`

负斜率表示越靠近推断 gap 侧，feature 越低、越容易通过 original-client 的 air 阈值。第一批 7 个扫描没有提供 force prior；它们只用于离线确定这两个固定 feature 单位系数。

GP 对当前路径观测的是相对 mean 的 residual：

`mu_post(q) = m_f(q) + K(q,X)[K(X,X)+sigma_n^2 I]^-1[y-m_f(X)]`

force prior 不会修改 kernel，也不会单独降低 posterior standard deviation。相同 kernel 和坐标下，THz-only 与 force-prior 的 latent std 完全相同；mean 移动后，置信区间相对 `-1.5` 阈值的位置会改变，因此最终的 decision-uncertainty map 仍可能改变。

## Kernel、路线和停止量

- Kernel：联合 7 个 `table_scan` 和 3 个有效 `table_scan2` 调出的 isotropic Matérn-5/2。
- Amplitude length scale：`5.809 mm`；phase length scale：`5.927 mm`。
- Outer-in pitch：`4 mm`。
- 连续路径总长度：`166.243 mm`。
- 更新间隔：`0.5 mm`，每组 `334` 个 posterior 状态。
- Original-client 判定：`amplitude <= -1.5 OR phase <= -1.5`。
- 区间：`L=mean-beta*std`、`U=mean+beta*std`；`beta_A=1.824`、`beta_P=2.099`。
- 如果两个 feature 区间仍不能确定 original OR 规则的 air/good 状态，该网格点标为 uncertain。
- 本次只记录候选 `uncertain grid fraction <= 0.5` 的时间，没有停止扫描。

## 回放结果

完整插值 surface 上的 original-client centroid 是这里的 reference，不是“机器人一定可以修正”的 ground truth。

| 角度 | Baseline error AUC (mm) | Force error AUC (mm) | 改善 (mm) | Baseline/force 最终 offset (mm) | `uncertainty<=0.5` 稳定距离 baseline/force (mm) |
|---:|---:|---:|---:|---:|---:|
| 12° | 2.641 | 2.626 | +0.015 | 0.045 / 0.054 | 137.0 / 137.0 |
| 16° | 1.853 | 1.830 | +0.023 | 0.291 / 0.291 | 138.5 / 141.5 |
| 20° | 1.091 | 1.057 | +0.034 | 0.528 / 0.517 | 134.5 / 134.5 |

解释：force prior 在三组的整条 centroid 轨迹上都略有改善，但差异远小于 1 mm；最终 centroid 只在 20° 改善，在 12° 略微变差。uncertainty 门槛没有提前，16° 还晚了 3 mm。因此当前结果说明实现有效但 prior 信息量较弱，而不是证明它可以提前停止。

## 动态结果怎么看

`results/replay/videos/` 中有 12/16/20° 三个完整视频：

- 左侧：THz-only constant mean。
- 右侧：对应 bag 的 force directional mean prior。
- 黑色：该点的 amplitude/phase 区间仍无法确定 original-client air/good 决策。
- 白色：该点已经可以确定为 definite air 或 definite good。
- 视频完整播放 166.243 mm 路线，没有在候选阈值处截断。

`traces/*.npz` 保存每个 0.5 mm 状态。`decision_state` 编码为 `0=definite_good`、`1=uncertain`、`2=definite_air`。

## 下一步

1. 新采一批没有参与 kernel 调参的数据，同时记录同步 force 与 THz；至少包含多个 gap 方向和 good contact。
2. 继续只用单位方向，不标定绝对 force-to-severity。用接触前噪声计算 SNR，并在低 SNR 时退回 THz-only。
3. 在独立训练/验证划分上选择一个固定 `alpha`，比较 `alpha=0, 0.25, 0.5, 1.0`。不能按每个测试 surface 单独选择。
4. Ground truth 同时记录完整 THz map、可见 gap/接触照片，以及机器人修正前后是否真正改善；否则只能评价 map/centroid 重建，不能评价 robot action accuracy。
5. 独立验证通过前，不在实机启用 force-based early stop。

## 文件

- `analyze_force_bags.py`：读取六个 bag、提取接触和生成诊断图。
- `run_force_prior_replay.py`：双 GP baseline/force-prior 完整回放。
- `render_uncertainty_videos.py`：直接从 trace 渲染视频，无需重跑 GP。
- `force_prior.py`：接触提取、方向场和非零 mean prefix GP。
- `candidate_client/`：隔离的实机候选适配器；没有改现有 client。
- `live_client/`：独立的监督实机客户端，含实时 force 订阅、双 GP uncertainty map，且强制完成全路线。
- `results/force_diagnostics/`：六个力诊断及 CSV/JSON。
- `results/replay/`：指标、图、视频和 NPZ traces。

运行：

```bash
python3 hospital_airgap_gp/force_prior_replay_table_scan2/analyze_force_bags.py
python3 hospital_airgap_gp/force_prior_replay_table_scan2/run_force_prior_replay.py --skip-video
python3 hospital_airgap_gp/force_prior_replay_table_scan2/render_uncertainty_videos.py
```
