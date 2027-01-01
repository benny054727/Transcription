"""Bundle src/ into the single-cell notebook that opens in Colab. Run after changing src/."""
import json
from pathlib import Path

root = Path(__file__).parent
read = lambda name: (root / "src" / name).read_text(encoding="utf-8")
form, body = read("colab_cell.py").split("\nimport html", 1)
bundle = f"\nENGINE = {json.dumps(read('engine.py'), ensure_ascii=False)}\nVIEWER = {json.dumps(read('viewer.html'), ensure_ascii=False)}\n"
source = form + "\n" + bundle + "\nimport html" + body
intro = """<div dir="rtl">

# תמלול שיחות בעברית

1. לחץ על כפתור ההפעלה ▶ למטה. אם מופיעה אזהרה, בחר "הפעל בכל זאת".
2. בחר את ההקלטה מהטלפון.
3. השאר את הדף פתוח ואת המסך דולק עד שהתמלול מופיע. קובץ התמלול גם יורד לטלפון.

</div>"""
notebook = {
    "nbformat": 4,
    "nbformat_minor": 0,
    "metadata": {
        "accelerator": "GPU",
        # Keeps private transcripts out of the notebook if it is saved.
        "colab": {"provenance": [], "gpuType": "T4", "private_outputs": True},
        "kernelspec": {"name": "python3", "display_name": "Python 3"},
    },
    "cells": [
        {"cell_type": "markdown", "metadata": {}, "source": intro.splitlines(True)},
        {"cell_type": "code", "metadata": {"cellView": "form"}, "execution_count": None, "outputs": [], "source": source.splitlines(True)},
    ],
}
(root / "transcribe.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
