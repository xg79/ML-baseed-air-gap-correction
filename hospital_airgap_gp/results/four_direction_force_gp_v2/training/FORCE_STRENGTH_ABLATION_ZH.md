# Force Prior 强度消融

## 结论

client 应继续完成每次正常 THz 扫描，force 只作为较弱的 mean prior。有人监督的
实机测试建议使用 `AIRGAP_FORCE_PRIOR_STRENGTH=0.1`。

| strength | 80 mm 平均 mask F1 | centroid 中位 offset | 不确定区域 |
|---:|---:|---:|---:|
| 0.00 | 0.810 | 1.069 mm | 74.9% |
| 0.10 | 0.797 | 1.013 mm | 74.9% |
| 0.25 | 0.781 | 1.086 mm | 74.9% |
| 0.50 | 0.764 | 1.270 mm | 74.9% |
| 0.75 | 0.755 | 1.426 mm | 74.9% |
| 1.00 | 0.748 | 1.525 mm | 74.9% |

`0.1` 保留了非零 force 贡献，并在测试值中得到最好的 centroid 中位 offset，
但 mask F1 仍未超过关闭 force。因此 SNR/集中度不通过时应自动回退 THz-only，
同时完整路线继续扫描。这些仍是训练集内回放，不是独立泛化结果。

详细数据位于 `tables/force_strength_ablation_details.csv` 和
`tables/force_strength_ablation_summary.csv`。
