# 医院 THz Air-Gap、连续路线与 Gaussian Process 研究

[English](README_EN.md) | [简要入口](README.md)

## 一眼看到结论

### 2026 年 7 月医院回放更新

最新分析加入了医院 direct baseline、连续的外圈优先 hybrid、病人聚类
bootstrap、Pareto 前沿、paired method contrast 和空间相关性检查。

- 在 200 mm 时，spiral GP 的 balanced operational accuracy 为 `88.2%`，
  比同一路线 direct 高 `5.9` 个百分点，paired 95% CI 为 `0.5-11.7`。
- 完整 direct zigzag 比完整 zigzag GP 更好，分别为 `92.3%` 和 `88.2%`，
  因此 GP 并不普遍占优。
- 严格 spiral policy 中，GP 比同一路线 direct 提前 `10.7 mm` 做决定，
  paired 95% CI 为提前 `4.9-16.3 mm`，但准确度差值的 CI 包含 0。
- Hybrid 在平均 `258.0 mm` 内达到名义 3 mm spot 全覆盖，比 zigzag 12
  短约 `9.6%`，但没有进入回顾性全局 checkpoint Pareto 前沿。
- 严重度相关性从 0.75 mm 内的 `0.903` 降到 7-10 mm 的 `0.044`。GP 适合
  局部插值，不能推断远处孤立 gap。

这些数值仍然使用完整规则型 THz 严重度场作为伪参考。详细结果和采集计划：

- [最新路线结果](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS_ZH.md)
- [下周数据采集计划](NEXT_WEEK_DATA_COLLECTION_PLAN_ZH.md)
- [数据 schema](data_collection_templates/README.md)

### 1. 不用 GP 怎么判断？

不用 GP 也不是只看一个原始幅值或随机猜测。最终合成实验中的直接判断流程是：

```text
新测 1504-point THz waveform
    -> 32 个稳定频率
    -> log amplitude + cos(phase) + sin(phase)
    -> 96 维物理特征
    -> 单点 air-gap probability
    -> 每移动 25 mm 检查已扫 prefix
    -> 取最高 5 个 probability 的平均值
    -> 超过 validation 阈值则提前宣布“已经发现 gap”
```

代码中的名字是 `direct`。它使用与 GP 相同的实测点 probability，但完全不做
二维插值，也不使用 GP posterior。最终 direct 停止阈值 `0.355` 只从
validation 场景选择。

### 2. GP 有没有进一步缩减时间？

**相对完整路线有缩减，但没有证据表明这个缩减是 GP 带来的。**

| 路线 | 完整距离 | Direct 平均节省* | GP 平均节省* |
|---|---:|---:|---:|
| Outer-in spiral | 281.8 mm | 74.9% | 74.9% |
| Zig-zag 12 | 285.0 mm | 69.3% | 68.9% |

\* 只统计存在 gap 的 24 个 synthetic test 场景。

GP 与 direct 的停止距离基本相同。真正省下 stage 距离的是：

1. 路线较早接触到 gap；
2. 已测点出现足够强且稳定的 positive evidence；
3. 系统只做“发现 gap 后停止”，而不是必须完成整个平面。

对于 `good_contact/dry_only`，当前策略不会提前宣布安全，因此仍扫完整路线。
这些百分比是恒定 stage 速度下的距离代理，不包括真实加减速、转角和控制器
延迟。

### 2D surface 能做什么，不能做什么？

把完整医院 raster 插值成 2D surface 后，可以在离线阶段从 surface 上查询
任意连续路线，用于快速比较 zig-zag、spiral 或新 pattern。但是：

- 插值点不是新的独立 THz measurement；
- surface 不能恢复原始 raster 从未测到的高频空间细节；
- 用同一完整 raster 建 surface 再评估路线，只是 retrospective replay；
- synthetic physics surface 可以真正生成任意路线，但存在 sim-to-real gap。

因此 surface 非常适合路线筛选，最终性能仍必须用真实路线重新采集。

### 3. 哪种扫描模式更好？

没有对所有 gap 位置都最好的路线：

| Gap 位置 | Zig-zag GP 中位扫描比例 | Outer-in GP 中位扫描比例 |
|---|---:|---:|
| Left | 17.5% | 26.6% |
| Right | 26.3% | 17.7% |
| Top | 8.8% | 8.9% |
| Bottom | 78.9% | 17.7% |
| Center | 48.2% | 71.0% |
| Global | 8.8% | 8.9% |

因此：

- 如果最终目标确认是“主要位于 probe 边缘、可通过 tilt 修正的 gap”，
  **outer perimeter first 更值得继续实验**。
- 如果 center gap 也必须检测，或者希望完整证明 `good_contact`，
  **12-pass zig-zag 更均衡、更保守**。
- 当前最合理的下一条真实候选路线不是二选一，而是：

```text
先连续扫一圈 outer perimeter
然后不跳跃地进入 zig-zag interior
```

这个 hybrid 已完成回顾性回放，但还没有在真实 stage 上进行 prospective
验证。

### 4. GP 现在究竟有什么用？

GP 的有效收益是场重建，不是发现完全未测量的 gap：

| 路线与距离 | Nearest RMSE | RBF RMSE | GP RMSE |
|---|---:|---:|---:|
| Zig-zag, 100 mm | 0.189 | 0.205 | **0.152** |
| Zig-zag, full | 0.100 | 0.088 | **0.086** |
| Spiral, 100 mm | 0.167 | 0.140 | **0.116** |
| Spiral, full | 0.098 | 0.085 | **0.084** |

但是 nominal 95% GP interval 实际只覆盖约 `55-76%`，明显过度自信。当前
posterior standard deviation 不能作为机器人安全置信度。

## 本分支包含什么

这是上一次 `codex/gp-spatial-baseline-bilingual` push 之后的完整后续：

1. 重新按最新 task prompt 实现医院数据空间 GP。
2. 强制医院分析只使用 `control/ROI`，路径中出现 `excised` 一律拒绝。
3. 比较 prefix、uniform 和 progressive sparse-line pattern。
4. 将“线数”改成真实连续 stage 移动距离，比较 zig-zag 与 outer-in。
5. 明确 stage 不能 teleport；所有最终路线均为连续 polyline。
6. 分析 GP 是否能支持 positive-only early stop。
7. 重构 THz pulse model，加入真实 air-gap layer、dry skin 和二维 spot。
8. 使用确认仅含 air 的本地 calibration 产生 synthetic waveform。
9. 训练 dry-vs-gap 单点模型。
10. 在 160 个 synthetic 场景上比较 direct、nearest、RBF 和 GP。
11. 检查 GP uncertainty calibration，并记录失败之处。

## 研究问题如何演化

### 最初的分类问题

早期工作尝试 LSTM、线性模型和 scan-level class：

```text
good_contact, left, right, top, bottom, global
```

后来计划扩展为 3x3 位置加 `good_contact/global` 的 11 类。但是医院数据有
几个根本问题：

- scar、dryness、凸起和病变会产生类似 air-gap 的 THz 信号；
- 局部曲率可能产生真实 gap，但无法通过旋转 probe 修正；
- 很小的可见 gap 可能不值得调整；
- 位于内部的 signal anomaly 不一定是可调整 air gap；
- scan-level 位置标签数量不足，且人工标签定义仍在变化。

因此本阶段没有硬做 11 类，而把问题分为：

```text
point-level THz gap evidence
        +
2D severity/probability field reconstruction
        +
continuous route positive stopping
```

`correctable_by_tilt / non_correctable / good_contact` 仍然是未来真实机器人
标签，不应由 GP 自动创造。

## 医院数据 GP

### 数据约束

医院 GP 最终使用：

```text
127 scans from 64 patients
control: 64
ROI:     63
excised: 0
```

代码同时检查 manifest 的 `region_type` 和源路径；即使 manifest 写错，只要
路径包含 `excised` 也会拒绝。Calibration 只作为 reference，不作为训练
scan。

### GP target

每个 THz waveform 先使用已有物理规则得到：

```text
amp_gap_evidence   = -amp_error_log
phase_gap_evidence = -phase_error_log
combined_severity  = max(amp_gap_evidence, phase_gap_evidence)
```

GP 输入只有 `(x,y)`，target 是测得点的 `combined_severity`。GP 不直接接收
1504 个 waveform samples。

### Sparse-line 结果

医院完整 scan 多数是约 22 条，而不是最初假设的 24 条。每条被选中的线均匀
抽取 24 点，避免 exact GP 的三次复杂度过高。

| Lines | 最佳 pattern | 扫描比例 | GP RMSE | 质心误差 | 方向一致 | False-safe |
|---:|---|---:|---:|---:|---:|---:|
| 2 | progressive | 9.2% | 0.501 | 3.50 mm | 54.3% | 42.4% |
| 4 | uniform | 18.4% | 0.358 | 2.14 mm | 72.4% | 20.7% |
| 6 | progressive | 27.5% | 0.277 | 1.75 mm | 76.4% | 17.4% |
| 8 | uniform | 36.7% | 0.233 | 1.45 mm | 75.6% | 13.0% |
| 12 | progressive | 54.7% | 0.220 | 1.42 mm | 89.7% | 7.7% |

主要结论：

- 普通 prefix 很差，因为只覆盖平面一侧。
- 空间覆盖顺序比“是否使用 GP”更重要。
- GP 没有稳定胜过 RBF、linear 或 nearest。
- 8-line uniform 的 nominal 95% coverage 只有 73.9%。
- 完整 THz severity 仍不是独立人工 air-gap ground truth。

详细聚合结果：

- [GP_RECONSTRUCTION_RESULTS.md](results/hospital_sparse_gp/GP_RECONSTRUCTION_RESULTS.md)
- [gp_reconstruction_summary.csv](results/hospital_sparse_gp/gp_reconstruction_summary.csv)

## 医院连续路线回放

下面记录的是较早的四路线回放。当前路线结论应以包含 direct、hybrid、病人
bootstrap 和 Pareto 的[最新结果](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS_ZH.md)
为准。

Sparse-line 比较把“线数”当作时间代理，但真实系统耗时主要来自 stage 移动。
因此第二步将医院完整 raster 构成回放表面，再测试连续路线。

### 路线

```text
zigzag_12:       约 285 mm，12-pass 全覆盖
spiral_overlap:  约 287 mm，外圈到内圈，相同 overlap
zigzag_8:        约 197 mm，激进 3 mm pitch
spiral_3mm:      约 201 mm，激进 3 mm pitch
原始医院 raster: 平均约 490 mm
```

12-pass zig-zag 与 overlap spiral 的完整距离几乎相同，因此 spiral 的价值
不是缩短完整路线，而是改变“先看到哪里”。

相同 200 mm stage budget：

| Route | GP RMSE | 质心误差 | 方向一致率 | 漏掉动作 |
|---|---:|---:|---:|---:|
| Spiral overlap | 0.253 | 1.54 mm | 85.8% | 8.3% |
| Zig-zag 12 | 0.277 | 1.83 mm | 81.1% | 16.7% |

医院回放中的 positive-only stop 可以缩短约 24-26%，但 no-action scan 的错误
提前动作仍为 9.3%，不能接机器人。要求 3 个稳定 checkpoint 后，错误方向
下降，但节省只剩约 11%，no-action error 仍未消失。

这里没有真实 spiral 医院采集，数值来自完整 raster 的表面回放，不能当作
prospective clinical validation。

详细结果：

- [ROUTE_EXPERIMENT_RESULTS_ZH.md](results/hospital_route_replay/ROUTE_EXPERIMENT_RESULTS_ZH.md)
- [ROUTE_EXPERIMENT_RESULTS.md](results/hospital_route_replay/ROUTE_EXPERIMENT_RESULTS.md)

## Synthetic THz 物理模型

### 原脚本问题与修正

本地 `THz_pulse_modelling.py` 已保留不变，新实现隔离在
`scripts/thz_physics_model.py`。

原脚本虽然创建了 `d_air_i`，但该值没有进入最终 `n_list/d_list`，所以修改
air gap 实际不会改变 multilayer Fresnel model。新模型明确使用：

```text
air -> quartz -> air gap -> 12 SC layers
    -> 6 epidermis layers -> dermis
```

### Calibration

使用确认仅测量 air 的本地 calibration：

```text
effective reference frequency: 0.721 THz
time-domain noise std:          0.0201
waveform length:                1504
```

Calibration 文件包含医院仪器 reference，不提交到公开仓库。配置中的相对
路径由使用者提供。

### Skin 与 gap 参数

```text
H0 normal: 0.15-0.35
H0 dry:    0.05-0.15
H1:        0.50-0.70
H2:        0.60-0.80
d0:        20-50 um
d1:        70-100 um
air gap:   0-2.0 mm, 25 um library step
visible maxima: 0.5, 0.75, 1.0, 1.5, 2.0 mm
```

Dry patch 只改变 `H0`。这能验证“含水量下降”和“真实 air layer”在当前模型
内是否可区分，但还没有模拟 scar、粗糙度和病变。

### Frequency-dependent spot

当前显式假设：

```text
FWHM(f) = 3 mm * 0.721 THz / f
```

在 `0.15-1.20 THz` 内为 `14.42-1.80 mm`。每个频率对二维 complex electric
field 做 coherent Gaussian average，而不是对最终 label 做 blur。这个公式
需要未来用真实 beam profile 替换。

### 物理预处理修正过程

第一版等间隔取 32 个频率时，部分频点落在 quartz-air Fabry-Perot null，
除以 reference 后产生不真实尖峰。最终流程改成：

1. 将频带分成 32 个小区间；
2. 每个区间选择 reference power 最大的稳定频点；
3. 避开低 SNR null；
4. 按 calibration noise 推导 complex spectral noise。

Physics sweep 中：

```text
dry H0=0.10 feature distance: 0.231
0.05-2.0 mm gap distance:     2.67-3.29
```

这说明在同一个 simulator family 内 dry 与 gap 可分，不代表真实皮肤达到
同样结果。

## Synthetic dataset 与训练

最终数据经历了几次必要修正：

1. 早期 edge gap 覆盖整条边，过于容易检测；
2. 改为接触边界但沿边局部化的 wedge/ellipse；
3. 场景从 72 增加到 160；
4. checkpoint 从 50 mm 细化到 25 mm；
5. profile 从 8 增加到 10，避免 test 只有一个 skin profile；
6. 最终 profile 严格按 `6 train / 2 validation / 2 test` 隔离。

最终数据：

```text
160 scenarios
96 train / 32 validation / 32 test
20 scenarios per class
22 x 21 mm field
0.5 mm grid, 45 x 43 = 1935 points
8 complete 1504-sample waveform examples per scenario
```

场景类：

```text
good_contact, dry_only,
left_gap, right_gap, top_gap, bottom_gap,
center_gap, global_gap
```

单点模型为带 L2 regularization 的 logistic model，不依赖本机损坏的
scikit-learn。输入是 32 频率的 `log amplitude/cos phase/sin phase`，
共 96 维。

| Split | Accuracy | Sensitivity | Specificity | Precision | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Train | 97.36% | 99.89% | 96.66% | 89.18% | 99.95% |
| Validation | 96.15% | 99.88% | 95.09% | 85.23% | 99.94% |
| Test | 96.79% | 99.86% | 96.01% | 86.44% | 99.93% |

这些是 synthetic-domain 数字，不能作为临床 accuracy。

## Direct、Nearest、RBF 与 GP

### Direct

```text
score = mean(top 5 observed point probabilities)
stop when score >= validation-selected threshold
```

优点：

- 计算最简单；
- 不需要二维拟合；
- 一旦路线实际扫到强 gap，可立即停止；
- 本实验中与 GP 一样省时。

缺点：

- 不输出 gap 范围和质心；
- 没有对未测区域的 uncertainty；
- 少量异常高点仍可能触发，需要稳定性规则和 real calibration。

### Nearest

优点是快并保留边界；缺点是单个高点会复制到大 Voronoi 区域，可能让停止
score 看起来过强，也没有 uncertainty。

### RBF

RBF 产生平滑场，部分重建结果接近 GP，计算和解释更简单；但没有概率意义的
posterior uncertainty，外推可能出现不稳定形状。

### GP

使用 normalized `(x,y)` 和 Matérn-5/2 kernel，最多 192 个 prefix 观测。
positive-stop score 使用：

```text
top 1% mean of (posterior mean - 0.5 * posterior std)
```

优点：

- 相同距离下通常有最低全场 RMSE；
- 可输出 posterior mean/std；
- 可在看到局部 gap 后估计空间范围。

缺点：

- 不能发现完全没有邻近观测的 isolated gap；
- exact GP 随观测数呈三次复杂度；
- early centroid 不总是优于 nearest/RBF；
- 当前 uncertainty 明显过度自信；
- 没有额外缩短 stopping distance。

## Synthetic 路线最终结果

Test 包含 24 个 gap 和 8 个 `good_contact/dry_only` 场景。所有 stopping
threshold 只用 validation 选择。

| Route | Method | Gap detected | Negative false stop | Median scanned | Mean saved on gaps |
|---|---|---:|---:|---:|---:|
| Spiral | Direct | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | Nearest | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | RBF | 24/24 | 0/8 | 17.7% | 75.6% |
| Spiral | GP | 24/24 | 0/8 | 17.7% | 74.9% |
| Zig-zag | Direct | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | Nearest | 24/24 | 0/8 | 21.9% | 69.7% |
| Zig-zag | RBF | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | GP | 24/24 | 0/8 | 21.9% | 68.9% |

`0/8` 只是少量理想 synthetic negative，不是现实 false-positive guarantee。

### GP uncertainty

| Route | 25 mm nominal-95% coverage | Full-route coverage |
|---|---:|---:|
| Zig-zag | 74.1% | 56.0% |
| Spiral | 75.8% | 54.8% |

随着观测增多，posterior std 下降得比实际误差更快，所以 full-route coverage
反而更差。这说明固定 kernel、non-Gaussian probability target、point-model
uncertainty 未传播和 simulator mismatch 都必须处理。

完整结果：

- [SYNTHETIC_THZ_GP_RESULTS_ZH.md](results/synthetic_route_gp/SYNTHETIC_THZ_GP_RESULTS_ZH.md)
- [SYNTHETIC_THZ_GP_RESULTS.md](results/synthetic_route_gp/SYNTHETIC_THZ_GP_RESULTS.md)

## GP、SLAM 与自适应路线的关系

当前 GP 不是 SLAM：

- stage 的 `(x,y)` 已知，不需要估计机器人 pose；
- GP 只估计 contact/gap spatial field；
- SLAM 的核心是同时定位和建图，而这里没有 localization ambiguity。

二者相似之处是都维护“空间 map + uncertainty”，所以 GP 可以成为未来 active
sensing 的一部分。真正对应最初自适应路线想法的算法应当是：

```text
根据已经测到的局部 evidence 和 map uncertainty
选择下一段相邻、连续的 stage path
最大化 expected action information / travel distance
```

这个目标必须显式加入：

- stage 不能 teleport；
- 移动耗时比 THz sampling 更重要；
- 转向、速度和加速度有成本；
- 未测区域不能因为 GP mean 较低就被宣布安全；
- 一旦有足够 positive action evidence 可以停止；
- negative/good-contact stop 必须满足更严格的 coverage 和 risk 条件。

当前实验只比较固定连续路线，没有实现在线 next-segment replanning。因此结果
不能表述为“已经完成 GP-SLAM”。

## 代码结构

```text
hospital_airgap_gp/
├── README.md
├── README_ZH.md
├── README_EN.md
├── requirements.txt
├── configs/
│   ├── gp_config.yaml
│   ├── route_experiment.yaml
│   └── synthetic_thz_config.yaml
├── scripts/
│   ├── inspect_gp_inputs.py
│   ├── build_severity_dataset.py
│   ├── select_sparse_lines.py
│   ├── fit_gp_reconstruct.py
│   ├── evaluate_gp_reconstruction.py
│   ├── run_gp_pipeline.py
│   ├── route_common.py
│   ├── run_route_experiment.py
│   ├── thz_physics_model.py
│   ├── synthetic_thz_common.py
│   ├── generate_synthetic_thz_dataset.py
│   └── run_synthetic_gp_experiment.py
└── results/
    ├── hospital_sparse_gp/
    ├── hospital_route_replay/
    ├── synthetic_thz/
    └── synthetic_route_gp/
```

## 复现

安装：

```bash
python3 -m pip install -r hospital_airgap_gp/requirements.txt
```

医院 pipeline 需要本地私有 manifest、raw scans 和 feature cache：

```bash
python3 hospital_airgap_gp/scripts/run_gp_pipeline.py
python3 hospital_airgap_gp/scripts/run_route_experiment.py
```

Synthetic pipeline 需要将配置中的 calibration path 指向本地 air-only
calibration：

```bash
python3 hospital_airgap_gp/scripts/generate_synthetic_thz_dataset.py

OPENBLAS_NUM_THREADS=4 \
python3 hospital_airgap_gp/scripts/run_synthetic_gp_experiment.py
```

公开仓库不包含：

- 医院 raw waveform、照片或逐病人输出；
- calibration 文件；
- 111 MB 的 generated synthetic dataset；
- 20 MB reflection library。

这些文件由脚本本地重建，避免把 patient-linked 文件和大 binary 提交到 Git。

## 当前研究判断

1. **省时间的第一来源是路线和 positive stopping，不是 GP。**
2. **GP 的当前价值是重建二维场；uncertainty 尚不可用。**
3. **Outer-first 更适合 edge prior，zig-zag 更适合未知位置与完整覆盖。**
4. **不能使用 synthetic accuracy 宣称临床性能。**
5. **不能提前宣布 good contact，除非 real validation 证明未观测区域风险足够低。**
6. **actionable/non-actionable 标签最终仍然需要人工和机器人动作定义。**

## 下一步实验

1. 测量真实 frequency-dependent beam profile。
2. 使用已知 gap thickness、dryness 和 curvature 的 phantom。
3. 加入 roughness、scar、lesion、curvature、reference drift 和 stage error。
4. 在同一物理状态随机交替采集 zig-zag、outer-in 和 hybrid。
5. 保存真实 stage 时间、速度、加速度和转角停顿。
6. 独立 patient/session 校准 point probability 和 GP uncertainty。
7. 主要终点使用 false action、missed actionable gap、方向误差和真实节省秒数，
   而不是只看 map RMSE。
