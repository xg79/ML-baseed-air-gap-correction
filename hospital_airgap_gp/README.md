# THz Air-Gap Spatial GP and Continuous-Route Study

[English](README_EN.md) | [中文](README_ZH.md) |
[Standalone GP setup](README_GP_SETUP_EN.md)

## Result At A Glance

- Hospital replay: 127 control/ROI scans from 64 patients, `excised=0`.
- A direct hospital baseline now derives direction from traversed severity
  samples only; it does not create a 2D map.
- At 200 mm, spiral GP has `88.2%` balanced operational accuracy and improves
  over direct spiral by `5.9` points (paired 95% CI `0.5-11.7`).
- GP is route-specific, not universally better. Complete direct zig-zag reaches
  `92.3%`, compared with `88.2%` for complete zig-zag GP.
- Strict spiral GP selects `10.7 mm` earlier than strict direct on the same
  route (paired 95% CI `4.9-16.3 mm`), without a demonstrated accuracy change.
- The perimeter-first hybrid is continuous and achieves nominal full 3 mm spot
  coverage in `258.0 mm`, but it is not on the retrospective checkpoint Pareto
  frontier.
- Local severity correlation supports GP within several millimetres; it is
  nearly absent at `7-10 mm`.

The earlier synthetic result remains important: direct and GP stop at almost
the same distance, while GP uncertainty is under-calibrated. Neither the
hospital pseudo-reference nor the simulator result is robot-control ground
truth.

Recommended interpretation:

```text
primary physical comparison: zig-zag vs matched-overlap spiral
practical candidate: outer perimeter followed by zig-zag interior
required endpoint: measured improvement after robot action
```

Latest outputs:

- [Route trade-off (English)](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS.md)
- [路线结果（中文）](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS_ZH.md)
- [Next-week data plan](NEXT_WEEK_DATA_COLLECTION_PLAN.md)
- [下周数据采集计划](NEXT_WEEK_DATA_COLLECTION_PLAN_ZH.md)
- [Collection templates](data_collection_templates/README.md)

The detailed bilingual reports also cover sparse hospital GP, synthetic THz
physics, uncertainty limits, and reproduction commands.
