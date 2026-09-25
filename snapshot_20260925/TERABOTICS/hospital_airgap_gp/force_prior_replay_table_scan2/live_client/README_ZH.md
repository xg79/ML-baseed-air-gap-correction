# Force-prior 实机客户端（监督测试版）

## 一眼看结论

- 这是一个独立的新客户端；根目录原来的 `air_gap_client.py` 和
  `air_gap_client_original.py` 均未覆盖。
- 每次 `/main1` 都会主动尝试使用 force prior。默认输入为
  `/cartesian_wrench_tool_biased/wrench/force`。
- 第一次机器人实测后采用更保守的 force 设置：
  `AIRGAP_FORCE_PRIOR_STRENGTH=0.05`、XY SNR `>=2.5`、方向集中度 `>=0.92`。
  门控失败时自动回退 THz-only，正常扫描仍继续，不会阻止或缩短路线。
- 采集顺序固定为 **空中 reference -> reference 后的新接触 -> stage 扫描**；
  未检测到新的 Fz 接触时不会启动路线。
- THz 使用 amplitude 和 phase 两个独立的固定 kernel GP，不使用 severity。
- GP 仍预测完整 `[-11,11] mm` 平面，但实机 `4 mm` pitch 的 outer-in 回字形
  跳过最外侧 `4 mm`，从 `[-7,7] mm` 开始，实际测量路线为 `80 mm`。
  中心到起点还有 `9.90 mm` 不采样移动，因此 reference 后总指令路程为 `89.90 mm`。
- 到达路线起点后以及每个真正改变方向的转角后，stage 等待 `0.25 s`；直线上的
  连续采样点之间不等待。
- 实时图运行在独立 spawn 的 Matplotlib 进程中，显示 force prior 状态、推断 gap
  方向、决策不确定性以及 amplitude/phase 的连续 `beta * latent_std` map；图窗事件
  循环不会再阻塞 stage polling 或 `/main1` HTTP 请求。
- 扫描结束后最终结果会继续显示并保持响应；用户关闭窗口、下一次扫描开始或 client
  退出时才会关闭。
- 停止条件只做监控和保存。**本版本没有任何代码路径会提前停止 stage**，
  每次都会完成全部 `80 mm`。
- 这是 supervised hardware test 版本。现在按部署要求把 v3 predictive-loss kernel
  设为默认。在相同 32 组已见数据上，v3 相对 v2 将路线外 amplitude/phase RMSE
  分别降低 `20.5%/23.7%`，但 original-client 最终 mask F1 从 `0.804` 降至
  `0.702`，并会漏掉约 3-5% 面积的小 gap。它尚未独立验证，不能据此启用自主修正
  或提前停止。

## 文件

- `air_gap_client_force_prior.py`：HTTP 服务、stage/THz 接口、连续回字形路线及绘图。
- `amplitude_phase_model.py`：force 接触提取、directional prior、双 GP 与置信区间。
- `amplitude_phase_force_prior_v1.json`：固定 kernel、训练 scale、beta 和监控阈值。
- `amplitude_phase_force_prior_v2.json`：使用全部 32 组四方向数据的候选模型，
  保留用于回滚和有人监督的 A/B 测试。
- `amplitude_phase_predictive_loss_v3.json`：当前部署的 predictive-loss kernel；已知
  风险是可能把接近 threshold 的小 gap 平滑成 good-contact 输出。
- `air_gap_client_force_prior.env.example`：实机配置模板。
- `requirements_live_client.txt`：非 ROS Python 依赖。

## 启动

ROS1 的 `rospy` 和 `rostopic` 应由机器人的 ROS 安装提供，不要用 pip 安装。

```bash
cd /path/to/live_client
python3 -m pip install -r requirements_live_client.txt
source /opt/ros/noetic/setup.bash
set -a
source ./air_gap_client_force_prior.env.example
set +a
python3 air_gap_client_force_prior.py --enable-stage
```

代码和 GUI 现在默认使用 v3。从其他目录启动时，可用下面的设置明确指定模型：

```bash
export AIRGAP_MODEL_ARTIFACT="$PWD/amplitude_phase_predictive_loss_v3.json"
export AIRGAP_ENABLE_FORCE_PRIOR=1
export AIRGAP_FORCE_PRIOR_STRENGTH=0.05
export AIRGAP_FORCE_MIN_XY_SNR=2.5
export AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION=0.92
```

保持自动停止关闭，先做有人监督、低动作幅度测试。尤其测试小 visible gap 时，应保留
v2 作为随时可恢复的 rollback 模型。

不要为了让 force 更容易激活而降低默认 `XY SNR=2.5` 或方向集中度 `0.92`。
strength 决定一个合格方向对 GP mean 的影响大小，质量门控决定这个方向是否可信；
方向被拒绝时仍会正常完成全部 THz 路线。

如果已有 venv 报错 `ModuleNotFoundError: No module named 'yaml'`，包名不是
`yaml`，而是 `PyYAML`：

```bash
python3 -m pip install PyYAML rospkg catkin_pkg
```

这些是 ROS1 Python 工具链依赖，不是 GP 模型文件。如果随后出现
`No module named 'rospkg'`，说明 venv 能看到 Noetic 的 `rospy/rostopic`，但看不到
ROS 安装在系统 Python 中的依赖；上面的命令会一次补齐当前客户端需要的三项。

`--enable-stage` 是显式安全开关。没有它时，服务可以启动和检查 force topic，
但 `/main1` 不会移动 stage。若 Flask 环境有冲突，可以额外加 `--builtin-http`。

在接触前先检查：

```bash
curl http://127.0.0.1:5000/health
curl http://127.0.0.1:5000/force_status
```

`force_status` 中应满足：

- `ros_subscriber_started: true`；
- `sample_count` 持续增加；
- `latest_sample_age_s` 接近 0；
- `resolved_topic` 和 `message_type` 与实机 publisher 对应。

配置字符串既可以是真实 ROS topic，也可以是 `rostopic` 的消息字段路径。
例如，当实际 topic 是 `WrenchStamped /cartesian_wrench_tool_biased` 时，配置的
`/cartesian_wrench_tool_biased/wrench/force` 会自动解析到真实 topic 并提取
`wrench.force.{x,y,z}`。代码也兼容直接发布的 `Vector3` 或 `Vector3Stamped`。

## 推荐操作顺序

1. Probe 保持在空中，启动 ROS master、force publisher 和本客户端，并确认
   `/force_status` 正在收到新数据。
2. Probe 仍然保持在空中时，调用 `GET`/`POST /main1`，也就是 GUI 的 Fetch。
3. 客户端初始化硬件，将 stage 保持在 `(0,0)` 并采集 `ref_start`；终端会显示
   `[REFERENCE] Air reference captured`。
4. 看到该消息后再让 probe 接触表面并维持 PID 接触力。默认最多等待 60 s。
5. 接触检测只接受 reference 完成之后的首次触碰；XY 方向取首次触碰后
   `0.02-0.15 s`，并减去触碰前局部基线，从而避开慢漂移和后续 PID 过冲。
6. 相对 Fz 连续 `0.1 s` 超过 `1 N` 后才移动到路线起点。XY 质量通过时显示
   `FORCE PRIOR ACTIVE`；若已经
   确认接触但方向质量不足，则显示 `THZ-ONLY FALLBACK`，仍完成整条 THz 路线。

如果在 `AIRGAP_CONTACT_WAIT_TIMEOUT_S` 内没有检测到可信的新 Fz 接触，
`/main1` 会返回错误，**stage 不会移动到扫描起点**。Fetch 之前的旧接触不能通过
这个门控。它与“已经接触但 XY 方向质量不足”不同：后者仅禁用 prior，仍会扫描。

## 三套坐标怎么对应

Original client 并不是直接在 stage API 返回坐标上分类和画图。对于 stage 点
`s=(x_stage,y_stage)`，它先保存：

```text
x_thz = -y_stage
y_thz = -x_stage
```

训练两个 GP 的 table_scan/table_scan2 surface 已经使用这套 THz 正视图坐标，定义为
右侧 `+X`、上方 `+Y`。现在 live client 会在 GP、centroid、方向标签和绘图之前执行
同样的转换；stage 指令和路线安全检查仍使用 raw stage frame。

为了兼容原机器人接口，`/main1` 最终输出公式没有变化：

```text
x_output = -y_thz =  x_stage
y_output =  x_thz = -y_stage
```

响应会同时给出 `thz_x_mm/thz_y_mm`、`stage_x_mm/stage_y_mm` 和最终
`x_mm/y_mm`。对 legacy client 输出执行 Swap X/Y 后，可得到机器人平面中的真实
gap 位置：

```text
x_robot =  x_thz   （右边为 +X）
y_robot = -y_thz   （下边为 +Y）
```

2026-08-06 的实机测试表明，下游姿态控制器会朝输入向量的反方向动作。因此 bridge
保留 Swap X/Y，但会把送给控制器的 X、Y 命令同时反号。这是根据实机得到的 actuator
sign 修正，不会改变图中 gap 位置。GUI 固定使用这些设置，每次只发布一次。

## Force prior 做了什么

接触检测先寻找相对 reference 后基线的小幅 Fz 偏离，并要求持续 `0.05 s`。
用于方向判断的横向力变化为：

```text
Delta F = median(F_first-touch+0.02:0.15s)
          - median(F_first-touch-0.25:-0.05s)
```

默认从 force sensor 到 THz 正视图平面的变换为：

```text
[Delta Fx_thz]   [ 1  0] [Delta Fx_sensor]
[Delta Fy_thz] = [ 0 -1] [Delta Fy_sensor]
```

Force sensor 测量的是表面对 probe 的反作用力，因此归一化后的
`Delta F_thz_xy` 已经指向推断的 gap 侧，校准后的 direction sign 为 `+1`。
绝对力大小不映射为 severity；它只用于接触前噪声归一化后的 XY SNR 质量门控。

每个 feature 的 GP mean 为：

```text
m_f(q) = mu_f + alpha * s_f * (r_force(q) - 0.5)
```

其中 `r_force` 从接触侧的 0 线性增加到推断 gap 侧的 1，`alpha=1`，
`s_A=-0.171636`，`s_P=-0.772117`。GP 再用当前扫描的 THz 观测学习相对该 mean
的 residual。Force prior 改变 posterior mean，但在相同坐标和 kernel 下不会直接
减小 GP latent standard deviation。

接触门控还要求相对 Fz 连续 `0.1 s` 超过 `1 N`、Fz derivative robust score
`>=6.0`、force 消息保持新鲜，并且 onset 发生在空中 reference 之后。8 个 scan3
bag 中，1 N 规则与记录的控制器接触状态误差均不超过 `22.1 ms`。Derivative score
只用于排除噪声，不是 air-gap severity 阈值；接触门控失败时不启动扫描。

对于 scan3 中物理上朝 `-Y` 的倾斜，8 组 force prior 的 THz-Y 分量全部为正。
14°/18° 与预期 `+Y` 的平均余弦一致度在保留 Y 翻转时为 `+0.813`，取消翻转则为
`-0.813`。因此下一轮监督测试应保留 `diag(1,-1)`，但最终仍需真实
`+X/-X/+Y/-Y` 四方向数据完成标定。

确认接触后，directional prior 的默认启用条件为：

- XY SNR `>= 2.0`；
- 首次触碰响应窗口方向集中度 `>= 0.90`；
- 最新 force 消息的 wall-clock age `<= 0.5 s`；
- 检测到的接触相对最新 force sample 不超过 `5 s`。

XY 方向门控失败会自动使用固定训练 mean 的 THz-only GP，扫描不会失败。需要注意，
SNR 只能判断力方向是否稳定，不能证明这个方向一定对应真实、可调整的 air gap；因此图
和输出会明确记录 prior 是否启用。

## 双 GP 和实时不确定性

模型使用两个 isotropic Matérn-5/2 kernel：

| Feature | length scale | signal std | noise std | target mean/std | beta |
|---|---:|---:|---:|---:|---:|
| amplitude log error | 5.809 mm | 1.659 | 0.277 | -1.639 / 1.011 | 1.824 |
| phase log error | 5.927 mm | 1.121 | 0.340 | -1.502 / 1.216 | 2.099 |

Original-client 规则保持为：

```text
air = amplitude <= -1.5 OR phase <= -1.5
L_f = mean_f - beta_f * latent_std_f
U_f = mean_f + beta_f * latent_std_f
```

- definite air：`U_A <= -1.5 OR U_P <= -1.5`；
- definite good：`L_A > -1.5 AND L_P > -1.5`；
- 其他网格点：uncertain。

只有距离当前已采集路径不超过 `1.5 mm` spot 半径的 query cell 才进入判定。
未覆盖区域仍显示为 uncertain，但不再参与 air area、centroid 和停止条件。
机器人要输出 centroid，还必须同时满足：至少 5 个实测点通过绝对 air 阈值，且
已覆盖区域内的绝对 air 面积至少为 `5%`。否则明确返回 `good_contact`，所有
centroid 坐标均为 `null`，不会强行选择一个相对最差点。

绘图含四个面板：

1. 路线、已测轨迹、当前位置、prior 状态和 force gap 方向箭头；
2. 蓝色 definite good、黑色 uncertain、橙色 definite air，以及当前 centroid；
3. amplitude 的连续 `beta_A * latent_std_A`；
4. phase 的连续 `beta_P * latent_std_P`。

GP 更新目标间隔是 `0.5 mm`。计算在线程中进行，不阻塞 stage polling；若硬件电脑
算得比 stage 移动慢，会丢弃过时的中间帧并显示最新可完成结果，而不是暂停路线。
独立 Qt 绘图进程不再调用会重复抢焦点的 `plt.pause()`。bridge 报告 `data ready`
后，控制 GUI 会回到前台并聚焦 Publish，也可以按 `Ctrl+P` 发布。

## 停止监控（不会执行）

扫描至少达到 `40 mm` 后，如果连续两次更新的**已覆盖 footprint uncertainty**
不高于 `0.5`，监控会显示 `WOULD STOP`。这里的数值是已覆盖区域中，amplitude/
phase 置信区间仍不能明确证明 good 或 air 的 cell 比例，不是“整个平面还有多少
没有扫描”。代码仍固定返回 `early_stopped=false`，不会真的中断 stage。

`0.5` 是放宽后的 provisional 阈值，还没有独立验证。后续必须用 time/distance、
centroid offset、漏检率、good-contact 错误动作率和机器人修正成功率的 trade-off
来冻结最终 threshold。监督测试时可以直接设置
`AIRGAP_COVERED_UNCERTAINTY_THRESHOLD`，不需要改代码。

## 输出兼容与保存

`/main1` 继续返回旧接口的 `x`、`y`，单位为米。Original client 在处理前先把
stage 坐标存成 `(-y_stage,-x_stage)`，再返回 `(-centroid_y,centroid_x)`；因此其
HTTP 输出，也是本客户端的默认值，为：

```text
x_client =  x_stage = -y_thz
y_client = -y_stage =  x_thz
```

Swap X/Y 首先恢复机器人平面中的真实 gap 位置：

```text
x_robot = y_client =  x_thz
y_robot = x_client = -y_thz
```

由于实测下游控制器会朝该向量的反方向动作，`/thz_gap_point` 现在发布经过符号补偿的
控制命令：

```text
x_command = -x_robot = -x_thz
y_command = -y_robot =  y_thz
publish_repeats = 1
```

响应还包含 THz、stage 和输出坐标、force prior 状态、SNR、uncertainty fraction、
接触等待时间、采集顺序、完整路线距离和结果文件路径。每次扫描保存一个 NPZ 和最终
PNG；NPZ 中 `coords` 是 THz frame，`stage_coords` 是 raw stage frame，并同时保存
两套路线、原始 waveform、两个 feature、两个 GP、force 诊断和所有监控点。

## 当前训练状态

改变路线不会自动重训模型文件；当前 artifact 仍是之前的 amplitude/phase 参数。
`scan3_x` 已完成插值，并导出了 `[-7,7] mm` 路线上的 amplitude/phase-only
观测，但本轮没有拟合新 kernel。等其余真实倾斜方向齐全后，再只用 route samples
分别调两套 kernel；severity 不作为训练输入。被跳过的外侧区域仍属于 GP 查询平面，
由于没有直接观测，理论上应显示更高 uncertainty。按约 `3 mm` spot 估算，中心位于
`+/-7 mm` 的路线直接覆盖大约只到 `+/-8.5 mm`，每侧仍约有 `2.5 mm` 边缘没有
直接覆盖；这是待验证的实验条件，不能先当成已经可以替代 perimeter 测量。

## 实机前仍需确认

1. 在目标机器运行 `rostopic type /cartesian_wrench_tool_biased/wrench/force`
   和 `rostopic echo -n 1 ...`，确认解析出的消息确实是 XYZ force。
2. 用一次已知 `+X` 和一次已知 `+Y` 倾斜确认 force-to-THz 变换和校准后的 `+1` 符号。
3. 在空中调用 `/main1`，确认终端显示 reference 完成，再验证接触时 Fz 的主要瞬态
   仍为负斜率。
4. 确认下游机器人能处理 good-contact 时可能出现的 `x=null, y=null`。
5. 首轮必须人工监督，并同时观察 probe、stage、图中 force 箭头和最终 centroid。
6. 在一个已知方向放置可见目标，同时验证两层含义：THz 右侧的物理位置是机器人平面
   `+X`，补偿后的控制命令是 `-X`，而机器人最终动作必须朝右侧 gap 移动。
