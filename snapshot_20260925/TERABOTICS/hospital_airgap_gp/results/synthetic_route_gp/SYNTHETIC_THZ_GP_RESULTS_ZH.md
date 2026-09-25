# 合成 THz 信号与连续路线 GP 实验

## 实验目的

本实验先用 `/home/xg/Documents/THz_pulse_modelling.py` 的多层皮肤模型生成
可控的二维 THz 数据，再回答两个问题：

1. 仅改变表层含水量 `H0` 时，模型能否把 dry skin 与真实 air gap 分开？
2. 在连续 `zig-zag` 或外圈优先回形路线中，GP 能否比已测点更早停止，或者
   用更少的 stage 距离重建 air-gap 场？

这是合成域可行性实验，不是医院数据或机器人控制验证。

## 物理模拟

原始脚本没有被修改。独立实现位于：

```text
hospital_airgap_gp/scripts/thz_physics_model.py
```

主要修正和扩展：

- 使用 `26.04.25/T030/calibration.npz` 的 air-only calibration 恢复入射脉冲
  和噪声水平。
- T030 的功率加权参考频率为 `0.721 THz`，时域噪声标准差为 `0.0201`。
- air-gap 层明确插入 `quartz -> air gap -> stratum corneum`，而不是只计算
  一个没有进入 Fresnel 层列表的 `d_air` 变量。
- air-gap 库为 `0–2.0 mm`，间隔 `25 µm`。可见 gap 场景使用
  `0.5/0.75/1.0/1.5/2.0 mm` 最大厚度；另外验证了 `0.05–0.2 mm`
  灵敏度。
- dry skin 只改变 `H0`，范围为 `0.05–0.15`；正常 `H0` 为
  `0.15–0.35`。
- spot 使用 coherent Gaussian electric-field average：

```text
FWHM(f) = 3 mm * 0.721 THz / f
```

  因此在 `0.15–1.20 THz` 频带内为 `14.42–1.80 mm`。这是当前明确记录的
  光学假设，还不是实测 beam profile。
- 32 个频率特征从每个子频带中 reference 功率最高的位置选择，避开
  quartz-air Fabry-Pérot 零点。频谱中加入了由 T030 噪声推导的复噪声。

物理 sweep 中，dry `H0=0.10` 相对正常接触的 96 维特征距离为 `0.231`，
而 `0.05–2.0 mm` gap 的距离为 `2.67–3.29`。这说明该物理模型内幅值和
相位联合特征可以区分 dry 与 gap，但不代表真实皮肤中也能达到同样分离度。

## 合成数据

```text
场景总数:       160
train/val/test:  96 / 32 / 32
每类场景:       20
平面:           22 x 21 mm
网格:           0.5 mm, 45 x 43 = 1935 points
```

八类场景为：

```text
good_contact, dry_only,
left_gap, right_gap, top_gap, bottom_gap,
center_gap, global_gap
```

四个 edge gap 均接触对应边界，但沿边方向局部化，不再使用覆盖整条边的过于
简单场景。10 个皮肤 profile 按 `6 train / 2 validation / 2 test` 完全隔离；
test profile 没有进入单点分类器训练。每个场景还保存 8 条完整的
1504-sample waveform 用于追溯。

## 单点 gap 模型

单点模型输入为 32 个稳定频率上的：

```text
log amplitude, cos(phase), sin(phase)
```

共 96 个特征。阈值只用 validation 数据选择，并要求至少 95% specificity。

| Split | Accuracy | Sensitivity | Specificity | Precision | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Train | 97.36% | 99.89% | 96.66% | 89.18% | 99.95% |
| Validation | 96.15% | 99.88% | 95.09% | 85.23% | 99.94% |
| Test | 96.79% | 99.86% | 96.01% | 86.44% | 99.93% |

这些数字说明模拟器内部的 dry-vs-gap 任务是可学习的。因为训练和测试都来自
同一个多层模型，它们不能作为临床准确率。

## 连续路线

两条路线都从左上角开始，spot 采样间隔 `0.5 mm`，每 `25 mm` 作一次在线
判断：

| Route | Length | Samples | Coverage design |
|---|---:|---:|---|
| `zigzag_12` | 285.0 mm | 573 | 12-pass continuous zig-zag |
| `spiral_outer_in` | 281.8 mm | 575 | 1.91 mm pitch outer-to-inner spiral |

GP 最多使用当前 prefix 中均匀抽取的 192 个观测。停止策略仅允许提前宣布
“发现 gap”；没有实现提前宣布 `good_contact`。

四种方法均在 validation 上独立选停止阈值。test 中有 24 个 gap 场景和
8 个 `good_contact/dry_only` 场景：

| Route | Method | Gap detected | Negative false stop | Median scanned fraction | Mean saved fraction over all gaps |
|---|---|---:|---:|---:|---:|
| Spiral | Direct points | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | Nearest | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | RBF | 24/24 | 0/8 | 17.7% | 75.6% |
| Spiral | GP lower confidence bound | 24/24 | 0/8 | 17.7% | 74.9% |
| Zig-zag | Direct points | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | Nearest | 24/24 | 0/8 | 21.9% | 69.7% |
| Zig-zag | RBF | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | GP lower confidence bound | 24/24 | 0/8 | 21.9% | 68.9% |

这里 `0/8` 只来自少量且理想化的合成 negative，不能解释为真实系统
false-positive rate 为零。Nearest 的低 validation threshold 会把一个高点
复制到较大 Voronoi 区域，因此它虽然更早触发，却没有 GP uncertainty，
不应直接理解为更安全。

## 路线与 gap 位置

下面是 GP 策略在 test 中按位置的 median scanned fraction：

| Gap location | Zig-zag | Outer-in spiral |
|---|---:|---:|
| Left | 17.5% | 26.6% |
| Right | 26.3% | 17.7% |
| Top | 8.8% | 8.9% |
| Bottom | 78.9% | 17.7% |
| Center | 48.2% | 71.0% |
| Global | 8.8% | 8.9% |

外圈优先明显改善 bottom/edge gap，但会很晚才看到 center gap。也就是说，
回形路线不是普遍更好；它的价值取决于“机器人可修正的 gap 是否主要位于
边缘”这一真实分布。GP 无法在路线完全没有接近 center gap 时凭空发现它。

## 场重建

在相同 stage 距离下，GP posterior mean 的全场 RMSE 通常优于 nearest 和
RBF。例子：

| Route and distance | Nearest RMSE | RBF RMSE | GP RMSE | GP median centroid error |
|---|---:|---:|---:|---:|
| Zig-zag, 100 mm | 0.189 | 0.205 | **0.152** | 3.02 mm |
| Zig-zag, 150 mm | 0.153 | 0.171 | **0.119** | 1.43 mm |
| Zig-zag, full | 0.100 | 0.088 | **0.086** | 0.53 mm |
| Spiral, 100 mm | 0.167 | 0.140 | **0.116** | 1.24 mm |
| Spiral, 150 mm | 0.168 | 0.134 | **0.122** | 1.08 mm |
| Spiral, full | 0.098 | 0.085 | **0.084** | 0.49 mm |

GP 的全局 RMSE 较低不等于 early centroid 一定最好。例如 zig-zag 100 mm
时，nearest 的 centroid error 为 `2.41 mm`，低于 GP 的 `3.02 mm`。
完整路线时三种方法的 centroid 均约 `0.48–0.53 mm`，差别很小。

## GP uncertainty

当前 GP 的 nominal 95% posterior interval 明显过度自信：

| Route | 25 mm coverage | Full-route coverage |
|---|---:|---:|
| Zig-zag | 74.1% | 56.0% |
| Spiral | 75.8% | 54.8% |

因此目前不能把 posterior standard deviation 直接当作机器人安全置信度。
原因包括固定 kernel、binary probability target 的非高斯噪声、模拟器失配
未进入模型，以及单点分类器 uncertainty 没有传播进 GP。

## 结论

1. 这个脚本可以生成适合预训练和算法单元测试的 synthetic THz waveform。
2. 在当前物理模型内，多频率幅值和相位能很好地区分 dry `H0` 变化与真实
   air gap。
3. GP 没有使 air gap 在“尚未被路线看到”时更早出现；本实验中直接测量点
   的 positive stop 与 GP 相当或更早。
4. GP 的实际收益是用相同稀疏观测得到更平滑、RMSE 更低的二维场，并提供
   一个可进一步校准的 uncertainty 变量。
5. outer-in 路线更早发现 edge gap，但明显更晚发现 center gap。是否采用它
   取决于真实 actionable gap 的位置分布。
6. 当前结果不能接入机器人，尤其不能提前宣布 `good_contact`。

## 下一步

1. 实测 THz beam profile，替换 `FWHM proportional to 1/f` 假设。
2. 用 phantom 同时采集固定 thickness gap、dryness 和 curvature，校准
   synthetic-to-real 特征。
3. 在模拟器中加入 roughness、scar/lesion、曲率、reference drift 和 stage
   positioning error，进行 domain randomization。
4. 真实交替采集 `zigzag_12` 与 `spiral_outer_in`，并记录实际 stage 时间。
5. 在独立 real validation patients 上校准单点概率和 GP uncertainty；在此
   之前只允许 positive evidence 触发“继续检查/建议调整”，不能触发安全
   `good_contact`。

完整表格和图位于当前目录；数据生成结果位于
`hospital_airgap_gp/results/synthetic_thz/`。
