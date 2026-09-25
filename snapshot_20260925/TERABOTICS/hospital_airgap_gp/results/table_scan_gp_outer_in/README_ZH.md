# Table Scan Amplitude/Phase GP 与 Outer-In Early Stopping

> **已废弃：**此结果包含用户确认无效的 `table_scan2` 0/4/8 度采集。请改用
> `table_scan_gp_outer_in_qc_filtered`。

## 一眼结论

本实验合并 `table_scan` 和 `table_scan2` 的 `13` 个完整扫描。处理顺序
严格为：先把 1504 点 raw waveform 插值到 0.5 mm 全平面网格，再按
`air_gap_client_original` 提取 amplitude/phase log-RMSE。训练阶段已打开 kernel
hyperparameter optimization。

目前所有采集都把 probe 朝图中的 `-Y` 方向倾斜。为避免这个已知方向被 kernel
学成 `X/Y` 相关性偏好，每张训练 surface 都加入 `0/90/180/270 度`版本，同时将
Matérn-5/2 约束成单一各向同性长度尺度（`lx = ly`）。被留出的扫描及其所有旋转
版本均不会进入该 fold。旋转只是施加坐标旋转对称性，不算新的物理采集数据。

为防止数据泄漏，每次预测一张扫描时都只用另外 12 张调两个 kernel。主要的
balanced early-stop policy 下，tuned GP 在
`69.2%` 的扫描上提前停止，平均节省
`27.6%` 的
`166.2 mm` outer-in 路径，binary / exact-label accuracy 为
`13/13 (100.0%; 95% Wilson CI 77.2%-100.0%)` /
`10/13 (76.9%; 95% Wilson CI 49.7%-91.8%)`。
旧 fixed kernel 平均节省
`28.3%`，对应正确数为
`13/13` /
`11/13`。

因此，kernel tuning 在这批数据上**没有提高**重建或 early-stop 位置准确率；它
明确改善的是不确定度校准。完整路线时，tuned amplitude/phase 的 empirical 95%
coverage 为 `97.7%` /
`97.1%`，fixed kernel 为
`85.0%` /
`82.5%`。若下一次实验专门验证新学出的
GP，tuned-conservative 是 tuned policies 中更安全的一项：平均节省
`19.5%`，
exact label 为
`11/13`，
且没有 wrong-location early stop。但只按这 13 张回放结果，fixed-conservative
达到相同 exact-label 数和零 wrong-location early stop，同时节省
`24.1%`，
因此处于 Pareto 优势；目前尚不能证明 tuned GP 应替换 fixed kernel。

走完整条 4 mm outer-in 后，tuned 与 fixed 的平均 mask IoU 分别为
`0.817` 和
`0.843`，exact-label accuracy 分别为
`84.6%` 和
`84.6%`。

## 最终 All-Scan Kernel

| Feature | l normalized | l mm | signal std | noise std | Train NLL gain/value |
|---|---:|---:|---:|---:|---:|
| amplitude log-RMSE | 0.1334 | 2.93 | 1.082 | 0.261 | 2.143 |
| phase log-RMSE | 0.1913 | 4.21 | 0.966 | 0.332 | 2.273 |

`trained_table_gp_kernel.json` 是使用全部 13 张 surface 训练出的最终 artifact。
它保存的是共享 kernel hyperparameters，不是可直接复用的 patient weights；新
扫描仍然需要用自身已经走过的 outer-in 数据建立 posterior。离线训练完成后，
在线预测不会再用测试 surface 调参。
NLL 一列按 target value 做了归一化，并且只是训练目标的改善；这里衡量泛化能力
应看 LOSO route metrics，而不是 training NLL。

## Early-Stop Policies

| Model | Policy | Stops | Mean selected mm | Mean saved | Binary correct | Exact label | Wrong-location early stops |
|---|---|---:|---:|---:|---:|---:|---:|
| fixed | permissive | 10/13 | 73.0 | 56.1% | 13/13 | 9/13 | 3 |
| fixed | balanced | 10/13 | 119.1 | 28.3% | 13/13 | 11/13 | 1 |
| fixed | conservative | 9/13 | 126.2 | 24.1% | 13/13 | 11/13 | 0 |
| tuned | permissive | 10/13 | 78.7 | 52.6% | 13/13 | 9/13 | 3 |
| tuned | balanced | 9/13 | 120.4 | 27.6% | 13/13 | 10/13 | 1 |
| tuned | conservative | 9/13 | 133.8 | 19.5% | 13/13 | 11/13 | 0 |

Balanced policy 从 50 mm 后才允许停止，并要求连续两次 label 稳定、centroid
移动不超过 3 mm、peak air probability >= 0.95，同时路径上至少直接观察到 5
个 air-like 点。

Full-reference label 分布为：`global_gap=9, good_contact=2, middle_center_gap=2`。“Wrong-location early
stop”表示提前判断“存在 gap”是对的，但 3x3/global 位置错了；旧版只统计
good-contact false positive，会把这种机器人方向错误隐藏掉。

## 解释边界

Full-plane reference 仍然来自同一次 dense zig-zag 的插值，不是独立逐像素
ground truth。这 13 张扫描来自同一个 table experiment 的两批采集，不是独立
病人或不同材料。特别是 `table_scan2` 的 0 度数据本身非常 air-like，因此角度
只能作为 metadata，不能直接当 ground-truth label。Early stopping 目前仍是
retrospective replay，正式节省时间需要下一次 stage prospective scan 验证。
由于实测倾斜目前全部朝 `-Y`，即使 kernel 已保证旋转不偏置，在真实的
`+Y/-X/+X` air gap 上表现如何仍未得到验证。

## 输出

- `trained_table_gp_kernel.json`：全部扫描训练的最终 kernel artifact
- `tables/fold_kernel_parameters.csv`：每个无泄漏 fold 的 tuned parameters
- `tables/checkpoint_predictions.csv`：每个 checkpoint 的预测
- `tables/early_stop_per_scan.csv`：每张扫描的 early-stop 结果
- `figures/`：汇总图和逐扫描图
- `preprocessed_surfaces/`：waveform-first amplitude/phase surfaces
