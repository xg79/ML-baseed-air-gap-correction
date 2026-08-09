# 六轴力传感器到 GP Spatial Prior

## 当前状态

在线 client 已具备可选的非零 GP mean 接口，但默认部署仍使用原来的
THz-only empirical constant mean，不会自动启用力 prior。ROS bag 适配要等实际
文件到达后，根据 topic、message type、`frame_id` 和时间戳完成。

## 信号分工

- `Fz`：定位 probe 刚接触表面的时刻 `tc`。
- `Fx/Fy`：计算接触瞬间相对于接触前 baseline 的二维变化。
- 力的 XY 跳变只提供方向和相对大小，不直接等于 THz severity。
- 不计算标量 `dy/dx`；保留二维向量，避免 `dx` 接近 0 时斜率发散。

接触变化定义为：

```text
delta_f_xy = f_xy(contact response) - median(f_xy(pre-contact baseline))
```

先用二维标定矩阵把 sensor frame 转到 stage frame：

```text
v_contact = R_sensor_to_stage * delta_f_xy
u_gap = sign * v_contact / ||v_contact||
```

当前默认 `sign=-1`，对应“首先接触的一侧与 air gap 方向相反”。这个符号和
`R_sensor_to_stage` 必须用已知 `+X/-X/+Y/-Y` 倾斜实验确认。

## Relative Possibility Field

在 stage 扫描平面的任意点 `q=(x,y)` 上，沿 `u_gap` 做投影。扫描边界四个角的
最小/最大投影分别记为 `pmin/pmax`：

```text
r(q) = clip((dot(q, u_gap) - pmin) / (pmax - pmin), 0, 1) ** gamma
```

- 接触侧边界：`r=0`
- 估计的 air-gap 侧边界：`r=1`
- `gamma=1`：线性变化；后续可根据实验调整衰减形状

`r` 只是相对 possibility。映射到 GP severity mean 时使用：

```text
m_force(q) = b + a * r(q)
```

其中 baseline `b`、绝对强度 `a` 目前没有确定，必须由后续数据标定。

## GP 接入公式

启用 prior 后，GP 拟合的是 THz observation 相对力 mean 的 residual：

```text
residual = y_thz(X) - m_force(X)
posterior_mean(X*) = m_force(X*) + K(X*,X) @
                     inv(K(X,X) + noise) @ residual
```

因此 THz 数据会修正力传感器给出的初始方向，而不是简单把 force map 叠加在 GP
结果上。现有 early-stop 仍要求路径上出现直接测得的 THz air-like severity，单独的
force prior 不会触发停止。

## 已实现接口

核心实现位于 `../../air_gap_client.py`：

```python
estimate = estimate_force_contact(
    time_s,
    force_xyz,
    contact_index=contact_index,       # 可省略，实际 bag 上需验证自动检测
    sensor_to_stage_xy=rotation_2x2,
    gap_direction_sign=-1.0,
)

prior = DirectionalForcePrior.from_contact_estimate(
    estimate,
    bounds=config.bounds,
    profile_power=1.0,
    severity_baseline=b,
    severity_scale=a,
)

scanner = AirGapScanner(
    model,
    config,
    gp_mean_function=prior.severity_mean,
)
```

HTTP/Flask 集成可把每次接触对应的 provider 传给
`AirGapHTTPService(..., gp_mean_function_factory=provider)`。每次 `/main1` 开始前
provider 都会重新生成该次接触的 mean function。

每次扫描的 NPZ 新增：

- `predicted_prior_mean`：查询平面上的 mean map
- `gp_prior_kind`：`empirical_constant` 或实际注入函数名

## 收到 ROS Bag 后需要确认

1. ROS1 还是 ROS2，以及 bag 文件格式。
2. Wrench topic 名、message type、采样频率、`frame_id`。
3. `Fx/Fy/Fz` 的单位、符号和 sensor 到 stage/robot 的静态变换。
4. probe approach/PID 状态 topic，用来限制 Fz contact 搜索区间。
5. 力与 stage、THz 数据使用的时钟和同步误差。
6. 已知方向实验，用于验证 `R_sensor_to_stage` 和 gap sign。
7. 已知 air-gap 尺寸或 original-client map，用于标定 `b`、`a` 和 `gamma`。

当前自动 contact detector 选择搜索区间内最大的稳健 `dFz/dt` 瞬变。它只是可运行
的初始方法；在实际 bag 上必须与 PID overshoot、approach 起始瞬变进行对照，必要时
改用明确的 contact index 或机器人状态 gating。
