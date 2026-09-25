"""Author-provided processed offsets; no raw waveform verification.

2026-09-13: Author confirmed final three human GP values appended;
force-prior settings unchanged. Missing square planar 2.5 is penultimate.
Extra square coordinates from initially good contacts are kept separately;
a returned coordinate alone is not classified here as a false alarm.
"""
import json
import statistics

data = {
    'gp_without_early_stopping_planar': [1.1,.5,0,1.6,2.3,1,.5,.6,.8,1.4,2.9,0,1.6,.2,.3,.4,.2],
    'gp_without_early_stopping_skin': [2,.3,.4,0,.2,.6,.7,.1,.2,.5,.6],
    'square_planar': [3.5,2.3,4.3,2.3,1.2,.5,.9,4.3,2.5,6.7,1.2,.5,5.5,4.2,4.2,2.5,7.3],
    'square_skin': [3.3,2,1.2,.4,.3,.4,1.2,2.3,1.3,2.6,4.2],
}
extra_square_coordinates_good_contacts = {'planar': [2.5,4.3], 'skin': [2.0]}
for name, values in data.items():
    assert len(values) == (17 if name.endswith('planar') else 11)
    print(name, len(values), f'{statistics.mean(values):.2f} +/- {statistics.stdev(values):.2f} mm')
print(json.dumps(data, indent=2))
