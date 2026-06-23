# 基于机器学习的渐进式 THz Air-Gap 方向修正

[English README](README.md)

这个项目研究的不是“完成整幅扫描以后再分类”，而是如何用**尽可能少的连续扫描线和时间**检测 THz 探头与皮肤之间的 air gap，并给出修正方向。

系统会在每完成一条 Z 字扫描线后重新预测。如果当前证据已经足够可靠，就提前停止扫描并执行方向修正；如果证据不足，就继续下一条线。它不要求显示概率必须达到 100%。

仓库目前包含：

- 原来的正方形边界扫描 LSTM 流程；
- 不启动机器人和 ROS 的重复采集客户端；
- 控制 Windows THz 设备和 M30XY stage 的 Flask server；
- 连续8线 Z 字扫描；
- Logistic、Extra Trees 和 CNN+LSTM 渐进式评估；
- 温度标定、Conformal prediction set 和独立安全门；
- 当前30次皮肤扫描的评估结果与图片。

原始皮肤 THz 数据没有上传到 GitHub。

## ML 在这里的作用

对于第 `k` 条线的预测，模型只使用已经完成的前 `k` 条线，不会读取还没有扫描的位置。

合理的在线流程应该是：

1. 至少完成少量连续扫描线。
2. 先判断是 `air gap` 还是 `good contact`。
3. 如果存在 gap，再判断 `left/right/top/bottom/global`。
4. 当方向稳定且经过标定的风险低于允许阈值时，立即停止并修正。
5. 如果证据不够，则继续扫描下一条线。
6. 不确定时输出 `uncertain`，而不是强行输出 `good contact`。

所以停止条件不是“置信度必须达到100%”，而是：

```text
错误修正风险 <= 系统允许的风险阈值
```

这里还必须区分两个概念：

- **准确率100%**：当前测试折中的样本是否全部分类正确。
- **置信度100%**：模型对某一个预测给出的概率是否为1。

当前8线 Logistic 在这30个样本上准确率是100%，但平均标定置信度只有89.1%。二者不是一回事。

实际控制还具有不对称风险：

- 如果模型较早确定 air gap 方向，可以提前修正。
- 输出 `good contact` 必须更保守，因为 false-safe 会让真实 air gap 得不到修正。

## 当前数据

目前共30次皮肤扫描，每类5次：

| 标签 | 数量 |
|---|---:|
| `left` | 5 |
| `right` | 5 |
| `top` | 5 |
| `bottom` | 5 |
| `good_contact` | 5 |
| `global` | 5 |

每次模型输入的数据尺寸为：

```text
8条扫描线 × 每条80个空间位置 × 每个波形1504个THz时间点
```

stage 沿每条水平线连续运动。实际每条线记录71至74个不等间隔波形，然后插值成固定80个空间位置。采集文件同时保存原始数据和插值后的等长数据。

整个session只采集一次空气reference，然后所有皮肤数据共用该reference。这符合快速重复采集的目标。

## 特征怎么提取

传统模型沿用了原来边界扫描工程的物理思路。每个THz波形提取9个特征：

1. stage 的 X 坐标；
2. stage 的 Y 坐标；
3. 第二个THz脉冲的峰峰值；
4. 最大绝对幅值；
5. 主峰时间位置；
6. 信号能量；
7. 相对于空气reference的对数幅值误差；
8. 相对于空气reference的对数相位误差；
9. 原有阈值得到的air-gap标志。

频域比较采用：

```text
样品第二脉冲 / 样品第一脉冲
--------------------------------
空气第二脉冲 / 空气第一脉冲
```

然后在 `0.1-1.0 THz` 范围内计算幅值和相位误差。

对于 Logistic 和 Extra Trees，每条已完成的扫描线被划分为10个空间段。每段计算特征平均值，最后再加入整个已扫描区域的平均值、标准差、10%分位数和90%分位数。

## 三种预测模型

### Logistic Regression

这是当前推荐的主模型。它参数较少并带有正则化，比较适合当前只有30个样本的情况。

它直接输出六类概率：

```text
left, right, top, bottom, good_contact, global
```

### Extra Trees

这是一个非线性传统模型，用作对照。它在8条线时也得到30/30，但在7条线时略低于Logistic。

### CNN+LSTM

LSTM仍然保留，结构是：

```text
一条扫描线
    ↓
1D CNN提取线内空间特征
    ↓
按顺序得到8个线特征
    ↓
LSTM处理扫描线之间的时序关系
    ↓
每完成一条线输出一次预测
```

CNN负责分析一条线内部的变化，LSTM负责分析从第1条线到第8条线的变化过程。

但30个样本对于神经网络太少。目前8线 CNN+LSTM 只预测正确24/30，因此它只能作为辅助模型，暂时不能单独控制stage修正。

### 独立安全门

另外训练了一个二分类 Logistic：

```text
air_gap vs good_contact
```

如果安全门认为存在gap，再由六分类模型输出修正方向。这样可以单独衡量最危险的 false-safe 错误。

## 在第几条线预测

评估分别使用：

- 只完成第1条线；
- 完成前2条线；
- 完成前3条线；
- 一直到完成全部8条线。

结果如下：

| 已完成扫描线 | Logistic | Extra Trees | CNN+LSTM | Gap AUC |
|---:|---:|---:|---:|---:|
| 1 | 76.7% | 86.7% | 66.7% | 0.824 |
| 2 | 80.0% | 86.7% | 70.0% | 0.880 |
| 3 | 83.3% | 83.3% | 70.0% | 0.952 |
| 4 | 80.0% | 80.0% | 73.3% | 0.960 |
| 5 | 86.7% | 80.0% | 76.7% | 0.984 |
| 6 | 90.0% | 90.0% | 76.7% | 0.976 |
| 7 | 96.7% | 93.3% | 80.0% | 0.992 |
| 8 | 100.0% | 100.0% | 80.0% | 1.000 |

第7条线的 Logistic 只有一个错误：

```text
left2 -> good_contact
```

这是一个危险的 false-safe 错误。

8线安全门也有一个阈值错误：

```text
right4 的 gap probability = 0.547
该测试折的安全阈值 = 0.559
```

因此当前结果不是说“必须永远扫描8条线”，而是说：仅凭这一个session还不能证明某个提前停止阈值足够安全。

以后有了随机顺序、多session数据后，就可以利用同一套评估方法选择：

```text
满足最大允许 false-safe rate 的最少扫描线数量
```

这才是ML节省扫描时间的实际意义。

![模型对比](analysis/zigzag_airgap/model_comparison.png)

![安全门](analysis/zigzag_airgap/safety_gate_metrics.png)

![8线混淆矩阵](analysis/zigzag_airgap/classical_confusion_matrix.png)

## 置信度怎么计算

原始softmax不能直接当作真实置信度。小数据神经网络即使预测错误，也可能输出接近1的概率。

### 温度标定

使用下面的转换：

```text
标定概率 = softmax(model_score / T)
```

温度 `T` 只通过外层训练数据内部的校准折确定，测试样本不会用于调节温度。

代码限制 `T >= 1`：

- `T = 1`：概率不变；
- `T > 1`：概率变得更保守；
- 不允许 `T < 1`：避免小数据把概率错误地放大到接近100%。

温度标定只改变概率，不改变预测类别。

### Conformal prediction set

模型除了输出一个概率，还会输出80%或90%的候选标签集合。

证据充分时可能得到：

```text
{left}
```

证据不足时可能得到：

```text
{left, global}
```

如果集合中有多个方向，系统应该继续扫描，而不是立即执行修正。

### 建议的在线输出

最终在线程序应该返回：

```text
gap_probability
direction_probability
prediction_set
completed_lines
decision = correct | continue | uncertain
```

提前停止阈值必须根据独立session上的 false-safe 成本和方向错误成本确定，不能直接在当前30个样本上选择。

## 图是怎么画的

`scripts/summarize_zigzag_evaluation.py` 读取保存的JSON和out-of-fold NPZ预测结果，使用Matplotlib绘制三种模型随扫描线数量变化的准确率。

`scripts/evaluate_zigzag_safety_gate.py` 绘制：

- Gap ROC AUC随扫描线数量变化；
- air-gap recall随扫描线数量变化；
- good-contact specificity随扫描线数量变化。

`scripts/evaluate_zigzag_classical.py` 绘制传统模型曲线和8线混淆矩阵。

图中的点都是测试折预测，不是训练准确率。

## 当前结果的主要限制

这30个样本按照下面的顺序连续采集：

```text
left -> right -> top -> bottom -> good_contact -> global
```

只使用“这是第几次采集”一个数字，就能得到83.3%的leave-repetition-out准确率。这说明数据存在明显的时间和采集顺序偏差。

所以目前8线100%的结果只能视为同一个session内部的pilot结果，不能代表跨日期、跨手臂位置或跨人的泛化能力。

下一批数据应该：

- 随机打乱不同标签的采集顺序；
- 采集多个独立session；
- 每个session重新采集空气reference；
- 改变手臂和手掌位置；
- 包含不同日期，最好包含不同受试者；
- 按完整session或受试者划分训练集和测试集。

## 安装

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Windows硬件server还需要：

- Thorlabs Kinesis；
- `pythonnet`；
- Flask；
- TeraSmart ScanControl。

## 不启动机器人的重复采集

在连接THz和stage的Windows电脑运行：

```powershell
python windows_zigzag_flask_server.py
```

在Linux采集电脑运行：

```bash
PYTHON=python3 ./run_multi_capture.sh \
  --server-url http://192.170.10.10:5000 \
  --stage-serial 101536604 \
  --num-lines 8 \
  --samples-per-line 80 \
  --radius 7
```

程序会先采集一次空气reference，然后等待用户移动皮肤/物体并确认下一次扫描。它不会启动ROS、机器人或本地Flask server。

## 执行评估

需要明确传入原始session目录：

```bash
PYTHON=python3 ./run_zigzag_evaluation.sh \
  /path/to/session_YYYYMMDD_HHMMSS \
  analysis/zigzag_airgap
```

仓库中的 `analysis/zigzag_airgap/` 已经包含当前pilot的指标、预测结果、报告和图片。

详细自动生成报告位于：

[`analysis/zigzag_airgap/REPORT.md`](analysis/zigzag_airgap/REPORT.md)
