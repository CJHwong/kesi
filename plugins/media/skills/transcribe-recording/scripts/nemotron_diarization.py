#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Optional local Nemotron V3 speaker turns for timestamped ASR, with no name inference."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import wave

SCHEMA = "nemotron-diarization/v1"
MODEL_REVISION = "f667ed73aee57d40cc39428eb768b4fd87a0a29e"
MODEL_SHA256 = "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1"
RUNTIME_VERSION = "nemo-speech 0.2.0"
MAX_SPEAKERS = 8


class DiarizationUnavailable(ValueError):
    """Optional speaker information cannot be supplied reliably."""


def interval(start, end):
    if isinstance(start, bool) or isinstance(end, bool):
        raise ValueError("boolean timestamp")
    try:
        start, end = float(start), float(end)
    except OverflowError as exc:  # a JSON integer too large for a float
        raise ValueError("timestamp out of range") from exc
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise ValueError("timestamps must be finite, nonnegative and increasing")
    return start, end


def read_segments(path: Path):
    """Read Breeze segments, prepared/aligned minutes, Whisper JSON, or SRT."""
    raw = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".srt":
        segments = []
        for block in re.split(r"\n\s*\n", raw.replace("\r\n", "\n").strip()):
            lines = block.splitlines()
            at = 1 if lines and lines[0].strip().isdigit() else 0
            if at >= len(lines):
                continue
            m = re.fullmatch(r"(\d+:\d{2}:\d{2}[,.]\d{3})\s+-->\s+(\d+:\d{2}:\d{2}[,.]\d{3})", lines[at])
            if not m:
                raise ValueError("invalid SRT cue")
            def seconds(v):
                h, minute, sec = v.replace(",", ".").split(":")
                if int(minute) >= 60 or float(sec) >= 60:
                    raise ValueError("invalid SRT clock")
                return 3600 * int(h) + 60 * int(minute) + float(sec)
            segments.append({"start_s": seconds(m[1]), "end_s": seconds(m[2]),
                             "text": "\n".join(lines[at + 1:])})
    else:
        data = json.loads(raw)
        segments = data.get("segments") if isinstance(data, dict) else data
    if not isinstance(segments, list) or not segments:
        raise ValueError("a nonempty timestamped segment list is required")
    result = []
    for seg in segments:
        if not isinstance(seg, dict) or not isinstance(seg.get("text"), str):
            raise ValueError("each segment must carry text")
        s = copy.deepcopy(seg)
        start, end = interval(s.get("start_s", s.get("start")), s.get("end_s", s.get("end")))
        s.update(start_s=start, end_s=end)
        if "diarization" in s:
            raise ValueError("input already contains diarization; use original ASR input")
        result.append(s)
    return result


def read_rttm(raw: str):
    turns, files = [], set()
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split()
        if len(fields) != 10 or fields[0] != "SPEAKER" or fields[2] != "1":
            raise DiarizationUnavailable("invalid_rttm")
        try:
            start, end = interval(float(fields[3]), float(fields[3]) + float(fields[4]))
        except (ValueError, TypeError) as exc:
            raise DiarizationUnavailable("invalid_rttm_timestamps") from exc
        files.add(fields[1])
        turns.append({"start_s": start, "end_s": end, "speaker_id": fields[7]})
    if len(files) > 1:
        raise DiarizationUnavailable("multiple_recordings_in_rttm")
    ids = sorted({t["speaker_id"] for t in turns})
    if len(ids) > MAX_SPEAKERS:
        raise DiarizationUnavailable("speaker_limit_exceeded")
    # Do not expose backend labels as people or rely on their numbering convention.
    mapping = {s: f"speaker_{i + 1}" for i, s in enumerate(sorted(ids, key=lambda s: min(
        t["start_s"] for t in turns if t["speaker_id"] == s)))}
    for t in turns:
        t["speaker_id"] = mapping[t["speaker_id"]]
    return turns


def align_segments(segments, turns):
    """Keep ASR text and named Meet attribution intact; add generic acoustic evidence only."""
    result = []
    for source in segments:
        seg = copy.deepcopy(source)
        lo, hi = interval(seg["start_s"], seg["end_s"])
        spans = [(max(lo, t["start_s"]), min(hi, t["end_s"]), t["speaker_id"])
                 for t in turns if t["start_s"] < hi and t["end_s"] > lo]
        ids = sorted({s for _, _, s in spans})
        points = sorted({lo, hi, *(p for a, b, _ in spans for p in (a, b))})
        covered = overlap = 0.0
        for a, b in zip(points, points[1:]):
            active = {s for start, end, s in spans if start < b and end > a}
            if active:
                covered += b - a
            if len(active) > 1:
                overlap += b - a
        coverage = covered / (hi - lo)
        status = ("overlap" if overlap > 1e-8 else "mixed" if len(ids) > 1 else
                  "unmatched" if not ids else "low_coverage" if coverage < .9 else "matched")
        seg["diarization"] = {"status": status, "speaker_id": ids[0] if status == "matched" else None,
                              "candidates": ids, "coverage": round(coverage, 6),
                              "overlap_s": round(overlap, 6), "identity_verified": False}
        result.append(seg)
    return result


def apply_turns(segments, rttm, *, expected_speakers=None):
    if expected_speakers is not None and not 1 <= expected_speakers <= MAX_SPEAKERS:
        raise DiarizationUnavailable("speaker_limit_exceeded")
    turns = read_rttm(rttm)
    if not turns:
        raise DiarizationUnavailable("no_speech_detected")
    aligned = align_segments(segments, turns)
    return {"schema": SCHEMA, "status": "completed", "reason": "diarization_applied",
            "diarization_available": True,
            "model": None, "turns_source": "supplied_rttm",
            "speaker_count": len({t["speaker_id"] for t in turns}),
            "segments": aligned, "turns": turns,
            "review_required": any(s["diarization"]["status"] != "matched" for s in aligned)}


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify_runtime(binary, expected_sha256=None):
    """Resolve the executable that will run and confirm it is the supported release.

    The version reply alone is the executable's own claim. Only a SHA-256 recorded when
    the checksummed release was installed binds the run to that release.
    """
    found = shutil.which(str(binary))
    if found is None:
        raise DiarizationUnavailable("runtime_missing")
    resolved = Path(found).resolve()
    try:
        digest = file_sha256(resolved)
    except OSError as exc:
        raise DiarizationUnavailable("runtime_unreadable") from exc
    if expected_sha256 is not None and digest != str(expected_sha256).lower():
        raise DiarizationUnavailable("runtime_checksum_mismatch")
    try:
        result = subprocess.run([str(resolved), "--version"], capture_output=True, text=True,
                                timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise DiarizationUnavailable("runtime_timeout") from exc
    except (OSError, UnicodeError) as exc:
        raise DiarizationUnavailable("runtime_unavailable") from exc
    if result.returncode or result.stdout.strip() != RUNTIME_VERSION:
        raise DiarizationUnavailable("unsupported_runtime_version")
    return {"version": RUNTIME_VERSION, "path": str(resolved), "sha256": digest,
            "sha256_verified": expected_sha256 is not None}


def run_native(audio, model, expected_sha256, binary, timeout_s, device="cpu", binary_sha256=None):
    audio, model = Path(audio).resolve(), Path(model).resolve()
    if not audio.is_file() or not model.is_file():
        raise DiarizationUnavailable("audio_or_model_missing")
    if expected_sha256 != MODEL_SHA256:
        raise DiarizationUnavailable("unsupported_model_revision")
    try:
        model_digest = file_sha256(model)
    except OSError as exc:
        raise DiarizationUnavailable("model_unreadable") from exc
    if model_digest != expected_sha256:
        raise DiarizationUnavailable("model_checksum_mismatch")
    # Converted media shares the original ASR clock, so there is no hidden offset or trimming.
    try:
        with wave.open(str(audio), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
                raise DiarizationUnavailable("requires_pcm16_mono_16khz_wav")
            duration = wav.getnframes() / 16000
    except (OSError, EOFError, wave.Error) as exc:
        raise DiarizationUnavailable("invalid_audio") from exc
    runtime = verify_runtime(binary, binary_sha256)
    with tempfile.TemporaryDirectory(prefix="nemotron-turns-") as temp:
        output = Path(temp) / "turns.rttm"
        # Run the file that was verified, not whatever PATH resolves to later.
        command = [runtime["path"], "diarize", str(audio), "--model", str(model), "--preset", "v3-offline",
                   "--device", device, "--format", "rttm", "--output", str(output)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=timeout_s)
        except FileNotFoundError as exc:
            raise DiarizationUnavailable("runtime_missing") from exc
        except subprocess.TimeoutExpired as exc:
            raise DiarizationUnavailable("runtime_timeout") from exc
        except (OSError, UnicodeError) as exc:
            raise DiarizationUnavailable("runtime_unavailable") from exc
        if result.returncode or not output.is_file():
            raise DiarizationUnavailable(f"runtime_exit_{result.returncode}")
        try:
            if file_sha256(runtime["path"]) != runtime["sha256"]:
                raise DiarizationUnavailable("runtime_changed_during_inference")
        except OSError as exc:
            raise DiarizationUnavailable("runtime_unreadable") from exc
        try:
            return output.read_text(), duration, runtime
        except (OSError, UnicodeError) as exc:
            raise DiarizationUnavailable("runtime_output_unreadable") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transcript", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--speaker-srt", type=Path, help="Optional separately labelled SRT artifact")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--audio", type=Path)
    source.add_argument("--rttm", type=Path, help="Use existing turns without loading a model")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--model-sha256", default=MODEL_SHA256)
    parser.add_argument("--binary", default="nemo-speech")
    parser.add_argument("--binary-sha256", help="SHA-256 recorded when the release was installed")
    parser.add_argument("--device", choices=("cpu", "auto", "metal", "cuda"), default="cpu")
    parser.add_argument("--timeout-s", type=int, default=300)
    parser.add_argument("--expected-speakers", type=int)
    parser.add_argument("--required", action="store_true", help="Return blocked instead of ASR-only fallback")
    args = parser.parse_args(argv)
    if args.timeout_s < 1 or args.timeout_s > 3600:
        parser.error("timeout-s must be between 1 and 3600")
    outputs = [p for p in (args.output, args.speaker_srt) if p]
    if len({p.resolve() for p in outputs}) != len(outputs):
        parser.error("receipt and SRT must be separate artifacts")
    for output in outputs:
        if output.resolve() in {p.resolve() for p in (args.transcript, args.audio, args.rttm, args.model) if p}:
            parser.error("output must not overwrite an input")
        if output.exists():
            parser.error("output already exists; choose a new run artifact")
    started = time.monotonic()
    segments = []
    try:
        segments = read_segments(args.transcript)
        if args.expected_speakers is not None and not 1 <= args.expected_speakers <= MAX_SPEAKERS:
            raise DiarizationUnavailable("speaker_limit_exceeded")
        duration = None
        if args.audio:
            if args.model is None:
                raise DiarizationUnavailable("explicit_model_and_checksum_required")
            raw, duration, runtime = run_native(args.audio, args.model, args.model_sha256,
                                                args.binary, args.timeout_s, args.device,
                                                args.binary_sha256)
            if any(s["end_s"] > duration + .1 for s in segments):
                raise DiarizationUnavailable("transcript_outside_audio_timeline")
        else:
            try:
                raw = args.rttm.read_text()
            except (OSError, UnicodeError) as exc:
                raise DiarizationUnavailable("rttm_unavailable") from exc
        receipt = apply_turns(segments, raw, expected_speakers=args.expected_speakers)
        if duration is not None:
            if any(t["end_s"] > duration + .1 for t in receipt["turns"]):
                raise DiarizationUnavailable("turns_outside_audio_timeline")
            receipt["audio_duration_s"] = duration
            receipt["turns_source"] = "native_inference"
            receipt["model"] = {"id": "nvidia/Nemotron-3-Diarization", "revision": MODEL_REVISION,
                                "sha256": MODEL_SHA256, "device": args.device}
            receipt["runtime"] = runtime
    except DiarizationUnavailable as exc:
        receipt = {"schema": SCHEMA, "status": "blocked" if args.required else "completed",
                   "reason": str(exc), "diarization_available": False, "review_required": True,
                   "segments": segments}
    except (OSError, ValueError, TypeError, OverflowError, EOFError, wave.Error):
        receipt = {"schema": SCHEMA, "status": "failed", "reason": "invalid_input",
                   "review_required": True, "segments": []}
    receipt["elapsed_s"] = round(time.monotonic() - started, 3)
    if args.speaker_srt and receipt["status"] == "completed":
        args.speaker_srt.parent.mkdir(parents=True, exist_ok=True)
        with args.speaker_srt.open("x", encoding="utf-8") as f:
            f.write(render_srt(receipt["segments"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(receipt, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps({k: receipt[k] for k in ("status", "reason", "elapsed_s")}))
    return {"completed": 0, "blocked": 3, "failed": 2}[receipt["status"]]


def render_srt(segments):
    def clock(value):
        ms = round(value * 1000)
        hours, ms = divmod(ms, 3600000)
        minutes, ms = divmod(ms, 60000)
        seconds, ms = divmod(ms, 1000)
        return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"
    blocks = []
    for i, s in enumerate(segments, 1):
        evidence = s.get("diarization", {})
        label = evidence.get("speaker_id") or evidence.get("status")
        text = (f"[{label}] " if label else "") + s["text"]
        blocks.append(f"{i}\n{clock(s['start_s'])} --> {clock(s['end_s'])}\n{text}\n")
    return "\n".join(blocks)


if __name__ == "__main__":
    raise SystemExit(main())
