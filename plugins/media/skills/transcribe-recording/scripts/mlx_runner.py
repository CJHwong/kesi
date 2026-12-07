#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "mlx-whisper==0.4.3",
#   "mlx==0.32.4",
# ]
# ///
"""Frozen MLX Whisper runner for the recording-notes skill.

Two reasons this exists instead of shelling out to the `mlx_whisper` CLI:

1. **Frozen versions.** The dependency pins above are part of the skill package, so a run
   two months from now uses the same mlx-whisper and MLX as the run that was tested.
2. **One compatibility shim, in our code.** MLX renamed its quantization keyword from
   `method` to `mode`, and quantised community ports still ship `"method": "affine"` in
   their config. Without the shim those ports die at load time with
   `quantize() got an unexpected keyword argument 'method'`. The shim translates the old
   keyword; it changes no weights.

Contract: writes {"segments":[{"start":<s>,"end":<s>,"text":"..."}]} to --out, and prints one
JSON provenance line on stdout. Same shape as every other transcriber in this skill.
"""

from __future__ import annotations

import argparse
import inspect
import json
import sys

import mlx.nn as nn

_QUANTIZE = nn.quantize
_ACCEPTS = set(inspect.signature(_QUANTIZE).parameters)


def _quantize_compat(model, *args, **kwargs):
    """Accept the keywords older quantised ports put in their config.

    MLX renamed `method` to `mode`, and the ports also pass `dtype`, which this MLX does not
    take. Translate the first, drop the second, pass everything the installed signature
    accepts. Weights are untouched; only the call shape changes.
    """
    if "method" in kwargs and "mode" not in kwargs:
        kwargs["mode"] = kwargs.pop("method")
    kwargs.pop("method", None)
    forwarded = {key: value for key, value in kwargs.items() if key in _ACCEPTS}
    return _QUANTIZE(model, *args, **forwarded)


nn.quantize = _quantize_compat

import mlx_whisper  # noqa: E402  (must follow the patch)

WORD_UNSAFE = set("... ・♪♫ 　")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wav", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--lang", default="")
    args = parser.parse_args()

    kwargs = {"path_or_hf_repo": args.model}
    if args.lang:
        kwargs["language"] = args.lang
    try:
        result = mlx_whisper.transcribe(args.wav, **kwargs)
    except Exception as exc:  # surface the model's own error, not a traceback
        print(f"mlx_whisper failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)

    segments = []
    for row in result.get("segments") or []:
        text = (row.get("text") or "").strip()
        if not text or all(char in WORD_UNSAFE for char in text) or not text.strip(".。…・♪♫ "):
            continue
        segments.append({"start": round(float(row["start"]), 3),
                         "end": round(float(row["end"]), 3), "text": text})
    if not segments:
        print("no text came back; check the language and the audio", file=sys.stderr)
        raise SystemExit(1)

    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump({"segments": segments}, handle, ensure_ascii=False, indent=2)

    print(json.dumps({"segments": len(segments), "model": args.model,
                      "language": result.get("language", args.lang)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
