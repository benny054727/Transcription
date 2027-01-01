import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
import engine


def word(text, start, end, p=0.9):
    return {"text": " " + text, "start": start, "end": end, "p": p}


class Lines(unittest.TestCase):
    def test_dialogue(self):
        words = [word("שלום", 0, 0.5), word("מה", 0.5, 1), word("בסדר", 1.9, 2.5), word("תודה", 2.5, 3)]
        out = engine.build_lines(words, [(0, 1.1, "B"), (1.8, 3, "A")])
        self.assertEqual([(l["speaker"], [w[0] for w in l["words"]]) for l in out["lines"]],
                         [(0, ["שלום", "מה"]), (1, ["בסדר", "תודה"])])
        self.assertEqual(out["speakers"], ["דובר 1", "דובר 2"])

    def test_word_outside_turns_goes_to_nearest(self):
        self.assertEqual(engine.speaker_of(word("כן", 1.2, 1.4), [(0, 1, "A"), (3, 4, "B")]), "A")

    def test_word_across_a_change_goes_to_larger_share(self):
        self.assertEqual(engine.speaker_of(word("כן", 0.8, 1.6), [(0, 1, "A"), (1, 2, "B")]), "B")

    def test_missed_speech_is_flagged(self):
        out = engine.build_lines([word("כן", 0, 0.5)], [(0, 0.5, "A"), (2, 5, "B")])
        self.assertTrue(out["lines"][1]["missed"])
        self.assertEqual(out["lines"][1]["start"], 2)

    def test_no_diarization_keeps_all_words(self):
        out = engine.build_lines([word("כן", 0, 0.5)], [])
        self.assertEqual(len(out["lines"][0]["words"]), 1)

    def test_silent_recording(self):
        self.assertEqual(engine.build_lines([], []), {"speakers": [], "lines": []})


class Notebook(unittest.TestCase):
    def test_bundle_is_current(self):
        source = "".join(json.loads((ROOT / "transcribe.ipynb").read_text("utf-8"))["cells"][1]["source"])
        values = {n.targets[0].id: n.value.value for n in ast.parse(source).body
                  if isinstance(n, ast.Assign) and n.targets[0].id in ("ENGINE", "VIEWER")}
        self.assertEqual(values["ENGINE"], (ROOT / "src/engine.py").read_text("utf-8"))
        self.assertEqual(values["VIEWER"], (ROOT / "src/viewer.html").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
