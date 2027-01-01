"""Hebrew call transcription: faster-whisper (ivrit.ai) + pyannote speaker diarization."""
import base64
import json
import os
import subprocess
from pathlib import Path

ASR_MODEL = "ivrit-ai/whisper-large-v3-ct2"
# Freely downloadable models: no account or access token needed.
SEGMENTATION_MODEL = "ivrit-ai/pyannote-segmentation-3.0"
VOICE_MODEL = "pyannote/wespeaker-voxceleb-resnet34-LM"
RATE = 16000
MAX_PAUSE = 1.5  # a longer silence starts a new line
MIN_MISSED = 1.5  # speech at least this long with no words is flagged


def load_audio(path):
    import numpy as np

    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    run = subprocess.run(cmd, capture_output=True)
    if run.returncode or not run.stdout:
        raise ValueError("לא הצלחתי לקרוא את הקובץ. ודא שזה קובץ הקלטה תקין.\n" + run.stderr.decode(errors="replace")[-500:])
    return np.frombuffer(run.stdout, dtype=np.float32).copy()


def transcribe(audio, model=ASR_MODEL, device="cuda", progress=None):
    """Return [{text, start, end, p}] for every recognised word."""
    from faster_whisper import WhisperModel

    asr = WhisperModel(model, device=device, compute_type="float16" if device == "cuda" else "int8")
    segments, info = asr.transcribe(
        audio,
        language="he",
        beam_size=5,
        word_timestamps=True,
        # Carrying text between windows makes Whisper repeat itself on long calls.
        condition_on_previous_text=False,
        vad_filter=True,
        # More sensitive than the default, so quiet phone speech is kept.
        vad_parameters={"threshold": 0.3, "min_silence_duration_ms": 1000, "speech_pad_ms": 400},
    )
    words = []
    for segment in segments:
        for w in segment.words or []:
            words.append({"text": w.word, "start": float(w.start), "end": float(w.end), "p": float(w.probability)})
        if progress:
            progress(min(segment.end / info.duration, 1.0))
    return words


def diarize(audio, speakers=2, device="cuda"):
    """Return [(start, end, speaker label)]."""
    # pyannote reports usage statistics (such as recording length) unless told not to.
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    import torch
    from pyannote.audio.core.plda import PLDA
    from pyannote.audio.pipelines import SpeakerDiarization

    # Same settings as the published speaker-diarization-3.1 pipeline.
    pipeline = SpeakerDiarization(
        segmentation=SEGMENTATION_MODEL,
        embedding=VOICE_MODEL,
        clustering="AgglomerativeClustering",
        embedding_exclude_overlap=True,
        segmentation_batch_size=32,
        embedding_batch_size=32,
        # Unused by this clustering, but left out it is fetched from a repository that needs a login.
        plda=PLDA.__new__(PLDA),
    )
    pipeline.instantiate(
        {
            "segmentation": {"min_duration_off": 0.0},
            "clustering": {"method": "centroid", "min_cluster_size": 12, "threshold": 0.7045654963945799},
        }
    )
    pipeline.to(torch.device(device))
    result = pipeline({"waveform": torch.from_numpy(audio)[None], "sample_rate": RATE}, num_speakers=speakers)
    # The "exclusive" version has one speaker at a time, which suits word assignment.
    turns = result.exclusive_speaker_diarization
    return [(t.start, t.end, label) for t, _, label in turns.itertracks(yield_label=True)]


def speaker_of(word, turns):
    """The speaker overlapping the word the most, or else the nearest one."""
    if not turns:
        return None
    overlap = {}
    for start, end, label in turns:
        shared = min(end, word["end"]) - max(start, word["start"])
        if shared > 0:
            overlap[label] = overlap.get(label, 0) + shared
    if overlap:
        return max(overlap, key=overlap.get)
    middle = (word["start"] + word["end"]) / 2
    return min(turns, key=lambda t: max(t[0] - middle, middle - t[1]))[2]


def missed_speech(words, turns):
    """Stretches where somebody speaks but no word was recognised."""
    missed = []
    for start, end, label in turns:
        at = start
        for w in words:
            if w["end"] <= at or w["start"] >= end:
                continue
            if w["start"] - at >= MIN_MISSED:
                missed.append((at, w["start"], label))
            at = max(at, w["end"])
        if end - at >= MIN_MISSED:
            missed.append((at, end, label))
    return missed


def build_lines(words, turns):
    """Merge words and speaker turns into dialogue lines. No word is ever dropped."""
    words = sorted(words, key=lambda w: w["start"])
    lines = []
    for w in words:
        label = speaker_of(w, turns)
        last = lines[-1] if lines else None
        if last is None or last["label"] != label or w["start"] - last["end"] > MAX_PAUSE:
            last = {"label": label, "start": w["start"], "end": w["end"], "words": []}
            lines.append(last)
        last["words"].append([w["text"].strip(), round(w["p"], 2)])
        last["end"] = max(last["end"], w["end"])
    for start, end, label in missed_speech(words, turns):
        lines.append({"label": label, "start": start, "end": end, "words": [], "missed": True})
    lines.sort(key=lambda line: line["start"])

    order = {}
    for line in lines:
        line["speaker"] = order.setdefault(line.pop("label"), len(order))
        line["start"], line["end"] = round(line["start"], 2), round(line["end"], 2)
    return {"speakers": [f"דובר {i + 1}" for i in range(len(order))], "lines": lines}


def render(transcript, recording, template):
    """A single self-contained page: transcript, editor and the recording itself."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(recording), "-vn", "-ac", "1", "-ar", str(RATE), "-b:a", "24k", "-f", "mp3", "-"]
    mp3 = subprocess.run(cmd, capture_output=True, check=True).stdout
    data = {**transcript, "title": Path(recording).stem}
    return template.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")).replace(
        "__AUDIO__", "data:audio/mpeg;base64," + base64.b64encode(mp3).decode()
    )
