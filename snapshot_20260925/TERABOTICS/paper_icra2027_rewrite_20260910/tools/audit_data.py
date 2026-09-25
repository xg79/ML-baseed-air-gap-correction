"""Separate recorded bed and human outcomes for the narrative rewrite.

Read copied records only. Preserve every completed row in the established
validation summaries, including unsuccessful corrections and full-route scans.
"""
from pathlib import Path
import csv
import json
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent


def yes(value):
    return str(value).strip().lower() in {'true', '1', 'yes'}


def stats(values):
    values = [float(v) for v in values]
    return dict(n=len(values), median=float(np.median(values)) if values else None,
                values=values)


def audit(group):
    records = []
    base = WORKSPACE / 'xg2/xg' / group
    for path in sorted(base.rglob('validation_summary.csv')):
        plan_path = path.with_name('angle_plan.json')
        plan = json.loads(plan_path.read_text()) if plan_path.exists() else {}
        config = plan.get('validation_config', {})
        policy = config.get('publish_strategy', 'legacy_centroid_proportional')
        with path.open(newline='') as stream:
            for row in csv.DictReader(stream):
                if row.get('status') != 'completed':
                    continue
                if row.get('publish_apply_rotation', '').strip():
                    applied = yes(row['publish_apply_rotation'])
                elif row.get('correction_round_count', '').strip():
                    applied = float(row['correction_round_count']) > 0
                else:
                    applied = row.get('pre_direction') not in ('', 'good_contact')
                pre, post = [float(row[k]) for k in ('pre_gap_area_fraction', 'post_gap_area_fraction')]
                item = dict(summary=str(path.relative_to(WORKSPACE)),
                            trial=row.get('trial_index'), applied=applied,
                            pre=pre, post=post, improved=post < pre,
                            adequate=post < .05, raw=row, correction_policy=policy,
                            recorded_motion_limits={k:config[k] for k in
                                ['smart_publish','maximum_correction_rounds',
                                 'maximum_cumulative_correction_deg','retract_distance_m']
                                if k in config})
                remote = row.get('pre_airgap_npz', '')
                if remote:
                    trial = Path(remote).parent.parent.name
                    npz = path.parent / trial / 'pre_correction/airgap_detection.npz'
                    if npz.exists():
                        with np.load(npz, allow_pickle=False) as data:
                            elapsed = float(data['scan_completed_wall']) - float(data['scan_started_wall'])
                            item['pre_duration_s'] = elapsed
                            item['pre_npz'] = str(npz.relative_to(WORKSPACE))
                            model = json.loads(str(data['model_config'].item()))
                            item['gp_feature_models'] = {k:model[k] for k in
                                                        ['amplitude','phase'] if k in model}
                        result_file = npz.with_name('airgap_result.json')
                        result = json.loads(result_file.read_text())
                        c = [result.get('thz_x_mm'), result.get('thz_y_mm')]
                        sq_text = row.get('pre_legacy_square_centroid_mm', '')
                        square = json.loads(sq_text) if sq_text else None
                        if all(v is not None for v in c) and square is not None and row['pre_direction'] in {'left', 'right', 'top', 'bottom'}:
                            # The square runner explicitly saves [-stage_y,-stage_x],
                            # already matching the THz coordinates in airgap_result.
                            item['gp_centroid_thz_mm'] = c
                            item['square_centroid_thz_mm'] = square
                            item['centroid_offset_mm'] = float(np.linalg.norm(np.array(c)-square))
                    saved = float(row.get('pre_actual_saved_distance_mm') or 0)
                    item['physically_shortened'] = yes(row.get('pre_early_stop_executed')) and saved > 0
                    item['saved_mm'] = saved
                    item['scanned_mm'] = float(row.get('pre_scanned_distance_mm') or 80)
                sq = row.get('pre_legacy_square_air_detected', '')
                if sq:
                    item['square_agreement'] = yes(sq) == yes(row['pre_air_gap_detected'])
                records.append(item)
    applied = [r for r in records if r['applied']]
    bounded = [r for r in records if r['correction_policy'] == 'smart_bounded_v1']
    bounded_applied = [r for r in bounded if r['applied']]
    dense = []
    for path in sorted(base.rglob('full_z_scan.npz')):
        with np.load(path, allow_pickle=True) as data:
            if not bool(data.get('acquisition_complete', False)):
                continue
            if {'image_start', 'image_end'} <= set(data.files):
                duration = float(data['image_end']) - float(data['image_start'])
                if np.isfinite(duration) and duration > 0:
                    dense.append(dict(path=str(path.relative_to(WORKSPACE)), duration_s=duration))
    paired = [r for r in records if 'square_agreement' in r]
    return dict(n=len(records), corrections=len(applied),
                improved=sum(r['improved'] for r in applied),
                adequate=sum(r['adequate'] for r in applied),
                median_reduction=float(np.median([r['pre']-r['post'] for r in applied])),
                bounded_controller=dict(n=len(bounded), corrections=len(bounded_applied),
                    improved=sum(r['improved'] for r in bounded_applied),
                    adequate=sum(r['adequate'] for r in bounded_applied)),
                square_paired=len(paired), square_agreed=sum(r['square_agreement'] for r in paired),
                centroid_offsets=stats(r['centroid_offset_mm'] for r in records if 'centroid_offset_mm' in r),
                shortened=stats(r['pre_duration_s'] for r in records if r.get('physically_shortened')),
                full_sparse=stats(r['pre_duration_s'] for r in records if not r.get('physically_shortened')),
                dense=stats(r['duration_s'] for r in dense),
                records=records, dense_records=dense)


if __name__ == '__main__':
    results = {g: audit(g) for g in ['airgap_validation', 'human_airgap_validation']}
    (ROOT / 'audit').mkdir(exist_ok=True)
    (ROOT / 'audit/data_audit.json').write_text(json.dumps(results, indent=2) + '\n')
    for group, result in results.items():
        print(group)
        print(json.dumps({k: v for k, v in result.items() if k not in {'records', 'dense_records'}}, indent=2))
        for r in result['records']:
            print(Path(r['summary']).parent.name, r['trial'],
                  'rotate', r['applied'], 'a', round(r['pre'],3), round(r['post'],3),
                  'early', r.get('physically_shortened'), round(r['pre_duration_s'],1),
                  'distance', r['scanned_mm'])
