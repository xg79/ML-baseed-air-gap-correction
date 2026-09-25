# Table Scan Amplitude/Phase GP 与 Outer-In Early Stopping

## 一眼结论

本实验保留 `table_scan` 和 `table_scan2` 的 `10` 个完整扫描，并从
训练和评估中排除 `3` 个由用户确认无效的采集。处理顺序严格
为：先把 1504 点 raw waveform 插值到 0.5 mm 全平面网格，再按
`air_gap_client_original` 提取 amplitude/phase log-RMSE。训练阶段已打开 kernel
hyperparameter optimization。

主要终点已改为连续 centroid 比较，不再是 11 分类。Reference point 是 original
client 在完整插值 surface 上返回的 largest-cluster centroid；GP point 是仅使用
outer-in prefix 预测出的 centroid。Offset 定义为 `GP - original`：`dx>0` 表示
stage 坐标中偏右，`dy>0` 表示偏上。该 reference 是算法结果，不是独立测得的物理
ground truth。

目前所有采集都把 probe 朝图中的 `-Y` 方向倾斜。为避免这个已知方向被 kernel
学成 `X/Y` 相关性偏好，每张训练 surface 都加入 `0/90/180/270 度`版本，同时将
Matérn-5/2 约束成单一各向同性长度尺度（`lx = ly`）。被留出的扫描及其所有旋转
版本均不会进入该 fold。旋转只是施加坐标旋转对称性，不算新的物理采集数据。

为防止数据泄漏，每次预测一张扫描时都只用另外 `9` 张调两个
kernel。Balanced policy 下，tuned GP 平均节省
`40.9%` 的
`166.2 mm` outer-in 路径。在同时具有两个 centroid 的
`8` 张扫描中，平均 signed offset 为
`dx=-0.67 mm`、
`dy=-0.69 mm`；offset distance
中位数和 90th percentile 分别是
`0.77 mm` 和
`1.90 mm`。

Fixed balanced 平均节省
`33.4%`，offset distance
中位数 / P90 为 `0.65 mm` /
`1.55 mm`。走完整条 4 mm
路线后，tuned 与 fixed 的 centroid offset 中位数分别为
`0.16 mm` 和
`0.16 mm`；平均 mask IoU 为
`0.940` 和
`0.945`。Tuned amplitude/phase empirical 95%
coverage 为 `97.6%` /
`97.1%`。

## Tuned Kernel 精确参数

最终部署 artifact 使用全部 `10` 张保留扫描调参。坐标按 22 mm 视野归一化，
所以物理长度尺度为 `l_normalized * 22 mm`。每张 surface 的 feature target 会单独
标准化，因此 `signal_std` 和 `noise_std` 是标准化 feature 单位。

| Feature GP | `lx = ly` normalized | `lx = ly` mm | signal std | noise std | Optimized NLL | NLL / target | Evaluations |
|---|---:|---:|---:|---:|---:|---:|---:|
| amplitude log-RMSE | 0.264054316 | 5.809194949 | 1.659034498 | 0.276816128 | 4843.227112 | 0.538136346 | 56 |
| phase log-RMSE | 0.269393633 | 5.926659936 | 1.120930879 | 0.339519047 | 5351.940710 | 0.594660079 | 80 |

两个 GP 都使用各向同性 Matérn-5/2 kernel，jitter 为 `1e-6`：

```text
r = sqrt((dx/l)^2 + (dy/l)^2)
k(r) = signal_std^2 * (1 + sqrt(5)r + 5r^2/3) * exp(-sqrt(5)r)
```

Fixed 对照对两个 feature 都使用 `l=0.200000000` normalized
（`4.400000000 mm`）、`signal_std=1.000000000`、
`noise_std=0.080000000`。调参后 amplitude NLL 从
`17984.085532` 降到 `4843.227112`，phase NLL 从
`26152.062132` 降到 `5351.940710`。这只是训练目标改善，
不能单独证明定位更准。

`trained_table_gp_kernel.json` 是使用全部 `10` 张保留 surface 训练出的
最终 artifact。
它保存的是共享 kernel hyperparameters，不是可直接复用的 patient weights；新
扫描仍然需要用自身已经走过的 outer-in 数据建立 posterior。离线训练完成后，
在线预测不会再用测试 surface 调参。比较图使用无泄漏 LOSO tuning：每张 held-out
扫描都只用另外 `9` 张得到自己的 fold-specific 参数，记录在
`tables/fold_kernel_parameters.csv`。这些参数不是上面使用全部扫描得到的最终
artifact；泛化表现应看 LOSO route metrics，而不是 training NLL。

## Early-Stop Policies

| Model | Policy | Stops | Mean selected mm | Mean saved | Centroid pairs | Mean dx mm | Mean dy mm | Median distance mm | P90 distance mm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fixed | permissive | 8/10 | 60.7 | 63.5% | 8/10 | +0.46 | -1.12 | 1.51 | 3.39 |
| fixed | balanced | 8/10 | 110.7 | 33.4% | 8/10 | -0.57 | -0.39 | 0.65 | 1.55 |
| fixed | conservative | 8/10 | 118.2 | 28.9% | 8/10 | -0.40 | -0.32 | 0.45 | 1.55 |
| tuned | permissive | 8/10 | 60.7 | 63.5% | 8/10 | +0.64 | -2.25 | 1.83 | 4.03 |
| tuned | balanced | 8/10 | 98.2 | 40.9% | 8/10 | -0.67 | -0.69 | 0.77 | 1.90 |
| tuned | conservative | 8/10 | 115.7 | 30.4% | 8/10 | -0.43 | -0.75 | 0.76 | 1.88 |

这三个名称是人工定义的停止规则，不是三个不同的训练模型。每到 25 mm checkpoint，
表中全部条件同时满足才允许停止；否则继续扫描。

| Policy | 含义 | 最早停止距离 (mm) | 连续合格 checkpoints | 最低 peak probability | 最少直接测得 air-like 点 | centroid 最大移动 (mm) |
|---|---|---:|---:|---:|---:|---:|
| `permissive` | 最早停止，接受更大的定位误差风险 | 25 | 1 | 0.900 | 3 | 4.0 |
| `balanced` | 默认的时间与定位误差折中 | 50 | 2 | 0.950 | 5 | 3.0 |
| `conservative` | 优先保证 centroid 稳定，牺牲路径节省 | 75 | 2 | 0.975 | 8 | 2.0 |

直接测得的 air-like 点是路径样本满足 original-client 规则
`amplitude <= -1.5 OR phase <= -1.5`，不是 GP 插值出来的点。Peak probability
是完整预测平面上的最大 combined air probability。Centroid movement 比较连续两个
合格 checkpoint。由于 `permissive` 只要求一个 checkpoint，它配置的 4 mm movement
tolerance 不会约束第一次停止。

### 如何阅读 `figures/early_stop_tradeoff.png`

![Early-stop policy 对比](figures/early_stop_tradeoff.png)

- `fixed` 和 `tuned` 表示 kernel 参数来源；横轴三个名称是施加在同一批 GP 预测上的
  early-stop 规则。
- 左图 Mean route distance saved：越高表示节省路径越多、越快。
- 中图 Median centroid offset：相对完整 surface original client 的中位定位偏差，
  越低越好。
- 右图 P90 centroid offset：较差一端的定位偏差，越低越好。
- `balanced` 是当前默认折中，并不表示已经证明最优；`conservative` 会多扫描一些来
  换取更严格的稳定性；`permissive` 节省最多，但当前小数据中的尾部误差明显更大。

Signed mean 可能在不同扫描间抵消，因此 centroid distance 的 median 和 P90 是主要
offset 指标。

## 解释边界

Original-client reference centroid 仍然来自同一次 dense zig-zag 的插值，不是
独立测得的物理 centroid。这些扫描来自同一个 table experiment 的两批采集，不是
独立病人或不同材料。`table_scan2` 的 0/4/8 度已通过 QC manifest 排除。
Early stopping 目前仍是 retrospective replay，正式节省时间需要下一次 stage
prospective scan 验证。
由于实测倾斜目前全部朝 `-Y`，即使 kernel 已保证旋转不偏置，在真实的
`+Y/-X/+X` air gap 上表现如何仍未得到验证。

## 输出

- `trained_table_gp_kernel.json`：全部扫描训练的最终 kernel artifact
- `tables/fold_kernel_parameters.csv`：每个无泄漏 fold 的 tuned parameters
- `tables/quality_excluded.csv`：用户确认无效并排除的采集
- `tables/checkpoint_predictions.csv`：每个 checkpoint 的预测
- `tables/centroid_offsets_by_checkpoint.csv`：每个 checkpoint 的 GP-original offset
- `tables/early_stop_per_scan.csv`：每张扫描的 early-stop 结果
- `tables/centroid_offsets_at_early_stop.csv`：最终选中点的连续 offset
- `figures/`：汇总图和逐扫描图
- `preprocessed_surfaces/`：waveform-first amplitude/phase surfaces；其中保留 QC 排除项仅供
  排查，排除 ID 不会进入训练或评估
