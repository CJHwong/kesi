# One-time local Nemotron setup

Read this when provisioning a missing runtime/model or explaining setup. Normal
transcription reuses installed files; it never invokes this download procedure.
Run setup only when the user requests provisioning. Reuse previously verified
`NEMOTRON_BINARY` and `NEMOTRON_MODEL` paths from the caller's configuration before
creating a new store. Do not relocate an existing cache into the task directory.
If these pins disagree with the provider, stop and report the mismatch.

This provider uses the native NeMo-Speech.cpp runtime, not the Python NeMo or
Transformers stack. It needs `uv` for the bundled Python driver; the one-time
Unix commands below need Bash, curl, tar and `shasum`. They require no GPU toolkit
for CPU execution. Compatible published Linux archives require glibc 2.31 or
newer. Keep the complete runtime tree, including its libraries and licenses.

## Fetch and verify

Run the following in one Bash session. Existing explicit paths take precedence.
For a new installation only, the default store is under the user's cache; an
explicit `NEMOTRON_STORE` must also be an absolute shared-cache location. Only
artifacts from processing a recording belong in the task directory.

The model is the 107,012,128-byte **Q8_0 GGUF**, not the `.nemo` checkpoint or an
ASR model. Its revision and SHA-256 are pinned below. Runtime downloads use the
official **v0.2.0** release and its adjacent checksum file. No floating installer,
`latest` release, short model alias or implicit model pull is used.

```bash
set -eu
export NEMOTRON_STORE="${NEMOTRON_STORE:-$HOME/.cache/nemotron-diarization}"
export NEMOTRON_MODEL="${NEMOTRON_MODEL:-$NEMOTRON_STORE/models/Nemotron-3-Diarization.q8_0.gguf}"
for NEMOTRON_PATH in "$NEMOTRON_STORE" "$NEMOTRON_MODEL"; do
  case "$NEMOTRON_PATH" in /*) ;; *) exit 2 ;; esac
done
mkdir -p "$NEMOTRON_STORE" "$(dirname "$NEMOTRON_MODEL")"
NEMOTRON_SETUP_TMP=$(mktemp -d "$NEMOTRON_STORE/.setup.XXXXXX")
trap 'rm -rf "$NEMOTRON_SETUP_TMP"' EXIT

if [ ! -e "$NEMOTRON_MODEL" ]; then
  curl --fail --location --silent --show-error \
    --proto '=https' --proto-redir '=https' \
    --connect-timeout 15 --max-time 900 \
    'https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/f667ed73aee57d40cc39428eb768b4fd87a0a29e/Nemotron-3-Diarization.q8_0.gguf' \
    --output "$NEMOTRON_SETUP_TMP/model.gguf"
  test "$(wc -c < "$NEMOTRON_SETUP_TMP/model.gguf" | tr -d '[:space:]')" = 107012128
  printf '%s  %s\n' \
    '08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1' \
    "$NEMOTRON_SETUP_TMP/model.gguf" | shasum -a 256 -c -
  mv -n "$NEMOTRON_SETUP_TMP/model.gguf" "$NEMOTRON_MODEL"
fi
test "$(wc -c < "$NEMOTRON_MODEL" | tr -d '[:space:]')" = 107012128
printf '%s  %s\n' \
  '08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1' \
  "$NEMOTRON_MODEL" | shasum -a 256 -c -

case "$(uname -s)/$(uname -m)" in
  Darwin/arm64) NEMOTRON_ASSET=nemo-speech-0.2.0-macos-aarch64-metal.tar.gz ;;
  Darwin/x86_64) NEMOTRON_ASSET=nemo-speech-0.2.0-macos-x86_64-cpu.tar.gz ;;
  Linux/x86_64) NEMOTRON_ASSET=nemo-speech-0.2.0-linux-x86_64-cpu.tar.gz ;;
  Linux/aarch64|Linux/arm64) NEMOTRON_ASSET=nemo-speech-0.2.0-linux-aarch64-cpu.tar.gz ;;
  *) printf '%s\n' 'No documented Unix release for this target.' >&2; exit 2 ;;
esac
NEMOTRON_RUNTIME_DIR="$NEMOTRON_STORE/${NEMOTRON_ASSET%.tar.gz}"
NEMOTRON_BINARY="${NEMOTRON_BINARY:-$NEMOTRON_RUNTIME_DIR/bin/nemo-speech}"
# Revalidate an existing installation too; never pin an arbitrary binary's own hash.
for NEMOTRON_FILE in "$NEMOTRON_ASSET" "$NEMOTRON_ASSET.sha256"; do
  curl --fail --location --silent --show-error \
    --proto '=https' --proto-redir '=https' \
    --connect-timeout 15 --max-time 900 \
    "https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v0.2.0/$NEMOTRON_FILE" \
    --output "$NEMOTRON_SETUP_TMP/$NEMOTRON_FILE"
done
(cd "$NEMOTRON_SETUP_TMP" && shasum -a 256 -c "$NEMOTRON_ASSET.sha256")
tar -xzf "$NEMOTRON_SETUP_TMP/$NEMOTRON_ASSET" -C "$NEMOTRON_SETUP_TMP"
if [ "$NEMOTRON_BINARY" = "$NEMOTRON_RUNTIME_DIR/bin/nemo-speech" ] && [ ! -e "$NEMOTRON_RUNTIME_DIR" ]; then
  mv -n "$NEMOTRON_SETUP_TMP/${NEMOTRON_ASSET%.tar.gz}" "$NEMOTRON_STORE/"
fi
case "$NEMOTRON_BINARY" in /*) ;; *) exit 2 ;; esac
# An explicit prior pin is never silently replaced.
if [ -n "${NEMOTRON_BINARY_SHA256:-}" ]; then
  printf '%s  %s\n' "$NEMOTRON_BINARY_SHA256" "$NEMOTRON_BINARY" | shasum -a 256 -c -
fi
# SKILL_DIR is the absolute directory that holds this skill's SKILL.md.
uv run --script "$SKILL_DIR/scripts/nemotron_runtime.py" record-release \
  --archive "$NEMOTRON_SETUP_TMP/$NEMOTRON_ASSET" \
  --checksum "$NEMOTRON_SETUP_TMP/$NEMOTRON_ASSET.sha256" \
  --binary "$NEMOTRON_BINARY" --model "$NEMOTRON_MODEL" \
  --output "$NEMOTRON_STORE/runtime.json"
uv run --script "$SKILL_DIR/scripts/nemotron_runtime.py" check \
  --config "$NEMOTRON_STORE/runtime.json"
```

`runtime.json` records absolute paths, the pinned model digest, runtime version,
release archive digest and the executable digest read from that verified archive.
The recorder compares the installed executable before running its version check.
It refuses a conflicting existing record rather than refreshing trust. A version reply is the executable's own claim;
the digest is what lets the required flow refuse a replaced or incompatible file.
Never recompute the digest to clear a mismatch: a mismatch means the file changed,
so reprovision from the release instead.

An existing mismatched or incomplete file stops setup; it is not overwritten or
silently downloaded again. A download/checksum/version failure stops before
inference. On HTTP 401/403 stop; do not change authentication or try another
account. A Windows installation needs the official versioned ZIP and matching
SHA-256 from the release page, followed by explicit absolute paths; the Unix
block is not a Windows recipe. For unsupported targets, use NVIDIA's source-build
guide at the same version and revalidate the runtime before use.

## Connect the installation to the skill

`pipeline.py diarize` reads the record at `~/.cache/nemotron-diarization/runtime.json`,
or the path in `NEMOTRON_RUNTIME`. A fresh process needs no shell exports.

For an older installation with no saved record, run the block above against the official
archive and its adjacent checksum; the existing model and runtime are reused. Do not
fabricate a record from a self-reported version or a newly calculated hash of the installed
file. A missing, corrupt or conflicting record blocks; inference never downloads, installs
or rewrites it.

Version and file checks verify provisioning, not acoustic inference. To check inference,
run `pipeline.py diarize` on a short local recording and require a receipt with
`status: completed` and `diarization_available: true`. Do not upload meeting audio.

Sources: [pinned model revision](https://huggingface.co/nvidia/Nemotron-3-Diarization/tree/f667ed73aee57d40cc39428eb768b4fd87a0a29e),
[runtime release and checksum assets](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.2.0),
[versioned installation guide](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.2.0/docs/install.md),
[source-build guide](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.2.0/docs/build.md).
