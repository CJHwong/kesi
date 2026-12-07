# Diarization runtime: what must exist, and what you never install silently

`pipeline.py diarize` calls `scripts/nemotron_diarization.py`, which ships with this
skill. Two artifacts must exist before inference:

| Artifact | Default location | Check |
|---|---|---|
| Helper script | `MEETING_MINUTES_DIARIZER`, else this skill's `scripts/nemotron_diarization.py` | the file must exist |
| Runtime record | `NEMOTRON_RUNTIME`, else `~/.cache/nemotron-diarization/runtime.json` | must hold `binary`, `model`, and their digests; both files must exist |

Set `MEETING_MINUTES_DIARIZER` only to test another copy of the helper. A record whose
`binary` or `model` file is missing, or that carries no digests, is a blocked run, not a
run with weaker evidence.

The record is produced by the setup in `nemotron-setup.md`, which pins:

- model `nvidia/Nemotron-3-Diarization`, revision `f667ed73aee57d40cc39428eb768b4fd87a0a29e`,
  artifact `Nemotron-3-Diarization.q8_0.gguf`, 107,012,128 bytes,
  SHA-256 `08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1`;
- runtime `nemo-speech` 0.2.0 (`macos-aarch64-metal`, `macos-x86_64-cpu`,
  `linux-x86_64-cpu`, `linux-aarch64-cpu` archives from the official GitHub release).

The helper re-runs `--version`, checks the digest before and after inference, and records
the result in the receipt. A receipt with `sha256_verified: false` is not evidence.

A completed receipt also carries `review_required: true`. That means the acoustic
attribution has not been checked by a person and must not be published as facts about who
said what. Keep cluster-derived names out of the minutes until someone with the meeting in
their head confirms a voice-to-person mapping. A name the room speaks is a different kind of
evidence and `attribution.md` governs it.

A blocked receipt carries only `schema`, `status`, `reason`, `diarization_available`,
`review_required`, the untouched `segments`, and `elapsed_s`. It has no `turns`, no `model`,
and no `runtime`: nothing ran, so there is nothing to attest.

## Provisioning is the user's decision

A missing model or binary is a blocked run with a one-line reason. Do not run the plugin's
setup block on your own initiative: it is a ~107 MB model download plus a runtime archive,
and the user may prefer to point this skill at an installation they already have. Ask once,
with three choices:

> Diarization is not available on this machine. Which do you want?
> 1. Point me at an existing runtime record (a `runtime.json` and its model).
> 2. Provision Nemotron now: a 107 MB model plus the nemo-speech 0.2.0 runtime, with digest
>    verification, written to `~/.cache/nemotron-diarization/runtime.json`.
> 3. Proceed transcript-only, with no speaker evidence, and say so in `evidence.md`.

When the user approves, run the setup block in `nemotron-setup.md` as written there, then
re-run `diarize`.
That block removes its own temp directory with `rm -rf`; on a machine where that is
blocked, delete the temp directory afterwards with plain `rm` instead.

## Cost and limits worth knowing

- One 64-minute recording took 56 s of inference on an M1 Pro with `--device cpu`; a
  2-minute smoke test took 23 s, most of it model load. Do not chunk long audio to "save
  time": the stateful long-audio preset handles it, and chunking breaks speaker continuity.
- The model has eight speaker tracks. Passing `--expected-speakers` above eight blocks the
  run. Calendar invitees are not a speaking-attendee count.
- `--required` makes an unavailable provider a hard block instead of a silent transcript.
  Keep it. A run that quietly drops speaker evidence is how minutes end up attributing
  statements to the wrong person.
- The device was validated on CPU. Other devices need their own validation before you
  trust a receipt.
