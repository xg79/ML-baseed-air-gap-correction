"""Read-only recheck of every saved bed session and paired detector output.

No synthetic values or outcome-based selection. No-gap cases have no
centroid error: absence of a centroid is not zero positional error.
"""
from pathlib import Path
import csv
import json
import numpy as np

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent
BASE = WORK / 'xg2/xg/airgap_validation'

def yes(value):
    return str(value).lower() in {'true', '1', 'yes'}

def centroid_from_points(coordinates, mask):
    points=coordinates[np.asarray(mask,dtype=bool)]
    if not len(points):
        return None
    diffs=np.linalg.norm(np.diff(coordinates,axis=0),axis=1)
    nonzero=diffs[diffs>1e-6]
    spacing=float(np.median(nonzero)) if len(nonzero) else 1.0
    # With min_samples=2, DBSCAN clusters are radius-connected components
    # containing at least two points. Match its input-order tie breaking.
    adjacency=np.linalg.norm(points[:,None,:]-points[None,:,:],axis=2)<=max(3*spacing,1e-6)
    unseen=set(np.flatnonzero(adjacency.sum(axis=1)>=2).tolist())
    components=[]
    while unseen:
        seed=min(unseen); unseen.remove(seed)
        indices=[seed]; stack=[seed]
        while stack:
            current=stack.pop()
            neighbours=sorted(unseen.intersection(np.flatnonzero(adjacency[current]).tolist()))
            unseen.difference_update(neighbours)
            indices.extend(neighbours); stack.extend(neighbours)
        components.append(sorted(indices))
    cluster=points if not components else points[max(components,key=len)]
    return cluster.mean(axis=0)

sessions, contacts, pairs = [], [], []
for plan_path in sorted(BASE.glob('*/angle_plan.json')):
    folder = plan_path.parent
    config = json.loads(plan_path.read_text()).get('validation_config', {})
    policy = config.get('publish_strategy', 'legacy_centroid_proportional')
    summary = folder / 'validation_summary.csv'
    entries = list(csv.DictReader(summary.open())) if summary.exists() else []
    complete = [row for row in entries if row.get('status') == 'completed']
    sessions.append(dict(session=folder.name, policy=policy,
                         summary_present=summary.exists(), completed=len(complete),
                         run_square=config.get('run_legacy_square_scan', False)))
    for row in complete:
        trial_name = Path(row['pre_airgap_npz']).parent.parent.name
        trial = folder / trial_name
        applied = (yes(row['publish_apply_rotation']) if row.get('publish_apply_rotation')
                   else float(row['correction_round_count']) > 0 if row.get('correction_round_count')
                   else row.get('pre_direction') not in {'', 'good_contact'})
        corrections = sorted(trial.glob('correction*/correction.json'))
        pre, post = [float(row[k]) for k in ('pre_gap_area_fraction', 'post_gap_area_fraction')]
        contacts.append(dict(session=folder.name, trial=trial_name, trial_index=int(row['trial_index']),
                             policy=policy, applied=applied, correction_files=len(corrections),
                             pre=pre, post=post, improved=post<pre, adequate=post<.05))
        for square_path in sorted(trial.glob('*/legacy_square_scan_summary.json')):
            gp_path = square_path.with_name('airgap_result.json')
            if not gp_path.exists():
                continue
            gp, square = [json.loads(p.read_text()) for p in (gp_path, square_path)]
            gp_c = [gp.get('thz_x_mm'), gp.get('thz_y_mm')]
            sq_c = square.get('legacy_air_gap_centroid_mm')
            gp_gap, sq_gap = bool(gp['air_gap_detected']), bool(square['legacy_air_gap_detected'])
            valid = gp_gap and sq_gap and None not in gp_c and sq_c is not None
            with np.load(gp_path.with_name('airgap_detection.npz'),allow_pickle=False) as a:
                covered=a['predicted_covered_mask'].astype(bool)
                mask=a['predicted_mean_air_mask'].astype(bool)
                assert np.isclose(mask[covered].mean(),gp['gap_area_fraction'])
                if gp_gap:
                    assert np.allclose(centroid_from_points(a['query_coords'],mask),gp_c)
            with np.load(square_path.with_name('legacy_square_scan.npz'),allow_pickle=False) as a:
                assert bool(a['acquisition_complete'])
                # Independently re-extract the two THz features from raw waveforms.
                w=a['wfs']; ref=a['ref_start']; half=w.shape[1]//2
                freq=np.fft.rfftfreq(half,a['time'][1]-a['time'][0])
                band=(freq>.1)&(freq<1)
                with np.errstate(divide='ignore',invalid='ignore'):
                    response=(np.fft.rfft(w[:,half:],axis=1)/np.fft.rfft(w[:,:half],axis=1)) / (np.fft.rfft(ref[half:])/np.fft.rfft(ref[:half]))
                    values=response[:,band]
                    amp=np.log(np.sqrt(np.mean((np.abs(values)-1)**2,axis=1)))
                    phase=np.log(np.sqrt(np.mean(np.angle(values)**2,axis=1)))
                raw_air=(amp<=-1.5)|(phase<=-1.5)
                assert np.array_equal(raw_air,a['legacy_confidence_array']=='r')
                if sq_gap:
                    assert np.allclose(centroid_from_points(a['coords'],raw_air),sq_c)
            item = dict(session=folder.name, trial=trial_name, trial_index=int(row['trial_index']),
                        phase=square_path.parent.name, policy=policy,
                        gp_gap=gp_gap, square_gap=sq_gap, agree=gp_gap==sq_gap,
                        gp_fraction=gp.get('gap_area_fraction'),
                        square_sample_fraction=square.get('legacy_air_fraction'),
                        gp_direction=gp.get('direction'),
                        gp_centroid=gp_c if valid else None,
                        square_centroid=sq_c if valid else None,
                        centroid_distance_mm=float(np.linalg.norm(np.array(gp_c)-sq_c)) if valid else None,
                        raw_array_verification=True,
                        gp_path=str(gp_path.relative_to(WORK)),
                        square_path=str(square_path.relative_to(WORK)))
            pairs.append(item)

selected = [c for c in contacts if c['policy']=='smart_bounded_v1']
rotated = [c for c in selected if c['applied']]
initial = [p for p in pairs if p['phase']=='pre_correction']
post = [p for p in pairs if p['phase']!='pre_correction']
summary = dict(selected_sessions=sorted({c['session'] for c in selected}),
               contacts=len(selected), rotated_contacts=len(rotated),
               recorded_rotation_rounds=sum(c['correction_files'] for c in rotated),
               improved_contacts=sum(c['improved'] for c in rotated),
               adequate_contacts=sum(c['adequate'] for c in rotated),
               initial_pairs=len(initial), initial_agreed=sum(p['agree'] for p in initial),
               initial_centroid_pairs=sum(p['centroid_distance_mm'] is not None for p in initial),
               repeated_post_pairs=len(post),
               post_centroid_pairs=sum(p['centroid_distance_mm'] is not None for p in post))
(ROOT / 'bed_audit.json').write_text(json.dumps(dict(summary=summary,sessions=sessions,
                                                   contacts=contacts,pairs=pairs),indent=2)+'\n')
with (ROOT / 'centroid_pairs.csv').open('w', newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=list(pairs[0]))
    writer.writeheader(); writer.writerows(pairs)
print(json.dumps(summary,indent=2))
for s in sessions:
    print('SESSION',s)
for p in pairs:
    print('PAIR',p['trial_index'],p['phase'],p['gp_direction'],
          'gap fractions',p['gp_fraction'],p['square_sample_fraction'],
          'centroid distance',p['centroid_distance_mm'])
