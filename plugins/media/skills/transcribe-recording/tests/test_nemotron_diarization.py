"""Speaker evidence must preserve ASR words, timelines and independently verified names."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nemotron_diarization as nd  # noqa: E402


def rttm(*turns):
    return "\n".join(f"SPEAKER audio 1 {a} {b-a} <NA> <NA> {s} <NA> <NA>" for a, b, s in turns)


def segment(a=0, b=2, text="原始逐字稿。", **extra):
    return dict(start_s=a, end_s=b, text=text, **extra)


def fake_runtime(tmp_path, version=None):
    """A stand-in executable that answers --version and writes one RTTM turn."""
    binary = tmp_path / "bin" / "nemo-speech"
    binary.parent.mkdir(exist_ok=True)
    binary.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = --version ]; then echo "{version or nd.RUNTIME_VERSION}"; exit 0; fi\n'
        'while [ "$#" -gt 0 ]; do [ "$1" = --output ] && out="$2"; shift; done\n'
        'echo "SPEAKER audio 1 0 2 <NA> <NA> a <NA> <NA>" > "$out"\n')
    binary.chmod(0o755)
    return binary


def native_inputs(tmp_path, monkeypatch):
    import wave
    model, audio, source = tmp_path / "model.gguf", tmp_path / "audio.wav", tmp_path / "asr.json"
    model.write_bytes(b"test")
    monkeypatch.setattr(nd, "MODEL_SHA256", nd.hashlib.sha256(b"test").hexdigest())
    with wave.open(str(audio), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(b"\0\0" * 32000)
    source.write_text(json.dumps([segment()]))
    return model, audio, source


def test_one_speaker_keeps_text_and_verified_meet_identity():
    segs = [segment(speaker="Verified attendee", speaker_status="matched", abs_start=900)]
    before = copy.deepcopy(segs)
    out = nd.apply_turns(segs, rttm((0, 2, "voice-A")))
    assert segs == before
    assert {k: v for k, v in out["segments"][0].items() if k != "diarization"} == segs[0]
    assert out["segments"][0]["diarization"]["speaker_id"] == "speaker_1"
    assert out["segments"][0]["diarization"]["identity_verified"] is False
    assert out["model"] is None  # supplied turns are not claimed as real inference


@pytest.mark.parametrize("turns,status", [
    ([(0, 2, "a"), (1, 2, "b")], "overlap"),
    ([(0, 1, "a"), (1, 2, "b")], "mixed"),
    ([(0, .5, "a")], "low_coverage"),
    ([(2, 3, "a")], "unmatched"),
])
def test_ambiguous_or_missing_audio_does_not_guess_a_speaker(turns, status):
    out = nd.apply_turns([segment()], rttm(*turns))
    evidence = out["segments"][0]["diarization"]
    assert evidence["status"] == status and evidence["speaker_id"] is None
    assert out["review_required"] is True


def test_duplicate_spans_do_not_inflate_coverage_or_create_overlap():
    out = nd.apply_turns([segment()], rttm((0, 1, "a"), (.5, 2, "a")))
    assert out["segments"][0]["diarization"]["coverage"] == 1
    assert out["segments"][0]["diarization"]["overlap_s"] == 0


@pytest.mark.parametrize("raw", ["bad data", rttm((float('nan'), 2, "a")),
                               rttm((1, 0, "a")), rttm((-1, 1, "a"))])
def test_malformed_turns_are_refused(raw):
    with pytest.raises(nd.DiarizationUnavailable):
        nd.read_rttm(raw)


def test_multiple_recordings_cannot_be_accidentally_merged():
    with pytest.raises(nd.DiarizationUnavailable, match="multiple_recordings"):
        nd.read_rttm(rttm((0, 1, "a")) + "\n" + rttm((1, 2, "b")).replace(" audio ", " other "))


def test_speaker_limit_checks_roster_size_and_observed_tracks():
    with pytest.raises(nd.DiarizationUnavailable, match="speaker_limit"):
        nd.apply_turns([segment()], rttm((0, 2, "a")), expected_speakers=9)
    with pytest.raises(nd.DiarizationUnavailable, match="speaker_limit"):
        nd.apply_turns([segment()], rttm(*[(i, i + 1, str(i)) for i in range(9)]))


def test_speaker_labels_follow_arrival_not_backend_lexical_order():
    turns = nd.read_rttm(rttm((2, 3, "a"), (0, 1, "z")))
    assert [t["speaker_id"] for t in turns] == ["speaker_2", "speaker_1"]


@pytest.mark.parametrize("format", ["srt", "whisper-json", "breeze-json"])
def test_both_skill_input_formats_align_identically(tmp_path, format):
    path = tmp_path / ("asr.srt" if format == "srt" else "asr.json")
    if format == "srt":
        path.write_text("1\n00:00:00,000 --> 00:00:02,000\n原始逐字稿。\n", encoding="utf-8")
    elif format == "whisper-json":
        path.write_text(json.dumps({"segments": [{"start": 0, "end": 2, "text": "原始逐字稿。"}]}))
    else:
        path.write_text(json.dumps([segment()]))
    out = nd.apply_turns(nd.read_segments(path), rttm((0, 2, "a")))
    assert out["segments"][0]["text"] == "原始逐字稿。"
    assert out["segments"][0]["diarization"]["status"] == "matched"


@pytest.mark.parametrize("required,exit_code,status", [(False, 0, "completed"), (True, 3, "blocked")])
def test_cli_missing_provider_has_explicit_fallback_or_required_block(tmp_path, required, exit_code, status):
    source, turns, output = [tmp_path / x for x in ("asr.json", "turns.rttm", "receipt.json")]
    source.write_text(json.dumps([segment()]))
    turns.write_text("")
    args = ["--transcript", str(source), "--rttm", str(turns), "--output", str(output)]
    if required:
        args.append("--required")
    assert nd.main(args) == exit_code
    out = json.loads(output.read_text())
    assert out["status"] == status and out["reason"] == "no_speech_detected"
    assert out["segments"] == [segment()] and out["diarization_available"] is False


def test_bad_asr_input_is_a_failure_even_in_optional_mode(tmp_path):
    source, turns, output = [tmp_path / x for x in ("asr.json", "turns.rttm", "receipt.json")]
    source.write_text(json.dumps([segment(2, 1)]))
    turns.write_text(rttm((0, 2, "a")))
    assert nd.main(["--transcript", str(source), "--rttm", str(turns), "--output", str(output)]) == 2
    assert json.loads(output.read_text())["status"] == "failed"


def test_pinned_model_rejects_other_weights_before_execution(tmp_path):
    model, audio = tmp_path / "model.gguf", tmp_path / "audio.wav"
    model.write_bytes(b"not-the-model")
    audio.write_bytes(b"not-audio")
    with pytest.raises(nd.DiarizationUnavailable, match="model_checksum_mismatch"):
        nd.run_native(audio, model, nd.MODEL_SHA256, "must-not-run", 1)


def test_native_timeout_cancels_subprocess_and_becomes_concrete_reason(tmp_path, monkeypatch):
    import wave
    model, audio = tmp_path / "model.gguf", tmp_path / "audio.wav"
    model.write_bytes(b"test")
    monkeypatch.setattr(nd, "MODEL_SHA256", nd.hashlib.sha256(b"test").hexdigest())
    with wave.open(str(audio), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(b"\0\0" * 16000)
    binary = fake_runtime(tmp_path)
    def timeout(cmd, **kwargs):
        if cmd[1:] == ["--version"]:
            return subprocess.CompletedProcess(cmd, 0, nd.RUNTIME_VERSION + "\n", "")
        assert "v3-offline" in cmd and "--model" in cmd and "cpu" in cmd
        assert kwargs["timeout"] == 1
        raise subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(nd.subprocess, "run", timeout)
    with pytest.raises(nd.DiarizationUnavailable, match="runtime_timeout"):
        nd.run_native(audio, model, nd.MODEL_SHA256, str(binary), 1)


def test_cli_never_overwrites_transcript(tmp_path):
    source = tmp_path / "asr.json"
    source.write_text(json.dumps([segment()]))
    before = source.read_bytes()
    with pytest.raises(SystemExit):
        nd.main(["--transcript", str(source), "--rttm", "unused", "--output", str(source)])
    assert source.read_bytes() == before


def test_video_cli_writes_labelled_srt_and_structured_receipt(tmp_path):
    source, turns, output, srt = [tmp_path / x for x in ("asr.json", "turns.rttm", "receipt.json", "speakers.srt")]
    source.write_text(json.dumps([segment()]))
    turns.write_text(rttm((0, 2, "a")))
    assert nd.main(["--transcript", str(source), "--rttm", str(turns), "--output", str(output),
                    "--speaker-srt", str(srt)]) == 0
    assert "[speaker_1] 原始逐字稿。" in srt.read_text()
    assert "00:00:00,000 --> 00:00:02,000" in srt.read_text()
    assert json.loads(output.read_text())["segments"][0]["text"] == segment()["text"]


@pytest.mark.parametrize("required,code,status", [(False, 0, "completed"), (True, 3, "blocked")])
def test_missing_rttm_is_provider_unavailability_and_preserves_asr(tmp_path, required, code, status):
    source, output = tmp_path / "asr.json", tmp_path / "receipt.json"
    source.write_text(json.dumps([segment()]))
    args = ["--transcript", str(source), "--rttm", str(tmp_path / "missing.rttm"), "--output", str(output)]
    if required:
        args.append("--required")
    assert nd.main(args) == code
    d = json.loads(output.read_text())
    assert d["status"] == status and d["reason"] == "rttm_unavailable"
    assert d["segments"] == [segment()]


def test_native_permission_failure_has_provider_reason(tmp_path, monkeypatch):
    import wave
    model, audio = tmp_path / "model.gguf", tmp_path / "audio.wav"
    model.write_bytes(b"test")
    monkeypatch.setattr(nd, "MODEL_SHA256", nd.hashlib.sha256(b"test").hexdigest())
    with wave.open(str(audio), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(b"\0\0" * 16000)
    binary = fake_runtime(tmp_path)
    def denied(cmd, **kwargs):
        raise PermissionError("test executable denied")
    monkeypatch.setattr(nd.subprocess, "run", denied)
    with pytest.raises(nd.DiarizationUnavailable, match="runtime_unavailable"):
        nd.run_native(audio, model, nd.MODEL_SHA256, str(binary), 1)


@pytest.mark.parametrize("required,code", [(False, 0), (True, 3)])
def test_undecodable_rttm_keeps_valid_asr(tmp_path, required, code):
    source, turns, output = [tmp_path / x for x in ("asr.json", "turns.rttm", "receipt.json")]
    source.write_text(json.dumps([segment()]))
    turns.write_bytes(b"\xff\xfe")
    args = ["--transcript", str(source), "--rttm", str(turns), "--output", str(output)]
    if required:
        args.append("--required")
    assert nd.main(args) == code
    d = json.loads(output.read_text())
    assert d["reason"] == "rttm_unavailable" and d["segments"] == [segment()]


def run_cli(tmp_path, model, audio, source, binary, *extra):
    output = tmp_path / "receipt.json"
    code = nd.main(["--audio", str(audio), "--transcript", str(source), "--model", str(model),
                    "--model-sha256", nd.MODEL_SHA256, "--binary", str(binary),
                    "--output", str(output), "--required", *extra])
    return code, json.loads(output.read_text())


def test_native_receipt_records_the_verified_runtime(tmp_path, monkeypatch):
    model, audio, source = native_inputs(tmp_path, monkeypatch)
    binary = fake_runtime(tmp_path)
    digest = nd.file_sha256(binary)
    code, out = run_cli(tmp_path, model, audio, source, binary, "--binary-sha256", digest)
    assert code == 0 and out["turns_source"] == "native_inference"
    assert out["runtime"] == {"version": nd.RUNTIME_VERSION, "path": str(binary.resolve()),
                              "sha256": digest, "sha256_verified": True}


def test_unpinned_runtime_is_recorded_as_unverified(tmp_path, monkeypatch):
    model, audio, source = native_inputs(tmp_path, monkeypatch)
    code, out = run_cli(tmp_path, model, audio, source, fake_runtime(tmp_path))
    assert code == 0 and out["runtime"]["sha256_verified"] is False


def test_runtime_reporting_another_version_never_runs_inference(tmp_path, monkeypatch):
    model, audio, source = native_inputs(tmp_path, monkeypatch)
    code, out = run_cli(tmp_path, model, audio, source, fake_runtime(tmp_path, "other-tool 9.9"))
    assert (code, out["status"], out["reason"]) == (3, "blocked", "unsupported_runtime_version")
    assert "turns" not in out and "runtime" not in out


def test_runtime_other_than_the_pinned_digest_is_never_executed(tmp_path, monkeypatch):
    model, audio, source = native_inputs(tmp_path, monkeypatch)
    binary = fake_runtime(tmp_path)
    def must_not_run(cmd, **kwargs):
        raise AssertionError("a runtime with the wrong digest was executed")
    monkeypatch.setattr(nd.subprocess, "run", must_not_run)
    code, out = run_cli(tmp_path, model, audio, source, binary, "--binary-sha256", "0" * 64)
    assert (code, out["reason"]) == (3, "runtime_checksum_mismatch")


def test_missing_runtime_is_runtime_missing(tmp_path, monkeypatch):
    model, audio, source = native_inputs(tmp_path, monkeypatch)
    code, out = run_cli(tmp_path, model, audio, source, tmp_path / "absent" / "nemo-speech")
    assert (code, out["reason"]) == (3, "runtime_missing")


def test_runtime_replaced_during_inference_is_rejected(tmp_path, monkeypatch):
    model, audio, source = native_inputs(tmp_path, monkeypatch)
    binary = fake_runtime(tmp_path)
    real_run = subprocess.run
    def swap_after(cmd, **kwargs):
        result = real_run(cmd, **kwargs)
        if "diarize" in cmd:
            binary.write_text(binary.read_text() + "# replaced\n")
        return result
    monkeypatch.setattr(nd.subprocess, "run", swap_after)
    code, out = run_cli(tmp_path, model, audio, source, binary)
    assert (code, out["reason"]) == (3, "runtime_changed_during_inference")


def test_overflowing_timestamp_is_a_structured_failure(tmp_path):
    source, turns, output = [tmp_path / x for x in ("asr.json", "turns.rttm", "receipt.json")]
    source.write_text('[{"start_s": 0, "end_s": 1' + "0" * 400 + ', "text": "x"}]')
    turns.write_text(rttm((0, 2, "a")))
    assert nd.main(["--transcript", str(source), "--rttm", str(turns), "--output", str(output)]) == 2
    out = json.loads(output.read_text())
    assert (out["status"], out["reason"]) == ("failed", "invalid_input")
