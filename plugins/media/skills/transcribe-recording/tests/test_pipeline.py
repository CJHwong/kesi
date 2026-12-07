#!/usr/bin/env python3
"""Unit tests for the deterministic half of the recording-notes skill.

The five behaviours here each shipped as a bug at least once. They are pure functions, so
they are worth pinning: a regression in any of them costs a whole run.

Run: python3 -m unittest discover -s tests -v
"""

import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import pipeline  # noqa: E402


def load_transcriber():
    spec = importlib.util.spec_from_file_location("transcribe", SCRIPTS / "transcribe.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NormalizeSegmentsTest(unittest.TestCase):
    def test_drops_zero_length_segments(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "a"},
            {"start": 1.0, "end": 1.0, "text": "b"},
            {"start": 1.0, "end": 2.0, "text": "c"},
        ]
        clean, dropped, clamped = pipeline.normalize_segments(segments, 2.5)
        self.assertEqual(dropped, 1)
        self.assertEqual(clamped, 0)
        self.assertEqual([s["text"] for s in clean], ["a", "c"])

    def test_clamps_a_tail_that_overshoots_the_audio(self):
        segments = [{"start": 44.0, "end": 45.94, "text": "last"}]
        clean, _, clamped = pipeline.normalize_segments(segments, 45.494)
        self.assertEqual(clamped, 1)
        self.assertEqual(clean[0]["end"], 45.494)

    def test_drops_segments_placed_past_the_audio(self):
        segments = [
            {"start": 0.0, "end": 5.0, "text": "one"},
            {"start": 5.0, "end": 10.0, "text": "two"},
            {"start": 10.0, "end": 15.0, "text": "three"},
            {"start": 15.0, "end": 20.0, "text": "four"},
            {"start": 66.0, "end": 68.0, "text": "..."},
            {"start": 68.0, "end": 70.0, "text": "..."},
        ]
        clean, dropped, _ = pipeline.normalize_segments(segments, 60.0)
        self.assertEqual(len(clean), 4)
        self.assertEqual(dropped, 2)

    def test_drops_wordless_segments(self):
        segments = [
            {"start": 0.0, "end": 5.0, "text": "real"},
            {"start": 5.0, "end": 6.0, "text": "  ...  "},
        ]
        clean, dropped, _ = pipeline.normalize_segments(segments, 60.0)
        self.assertEqual([s["text"] for s in clean], ["real"])
        self.assertEqual(dropped, 1)

    def test_rejects_a_transcript_that_is_mostly_outside_the_audio(self):
        segments = [{"start": 0.0, "end": 1.0, "text": "one"},
                    {"start": 50.0, "end": 51.0, "text": "two"},
                    {"start": 52.0, "end": 53.0, "text": "three"}]
        with self.assertRaises(ValueError) as ctx:
            pipeline.normalize_segments(segments, 10.0)
        self.assertIn("does not belong", str(ctx.exception))

    def test_clamps_a_long_padding_tail_instead_of_failing(self):
        segments = [{"start": 55.0, "end": 58.0, "text": "real"},
                    {"start": 58.0, "end": 74.0, "text": "tail"}]
        clean, _, clamped = pipeline.normalize_segments(segments, 60.0)
        self.assertEqual(clamped, 1)
        self.assertEqual(clean[-1]["end"], 60.0)

    def test_rejects_all_zero_length(self):
        segments = [{"start": 1.0, "end": 1.0, "text": "x"}]
        with self.assertRaises(ValueError):
            pipeline.normalize_segments(segments, 10.0)

    def test_rejects_segment_without_text(self):
        with self.assertRaises(ValueError):
            pipeline.normalize_segments([{"start": 0.0, "end": 1.0}], 10.0)


class FindHelperTest(unittest.TestCase):
    def test_uses_the_bundled_helper(self):
        os.environ.pop("MEETING_MINUTES_DIARIZER", None)
        self.assertEqual(pipeline.find_helper(), SCRIPTS / "nemotron_diarization.py")

    def test_override_must_exist(self):
        os.environ["MEETING_MINUTES_DIARIZER"] = "/no/such/helper.py"
        try:
            self.assertIsNone(pipeline.find_helper())
        finally:
            del os.environ["MEETING_MINUTES_DIARIZER"]


class RuntimeRecordTest(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())

    def write(self, name, content):
        path = self.dir / name
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    def test_missing_file_is_a_problem_not_a_crash(self):
        record, problem = pipeline.read_runtime(self.dir / "nope.json")
        self.assertIsNone(record)
        self.assertIn("missing", problem)

    def test_malformed_json_is_a_problem(self):
        record, problem = pipeline.read_runtime(self.write("bad.json", "{not json"))
        self.assertIsNone(record)
        self.assertIn("cannot be read", problem)

    def test_missing_keys_is_a_problem(self):
        record, problem = pipeline.read_runtime(self.write("keys.json", {"model": "/x"}))
        self.assertIsNone(record)
        self.assertIn("binary", problem)

    def test_valid_record_round_trips(self):
        model = self.dir / "m.gguf"
        binary = self.dir / "b"
        model.write_bytes(b"m")
        binary.write_bytes(b"b")
        path = self.write("ok.json", {"model": str(model), "binary": str(binary)})
        record, problem = pipeline.read_runtime(path)
        self.assertIsNone(problem)
        self.assertEqual(record["model"], str(model))


class ClockTest(unittest.TestCase):
    def test_hms(self):
        self.assertEqual(pipeline.hms(0), "0:00:00")
        self.assertEqual(pipeline.hms(65), "0:01:05")
        self.assertEqual(pipeline.hms(3725), "1:02:05")


class ModelChoiceTest(unittest.TestCase):
    def test_mandarin_uses_the_quantised_breeze(self):
        tx = load_transcriber()
        for lang in ("zh", "cmn", "yue", "zh-Hant"):
            with self.subTest(lang=lang):
                self.assertIn("Breeze", tx.default_model(lang))
                self.assertIn("q8", tx.default_model(lang))

    def test_other_languages_use_turbo(self):
        tx = load_transcriber()
        self.assertIn("turbo", tx.default_model("en"))
        self.assertIn("turbo", tx.default_model(""))

    def test_every_default_is_8_bit(self):
        """The skill ships 8-bit defaults only: same quantisation across languages."""
        tx = load_transcriber()
        for lang in ("zh", "en", "zh-min-nan"):
            with self.subTest(lang=lang):
                model = tx.default_model(lang)
                self.assertTrue(any(tag in model for tag in ("8bit", "q8")), model)

    def test_hokkien_uses_the_hokkien_port(self):
        tx = load_transcriber()
        for lang in ("zh-min-nan", "nan", "hokkien", "taigi"):
            with self.subTest(lang=lang):
                self.assertIn("26", tx.default_model(lang))
        self.assertIn("25", tx.default_model("zh"))
        self.assertIn("turbo", tx.default_model("en"))

    def test_language_codes_match_the_mlx_enum(self):
        tx = load_transcriber()
        self.assertEqual(tx.cli_language("zh-min-nan"), "")   # not a whisper language
        self.assertEqual(tx.cli_language("cmn"), "zh")
        self.assertEqual(tx.cli_language("zh-Hant"), "zh")
        self.assertEqual(tx.cli_language("yue"), "yue")
        self.assertEqual(tx.cli_language("en"), "en")


if __name__ == "__main__":
    unittest.main()
