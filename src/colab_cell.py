#@title ▶ לחץ כאן כדי לתמלל { display-mode: "form" }
#@markdown כמה אנשים מדברים בשיחה?
speakers = 2 #@param {type:"integer"}

import html, shutil, subprocess, sys
from pathlib import Path
from google.colab import files
from IPython.display import HTML, display

# Checked without importing torch, because the installation below may replace it.
if not shutil.which("nvidia-smi") or subprocess.run(["nvidia-smi"], capture_output=True).returncode:
    raise SystemExit("אין כרגע כרטיס מסך. בתפריט: סביבת זמן ריצה ← שינוי סוג זמן הריצה ← T4 GPU, ואז להריץ שוב. אם אין GPU פנוי, נסה שוב בעוד כמה שעות.")

print("שלב 1 מתוך 4: בחר את ההקלטה")
uploaded = files.upload()
if len(uploaded) != 1:
    raise SystemExit("צריך לבחור הקלטה אחת. הרץ שוב.")
recording = Path(next(iter(uploaded)))
del uploaded

try:
    print("שלב 2 מתוך 4: מכין את הכלים (כמה דקות). השאר את המסך דולק")
    pip = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "faster-whisper==1.2.1", "pyannote.audio==4.2.0"], capture_output=True, text=True)
    if pip.returncode:
        raise SystemExit("ההתקנה נכשלה:\n" + pip.stderr[-1500:])
    Path("engine.py").write_text(ENGINE, encoding="utf-8")
    import torch
    import engine

    audio = engine.load_audio(recording)
    print(f"אורך ההקלטה: {len(audio) / engine.RATE / 60:.1f} דקות")
    print("שלב 3 מתוך 4: מזהה מי מדבר")
    turns = engine.diarize(audio, speakers)
    torch.cuda.empty_cache()
    print("שלב 4 מתוך 4: מתמלל")
    words = engine.transcribe(audio, progress=lambda p: print(f"\r{p:.0%}", end=""))
    page = engine.render(engine.build_lines(words, turns), recording, VIEWER)
    print("\nמוכן!")
    display(HTML(f'<iframe srcdoc="{html.escape(page)}" style="width:100%;height:85vh;border:0" allow="clipboard-write"></iframe>'))
    result = recording.with_suffix(".html")
    result.write_text(page, encoding="utf-8")
    files.download(str(result))
finally:
    recording.unlink(missing_ok=True)
