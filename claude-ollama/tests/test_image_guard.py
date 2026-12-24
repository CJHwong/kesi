import json
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks/image-guard/image-guard.sh"


def decision(file_path, model):
    with tempfile.TemporaryDirectory() as folder:
        transcript = Path(folder) / "transcript.jsonl"
        if model:
            turn = {"type": "assistant", "message": {"model": model}}
            transcript.write_text(json.dumps(turn) + "\n")
        payload = {"tool_input": {"file_path": file_path}, "transcript_path": str(transcript)}
        result = subprocess.run(
            [str(HOOK)], input=json.dumps(payload), capture_output=True, text=True, check=True
        )
    return json.loads(result.stdout).get("hookSpecificOutput", {}).get("permissionDecision", "allow")


class ImageGuard(unittest.TestCase):
    def test_refuses_images_for_a_model_not_listed(self):
        self.assertEqual(decision("/a/x.png", "text-only-model"), "deny")
        self.assertEqual(decision("/a/X.PDF", "text-only-model"), "deny")

    def test_lets_other_files_pass(self):
        self.assertEqual(decision("/a/notes.md", "text-only-model"), "allow")

    def test_lets_claude_and_listed_models_read_images(self):
        self.assertEqual(decision("/a/x.png", "claude-opus-5"), "allow")
        self.assertEqual(decision("/a/x.png", "deepseek-v4.1-flash"), "allow")

    def test_lets_an_unknown_model_pass(self):
        self.assertEqual(decision("/a/x.png", None), "allow")


if __name__ == "__main__":
    unittest.main()
