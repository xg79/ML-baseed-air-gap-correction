"""Local-only draft ASR; timestamps refer to original audio, not verified quotations."""
from pathlib import Path
import json
import time
from faster_whisper import WhisperModel, BatchedInferencePipeline

out = Path(__file__).resolve().parent
print('Loading multilingual small model for local CPU transcription', flush=True)
model = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=6,
                     download_root='/tmp/icra_audio_review_20260911/models')
pipeline = BatchedInferencePipeline(model=model)
segments, info = pipeline.transcribe('/home/xg/Documents/Grey Friars Green.m4a',
    batch_size=4, beam_size=3, vad_filter=True, condition_on_previous_text=False)
print(f'Language: {info.language}; probability: {info.language_probability:.3f}', flush=True)
records=[]
with (out/'meeting_asr_draft.txt').open('w') as f:
    f.write('Automatic local transcription: may contain recognition errors; not a verified verbatim transcript.\n')
    for s in segments:
        line=f'[{s.start/60:06.2f}–{s.end/60:06.2f} min] {s.text.strip()}'
        f.write(line+'\n'); f.flush()
        records.append({'start':s.start,'end':s.end,'text':s.text,
                        'avg_logprob':s.avg_logprob,'no_speech_prob':s.no_speech_prob})
        print(line,flush=True)
(out/'meeting_asr_draft.json').write_text(json.dumps(records,ensure_ascii=False,indent=2))
print('Transcription complete.',flush=True)
