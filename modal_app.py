"""Hosting on Modal: the website on a small machine, the transcription on a GPU that runs only when needed."""
import os
from pathlib import Path

import modal
import modal.exception

ROOT = Path(__file__).parent
app = modal.App("tamlul")
store = modal.Dict.from_name("tamlul-jobs", create_if_missing=True)


def download_models():
    from huggingface_hub import snapshot_download

    import engine

    for name in (engine.ASR_MODEL, engine.SEGMENTATION_MODEL, engine.VOICE_MODEL):
        snapshot_download(name)


def with_code(image):
    return image.add_local_python_source("engine", "server").add_local_dir(ROOT / "site", "/root/site")


gpu_image = with_code(
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg")
    # torch 2.8 is built for CUDA 12, which faster-whisper needs; newer builds use CUDA 13.
    .pip_install(
        "torch==2.8.0", "torchaudio==2.8.0", "torchcodec==0.7.0",
        "faster-whisper==1.2.1", "pyannote.audio==4.2.0", "fastapi==0.170.9",
    )
    .add_local_python_source("engine", copy=True)
    .run_function(download_models)
    .env({"HF_HUB_OFFLINE": "1", "PYANNOTE_METRICS_ENABLED": "0"})
)
web_image = with_code(modal.Image.debian_slim(python_version="3.12").pip_install("fastapi==0.170.9"))

if modal.is_local():
    password = modal.Secret.from_dict({"APP_PASSWORD": os.environ["APP_PASSWORD"]})
else:
    password = modal.Secret.from_dict({})


# One machine at a time and a time limit, so that a fault cannot use up the free credit.
@app.function(image=gpu_image, gpu="T4", memory=8192, timeout=3600, max_containers=1, scaledown_window=10)
def transcribe(job):
    import engine
    import server

    def work(path, speakers, report):
        report("preparing")
        audio = engine.load_audio(path)
        report("speakers")
        turns = engine.diarize(audio, speakers)
        report("words")
        words = engine.transcribe(audio, progress=lambda p: report("words", p))
        return engine.build_lines(words, turns)

    server.run_job(store, job, work)


def crashed(call_id):
    errors = modal.exception
    try:
        modal.FunctionCall.from_id(call_id).get(timeout=0)
    except errors.FunctionTimeoutError:
        return True  # the job itself ran out of time
    except (TimeoutError, errors.TimeoutError, errors.ConnectionError, OSError):
        return False  # still running, or Modal could not be asked just now
    except Exception:
        return True
    return True  # returned; the caller checks whether it left a result


@app.function(image=web_image, secrets=[password], max_containers=1, scaledown_window=60)
@modal.concurrent(max_inputs=50)
@modal.asgi_app(label="tamlul")
def web():
    import server

    return server.create_app(store, lambda job: transcribe.spawn(job).object_id, crashed, os.environ["APP_PASSWORD"])


@app.function(image=web_image, schedule=modal.Period(days=1))
def cleanup():
    import server

    server.forget_old(store)
