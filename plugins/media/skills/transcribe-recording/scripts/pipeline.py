#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Deterministic half of the recording-notes skill.

Subcommands: prep, asr, diarize, label, docx.

Everything here is mechanical: transcode, call the transcriber, call the diarizer,
join the two, count. Composition, attribution and judgement stay with the model that
reads the output.

Failures print one actionable line and a non-zero exit. This script installs nothing and
uploads nothing. Transcription runs through `scripts/transcribe.py`, which drives MLX Whisper
via uvx; ASR_CMD_TEMPLATE replaces that step entirely.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

EXIT_FAIL = 1
EXIT_BLOCKED = 3
EXIT_INVALID = 4

HELPER_DEFAULT = Path(__file__).resolve().parent / "nemotron_diarization.py"
RUNTIME_DEFAULT = os.path.expanduser("~/.cache/nemotron-diarization/runtime.json")


def die(message: str, code: int = EXIT_FAIL) -> "None":
    print(message, file=sys.stderr)
    raise SystemExit(code)


def run(cmd: list[str], what: str, timeout: int | None = None,
        allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    """Run a step. Returns the process when its exit code is in `allow`, dies otherwise."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        die(f"{what} timed out after {timeout}s", EXIT_FAIL)
    except FileNotFoundError:
        die(f"{what} cannot start: {cmd[0]} is not on PATH", EXIT_FAIL)
    if proc.returncode not in allow:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-6:]
        die(f"{what} failed (exit {proc.returncode}):\n" + "\n".join(tail), EXIT_FAIL)
    return proc


def load_json(path: Path, what: str) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        die(f"{what} not found at {path}", EXIT_INVALID)
    except json.JSONDecodeError as exc:
        die(f"{what} at {path} is not valid JSON: {exc}", EXIT_INVALID)


def find_helper() -> Path | None:
    """Return the diarization helper, or None. Never installs anything."""
    override = os.environ.get("MEETING_MINUTES_DIARIZER")
    path = Path(override).expanduser() if override else HELPER_DEFAULT
    return path if path.is_file() else None


def read_runtime(path: Path) -> tuple[dict | None, str | None]:
    """Return (record, problem). A malformed record is a problem, not a crash."""
    if not path.is_file():
        return None, f"runtime record missing at {path}"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"runtime record at {path} cannot be read: {exc}"
    missing = [k for k in ("model", "binary") if not record.get(k)]
    if missing:
        return None, f"runtime record at {path} lacks {', '.join(missing)}"
    if not Path(record["model"]).is_file():
        return None, f"model in the runtime record is missing: {record['model']}"
    if not Path(record["binary"]).is_file():
        return None, f"binary in the runtime record is missing: {record['binary']}"
    return record, None


def hms(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 3600}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def normalize_segments(segments: list[dict], duration: float) -> tuple[list[dict], int, int]:
    """Validate a transcript against its audio and make it loadable by the diarizer.

    Returns (segments, dropped, clamped). Raises ValueError with a sentence the caller can
    act on. Pure: no file access, so the rules are testable.

    `dropped` counts segments removed for being zero-length, wordless, or placed past the
    audio. MLX pads the tail with silence and emits exactly those, so dropping them is
    normal; a transcript that is *mostly* past the audio is a different file and raises.
    """
    if not isinstance(segments, list) or not segments:
        raise ValueError("a nonempty segment list is required")
    if not all(isinstance(seg.get("text"), str) for seg in segments):
        raise ValueError("every transcript segment must carry text")

    word = re.compile(r"[\w一-鿿]")
    kept: list[dict] = []
    for seg in segments:
        start, end = float(seg.get("start", 0)), float(seg.get("end", 0))
        if not word.search(seg["text"]):
            continue          # "..." or a music note on padded silence
        if end <= start:
            continue          # nothing to align
        if start >= duration:
            continue          # padding artefact past the file
        kept.append(seg)

    dropped = len(segments) - len(kept)
    if not kept:
        raise ValueError("no usable segment remains; the transcript is empty or unusable")
    if dropped > len(segments) / 2:
        raise ValueError(
            f"{dropped} of {len(segments)} segments fall outside the {duration:.1f}s audio; "
            "the transcript does not belong to this audio"
        )

    last_end = max(float(seg.get("end", 0)) for seg in kept)
    if last_end > duration * 1.5 + 30:
        raise ValueError(
            f"transcript ends at {last_end:.1f}s in a {duration:.1f}s file; "
            "far past the audio, so it is not this recording's transcript"
        )

    clamped = 0
    for seg in kept:
        if float(seg["end"]) > duration:
            seg["end"] = round(duration, 3)
            clamped += 1
    return kept, dropped, clamped


def cmd_prep(args: argparse.Namespace) -> None:
    source = Path(args.audio).expanduser().resolve()
    if not source.exists():
        die(f"recording not found: {source}", EXIT_INVALID)
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            die(f"{tool} is not on PATH; install it before transcribing", EXIT_FAIL)

    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    wav = work / "meeting.wav"

    run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(source),
         "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
        "audio conversion",
    )
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(source)],
        capture_output=True, text=True,
    )
    try:
        duration = float(probe.stdout.strip())
    except ValueError:
        die(f"could not read the duration of {source}", EXIT_INVALID)

    meta = {"source": str(source), "wav": str(wav), "duration_s": round(duration, 3)}
    (work / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))


def cmd_asr(args: argparse.Namespace) -> None:
    work = Path(args.workdir).expanduser().resolve()
    meta = load_json(work / "meta.json", "meta.json; run prep first")
    out = work / "asr.json"
    if out.exists():
        out.unlink()

    template = os.environ.get("ASR_CMD_TEMPLATE")
    if template:
        # {lang_opt} expands to "-l <lang>" or to nothing, so a CLI whose flag takes a value
        # never ends up with a dangling flag when the language is auto-detected.
        cmd = shlex.split(template.format(
            lang=args.lang or "",
            lang_opt=f"-l {args.lang}" if args.lang else "",
            out=str(out),
            wav=meta["wav"],
        ))
        cmd = [part for part in cmd if part]
    else:
        # The bundled transcriber. It runs MLX Whisper through uvx and prints one JSON line
        # of provenance on stdout.
        cmd = [sys.executable, str(Path(__file__).resolve().parent / "transcribe.py"),
               "--wav", meta["wav"], "--out", str(out)]
        if args.lang:
            cmd += ["--lang", args.lang]

    proc = run(cmd, "transcription")
    provenance = {"command": " ".join(cmd[:2] + [part for part in cmd[2:] if not part.startswith("-")])}
    for line in reversed((proc.stdout or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                provenance.update(json.loads(line))
                break
            except json.JSONDecodeError:
                continue
    meta["asr"] = provenance
    (work / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                    encoding="utf-8")

    payload = load_json(out, "transcript")
    meta_duration = float(meta["duration_s"])
    try:
        spaced, dropped, clamped = normalize_segments(payload.get("segments") or [], meta_duration)
    except (ValueError, TypeError, KeyError) as exc:
        die(str(exc), EXIT_INVALID)
    if dropped or clamped:
        out.write_text(json.dumps({"segments": spaced}, ensure_ascii=False, indent=2),
                       encoding="utf-8")

    print(json.dumps({"segments": len(spaced),
                      "last_end_s": round(max(float(s["end"]) for s in spaced), 2),
                      "dropped_zero_length": dropped, "clamped_to_audio": clamped}))


def cmd_diarize(args: argparse.Namespace) -> None:
    work = Path(args.workdir).expanduser().resolve()
    meta = load_json(work / "meta.json", "meta.json; run prep first")
    transcript = work / "asr.json"
    if not transcript.exists():
        die("asr.json is missing; run the asr step first", EXIT_INVALID)

    helper = find_helper()
    runtime_path = Path(os.environ.get("NEMOTRON_RUNTIME", RUNTIME_DEFAULT)).expanduser()
    runtime, runtime_problem = read_runtime(runtime_path)

    problems = []
    if helper is None:
        problems.append(
            "helper: nemotron_diarization.py not found next to pipeline.py, or at "
            "MEETING_MINUTES_DIARIZER. Reinstall this skill, or fix that path."
        )
    if runtime_problem:
        problems.append(f"runtime: {runtime_problem}")
    if problems:
        die(
            "diarization cannot start:\n- " + "\n- ".join(problems)
            + "\nProvisioning and installing are the user's decision. Offer three choices: "
            "point at an existing runtime, approve provisioning, or proceed transcript-only.",
            EXIT_BLOCKED,
        )

    out = work / "speakers.json"
    # The helper refuses to overwrite an existing receipt, so a retry after a blocked or
    # failed attempt would die in argparse. Clear our own output path first.
    out.unlink(missing_ok=True)
    cmd = ["uv", "run", "--script", str(helper), "--required"]
    if args.expected_speakers:
        cmd += ["--expected-speakers", str(args.expected_speakers)]
    cmd += [
        "--audio", meta["wav"],
        "--transcript", str(transcript),
        "--model", runtime["model"],
        "--binary", runtime["binary"],
        "--device", args.device,
        "--timeout-s", str(args.timeout),
        "--output", str(out),
    ]
    # An empty digest is not a pin: the helper treats any supplied value as an expected
    # digest, so pass each one only when the record actually carries it.
    if runtime.get("binary_sha256"):
        cmd += ["--binary-sha256", runtime["binary_sha256"]]
    if runtime.get("model_sha256"):
        cmd += ["--model-sha256", runtime["model_sha256"]]
    # The helper uses exit 3 for a blocked (required-but-unavailable) result and still
    # writes a receipt. Treat that as a blocked pipeline, not a crash: the receipt is the
    # only thing that explains why.
    # The helper signals an unavailable provider with exit 3, unusable input with exit 2,
    # and still writes a receipt in both cases. Read the receipt before deciding.
    code = run(cmd, "diarization", allow=(0, EXIT_FAIL, EXIT_BLOCKED)).returncode

    receipt = load_json(out, "diarization receipt")
    reported = {k: receipt.get(k) for k in ("status", "reason", "diarization_available")}
    if receipt.get("status") == "failed":
        die(
            "diarization rejected its input: " + json.dumps(reported, ensure_ascii=False)
            + f"\nThe receipt is at {out}. A transcript with unusable timing is the usual "
            "cause; fix the transcript rather than the model.",
            EXIT_INVALID,
        )
    if code == EXIT_BLOCKED or receipt.get("status") != "completed":
        die(
            "diarization blocked: " + json.dumps(reported, ensure_ascii=False)
            + f"\nThe receipt is at {out}. Run `label` to get a transcript with every "
            "segment marked as unattributed, and report the block instead of implying "
            "speakers were separated.",
            EXIT_BLOCKED,
        )
    if not receipt.get("diarization_available"):
        die(
            "diarization completed without speaker evidence "
            f"({receipt.get('reason')}); report that instead of implying speakers",
            EXIT_BLOCKED,
        )
    print(json.dumps({**reported, "speaker_count": receipt.get("speaker_count"),
                      "turns": len(receipt.get("turns") or [])}, ensure_ascii=False))


def cmd_label(args: argparse.Namespace) -> None:
    work = Path(args.workdir).expanduser().resolve()
    meta = load_json(work / "meta.json", "meta.json; run prep first")
    receipt = load_json(work / "speakers.json", "speakers.json; run diarize first")
    segments = receipt.get("segments") or []
    if not segments:
        die("the diarization receipt carries no segments", EXIT_INVALID)
    blocked = receipt.get("status") != "completed"
    blocked_reason = receipt.get("reason")

    lines: list[str] = []
    status_counts: dict[str, int] = {}
    coverages: list[float] = []
    overlaps: list[float] = []
    speaker_seconds: dict[str, float] = {}

    for seg in segments:
        start = float(seg.get("start_s", seg.get("start", 0.0)))
        diar = seg.get("diarization") or {}
        status = "blocked" if blocked and not diar else (diar.get("status") or "none")
        speaker = diar.get("speaker_id")
        label = speaker if speaker else f"?{status}"
        status_counts[status] = status_counts.get(status, 0) + 1
        if diar.get("coverage") is not None:
            coverages.append(float(diar["coverage"]))
        if diar.get("overlap_s"):
            overlaps.append(float(diar["overlap_s"]))
        lines.append(f"[{hms(start)}] {label}: {seg.get('text', '').strip()}")

    (work / "labeled.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    for turn in receipt.get("turns") or []:
        speaker = turn.get("speaker_id") or "unknown"
        speaker_seconds[speaker] = speaker_seconds.get(speaker, 0.0) + (
            float(turn.get("end_s", 0)) - float(turn.get("start_s", 0))
        )

    total = len(segments)
    matched = status_counts.get("matched", 0)
    turn_total = sum(speaker_seconds.values())
    audio_s = float(meta["duration_s"])
    lengths = sorted(
        float(seg.get("end_s", seg.get("end", 0))) - float(seg.get("start_s", seg.get("start", 0)))
        for seg in segments
    )
    median_len = lengths[len(lengths) // 2] if lengths else None
    stats = {
        "segments": total,
        "diarization_status": "blocked" if blocked else (receipt.get("status") or "unknown"),
        "diarization_reason": blocked_reason if blocked else receipt.get("reason"),
        "status_counts": status_counts,
        # A blocked run measured nothing, so a 0.0 here would read as "no overlap found".
        "matched_share": None if blocked else round(matched / total, 3),
        "coverage_mean": round(sum(coverages) / len(coverages), 3) if coverages else None,
        "coverage_min": round(min(coverages), 3) if coverages else None,
        "coverage_below_090": sum(1 for c in coverages if c < 0.9),
        # The size of the overlaps separates cross-talk from padded turn boundaries in one
        # glance: 0.03 to 0.4 s is padding, seconds are people talking over each other.
        "overlap_s": ({"count": len(overlaps), "max": round(max(overlaps), 3),
                       "median": round(sorted(overlaps)[len(overlaps) // 2], 3)}
                      if overlaps else None),
        "speaker_count": receipt.get("speaker_count"),
        "turn_seconds": {k: round(v) for k, v in sorted(speaker_seconds.items(), key=lambda kv: -kv[1])},
        "segment_seconds": {"median": round(median_len, 1) if median_len else None,
                            "max": round(lengths[-1], 1) if lengths else None},
        "turns_total_s": round(turn_total),
        "audio_s": round(audio_s),
        "overlap_ratio": round(turn_total / audio_s, 2) if (audio_s and turn_total) else None,
    }
    (work / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


def cmd_docx(args: argparse.Namespace) -> None:
    source = Path(args.markdown).expanduser().resolve()
    if not source.exists():
        die(f"markdown not found: {source}", EXIT_INVALID)
    if shutil.which("pandoc") is None:
        die("pandoc is not on PATH; it converts the minutes to .docx", EXIT_FAIL)

    target = source.with_suffix(".docx")
    cmd = ["pandoc", str(source), "-o", str(target)]
    if args.reference_doc:
        reference = Path(args.reference_doc).expanduser()
        if not reference.exists():
            die(f"reference docx not found: {reference}", EXIT_INVALID)
        cmd += ["--reference-doc", str(reference)]
    run(cmd, "markdown to docx")

    check = subprocess.run(["pandoc", str(target), "-t", "plain"], capture_output=True, text=True)
    body = check.stdout.strip()
    heading = next(
        (line.lstrip("# ").strip() for line in source.read_text(encoding="utf-8").splitlines()
         if line.strip() and not line.startswith(("-", "|", " "))),
        "",
    )
    flat = " ".join(body.split())
    heading_ok = bool(heading) and " ".join(heading.split()) in flat
    if check.returncode != 0 or len(body) < 100 or not heading_ok:
        die(
            f"{target} did not round-trip to readable text (exit {check.returncode}, "
            f"{len(body)} chars, heading found: {heading_ok}); treat the export as failed",
            EXIT_FAIL,
        )
    print(json.dumps({"docx": str(target), "chars": len(body), "heading": heading_ok}, ensure_ascii=False))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    prep = sub.add_parser("prep", help="convert the recording to 16 kHz mono PCM16")
    prep.add_argument("audio")
    prep.add_argument("workdir")
    prep.set_defaults(func=cmd_prep)

    asr = sub.add_parser("asr", help="transcribe with timestamps")
    asr.add_argument("workdir")
    asr.add_argument("--lang", default=None, help="ISO code, e.g. zh or en; omit to auto-detect")
    asr.set_defaults(func=cmd_asr)

    diar = sub.add_parser("diarize", help="attach acoustic speaker turns")
    diar.add_argument("workdir")
    diar.add_argument("--device", default="cpu", choices=("cpu", "auto", "metal", "cuda"))
    diar.add_argument("--timeout", type=int, default=3600)
    diar.add_argument("--expected-speakers", type=int, default=None)
    diar.set_defaults(func=cmd_diarize)

    label = sub.add_parser("label", help="join transcript and turns, write labeled.txt and stats.json")
    label.add_argument("workdir")
    label.set_defaults(func=cmd_label)

    docx = sub.add_parser("docx", help="convert the minutes markdown to docx and verify it")
    docx.add_argument("markdown")
    docx.add_argument(
        "--reference-doc",
        default=None,
        help="a prior .docx whose styles the minutes should inherit "
             "(use the committee's own minutes when they have one)",
    )
    docx.set_defaults(func=cmd_docx)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
