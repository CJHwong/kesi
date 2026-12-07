#!/usr/bin/env python3
"""The skill's transcriber: MLX Whisper on Apple Silicon.

Measured on this machine against whisper.cpp at equal quantisation (q8 versus q8), MLX is
about 20% faster on Mandarin and at least as fast on English. That is why this file drives
`mlx_whisper` and nothing else.

Why MLX beyond speed: the model is a Hugging Face repo id, `mlx_whisper` keeps it in the
Hugging Face cache every other tool on the machine already shares, and `uvx` runs it without
installing anything into the skill or the project. There is no binary to find and no second
model format to resolve.

Models, by language:
  zh / cmn / yue         Maxkuo/Breeze-ASR-25-mlx-q8          (Mandarin, q8)
  nan / zh-min-nan       doggy8088/Breeze-ASR-26-MLX-8bit      (Taiwanese Hokkien, 8-bit)
  everything else        mlx-community/whisper-large-v3-turbo (fp16)

The English model is the one fp16 default here. Three 8-bit turbo ports were tried and none
loads with the mlx_whisper build uvx installs: mlx-community/whisper-large-v3-turbo-8bit and
transcriber-app/...-8bit fail in mx.load, and ousenko/...-npz-8bit needs a newer mlx
(`quantize(method=...)`). Revisit if mlx_whisper starts pinning a newer MLX.

The two Breeze fine-tunes are not interchangeable. Handing a Mandarin meeting to the Hokkien
model, or the reverse, produces something that reads like a broken transcript rather than a
wrong-language one.

Override with --model <hf-repo-id-or-local-dir> or MLX_WHISPER_MODEL.

First use downloads the model into the Hugging Face cache (~1.6 GB each). After that it is
local. HF_HUB_OFFLINE=1 makes a run refuse to download, which fails if the model was never
fetched; that is the right setting for a machine that must not use the network.

Output: {"segments":[{"start":<s>,"end":<s>,"text":"..."}]} written to --out, plus one JSON
provenance line on stdout, which pipeline.py stores in meta.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MLX_DEFAULTS = {
    "zh": "Maxkuo/Breeze-ASR-25-mlx-q8",
    "hokkien": "doggy8088/Breeze-ASR-26-MLX-8bit",
    "default": "transcriber-app/whisper-large-v3-turbo-mlx-8bit",
}
WORD = re.compile(r"[\w一-鿿]")


def die(message: str) -> "None":
    print(message, file=sys.stderr)
    raise SystemExit(1)


def is_chinese(lang: str) -> bool:
    return lang.lower().startswith(("zh", "cmn", "yue"))


def is_hokkien(lang: str) -> bool:
    value = lang.lower()
    return value.startswith(("nan", "zh-min-nan")) or "hokkien" in value or "taigi" in value


def default_model(lang: str) -> str:
    if is_hokkien(lang):
        return MLX_DEFAULTS["hokkien"]
    return MLX_DEFAULTS["zh"] if is_chinese(lang) else MLX_DEFAULTS["default"]


def cli_language(lang: str) -> str:
    """mlx_whisper accepts only its own language enum. Hokkien is not in it, so let the
    model detect; `cmn` is not either, but `zh` is the same thing there."""
    value = lang.lower()
    if is_hokkien(value):
        return ""
    if value.startswith(("cmn", "zh-hant", "zh-hans")):
        return "zh"
    return value


def transcribe(model_ref: str, wav: str, lang: str) -> dict:
    """Run the frozen runner. It pins mlx-whisper and MLX, and carries the quantize shim."""
    if shutil.which("uv") is None:
        die("uv is not on PATH. Install uv, or run this skill on a machine that has it.")
    runner = Path(__file__).resolve().parent / "mlx_runner.py"
    handle = tempfile.NamedTemporaryFile(prefix="mm-mlx-", suffix=".json", delete=False)
    handle.close()
    cmd = ["uv", "run", "--script", str(runner), "--wav", wav,
           "--out", handle.name, "--model", model_ref]
    code = cli_language(lang)
    if code:
        cmd += ["--lang", code]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        Path(handle.name).unlink(missing_ok=True)
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-8:]
        die("mlx_whisper failed:\n" + "\n".join(tail)
            + "\nIf the model is an MLX port, check that its weights load with mx.load.")
    raw = json.loads(Path(handle.name).read_text(encoding="utf-8"))
    Path(handle.name).unlink(missing_ok=True)

    segments = []
    for row in raw.get("segments") or []:
        text = (row.get("text") or "").strip()
        # The runner already drops wordless padding; keep the guard for other runners.
        if text and WORD.search(text):
            segments.append({"start": round(float(row["start"]), 3),
                             "end": round(float(row["end"]), 3), "text": text})
    if not segments:
        die("no text came back; check the language and the audio")
    return {"segments": segments, "language": lang}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wav", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--lang", default="")
    parser.add_argument("--model", default=None,
                        help="Hugging Face repo id, or a local MLX model directory")
    args = parser.parse_args()

    model_ref = args.model or os.environ.get("MLX_WHISPER_MODEL") or default_model(args.lang)
    result = transcribe(model_ref, args.wav, args.lang)

    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"segments": result["segments"]}, ensure_ascii=False, indent=2),
                   encoding="utf-8")

    print(json.dumps({
        "segments": len(result["segments"]),
        "engine": "mlx",
        "model": model_ref,
        "language": result["language"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
