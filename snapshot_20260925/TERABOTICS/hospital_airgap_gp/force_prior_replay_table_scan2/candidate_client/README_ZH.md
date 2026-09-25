# 实机候选适配器

这里与当前 `air_gap_client.py` 完全分开。`force_prior_adapter.py` 接收接触
前后的一小段 `time_s` 和 `force_xyz`，通过 Fz 找接触瞬态，把 XY 力方向转换
到图像坐标，然后分别返回 amplitude GP 和 phase GP 的 mean function。

力的绝对大小**不会**映射成 air-gap severity，只用于相对信噪比质量门控。
如果 XY 跳变太弱或方向不稳定，适配器自动返回常数 mean，也就是退回
THz-only。

它目前还不是可以直接替换的实机 client。仍需确认：

- 实机最终使用 `/force_xyz/original` 还是 `/force_xyz/biased`；
- 除已观察到的 Y 轴翻转外，force frame 到图像/stage 的完整静态变换；
- 实时缓存至少保留接触前 0.25 s，以及 Fz 过冲后 0.35 s；
- 接入在线的 amplitude/phase 双 GP client。当前部署 client 仍是 severity GP，
  这次实验不应该直接覆盖它；
- 用一个没有参与 kernel 或 prior trust weight 调参的新采集批次验证。

