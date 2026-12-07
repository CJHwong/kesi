#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Persist verified local runtime inputs; inference never provisions or repairs them."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tarfile

try:
    from . import nemotron_diarization as provider
except ImportError:
    import nemotron_diarization as provider

SCHEMA = 'nemotron-runtime/v1'
ASSET = re.compile(r'nemo-speech-0\.2\.0-(?:macos-(?:aarch64-metal|x86_64-cpu)|linux-(?:x86_64|aarch64)-cpu)\.tar\.gz')


class RuntimeBlocked(ValueError):
    pass


def default_config():
    return Path.home() / '.cache/nemotron-diarization/runtime.json'


def read_config(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if (not isinstance(data, dict) or data.get('schema') != SCHEMA or
                data.get('runtime_version') != provider.RUNTIME_VERSION or
                data.get('model_sha256') != provider.MODEL_SHA256 or
                not ASSET.fullmatch(str(data.get('release_asset', ''))) or
                not re.fullmatch(r'[0-9a-f]{64}', str(data.get('release_archive_sha256', ''))) or
                not re.fullmatch(r'[0-9a-f]{64}', str(data.get('binary_sha256', ''))) or
                not all(isinstance(data.get(k), str) and Path(data[k]).is_absolute()
                        for k in ('binary', 'model'))):
            raise ValueError('invalid record')
        return data
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeBlocked('runtime_config_invalid') from exc


def resolved(value, reason):
    """Resolve a path, mapping a symlink loop (RuntimeError on 3.12) to a structured block."""
    try:
        return str(Path(value).resolve())
    except (OSError, RuntimeError) as exc:
        raise RuntimeBlocked(reason) from exc


def resolve(*, binary=None, binary_sha256=None, model=None, config=None):
    """Explicit digest keeps the legacy invocation; otherwise use one complete record."""
    if binary_sha256 is not None:
        return binary or 'nemo-speech', binary_sha256, model
    path = Path(config) if config is not None else default_config()
    if not path.exists():
        raise RuntimeBlocked('runtime_checksum_required')
    data = read_config(path)
    for key, value in (('binary', binary), ('model', model)):
        if value is not None and resolved(value, 'runtime_config_conflict') != data[key]:
            raise RuntimeBlocked('runtime_config_conflict')
    return data['binary'], data['binary_sha256'], data['model']


def verify(data):
    """Check the saved expected digest before executing even the version command."""
    runtime = provider.verify_runtime(data['binary'], data['binary_sha256'])
    if provider.file_sha256(data['model']) != provider.MODEL_SHA256:
        raise RuntimeBlocked('model_checksum_mismatch')
    return runtime


def record_release(*, archive, checksum, binary, model, output):
    """Register only a binary matching the operator-supplied official release archive.

    The caller obtains BOTH archive and adjacent checksum from the pinned official
    release. No download, extraction, installation or trust-on-first-use occurs here.
    """
    archive, checksum = Path(archive), Path(checksum)
    if not ASSET.fullmatch(archive.name):
        raise RuntimeBlocked('unsupported_release_asset')
    line = checksum.read_text(encoding='utf-8').strip()
    match = re.fullmatch(r'([0-9a-fA-F]{64})\s+\*?(.+)', line)
    if not match or match[2] != archive.name:
        raise RuntimeBlocked('release_checksum_invalid')
    archive_digest = provider.file_sha256(archive)
    if archive_digest != match[1].lower():
        raise RuntimeBlocked('release_checksum_mismatch')
    member_name = archive.name.removesuffix('.tar.gz') + '/bin/nemo-speech'
    with tarfile.open(archive, 'r:gz') as release:
        members = [m for m in release.getmembers() if m.name.removeprefix('./') == member_name]
        if len(members) != 1 or not members[0].isfile() or not 0 < members[0].size <= 128 * 1024 * 1024:
            raise RuntimeBlocked('release_binary_invalid')
        with release.extractfile(members[0]) as stream:
            expected = hashlib.file_digest(stream, 'sha256').hexdigest()
    binary, model = Path(binary), Path(model)
    if not binary.is_absolute() or not model.is_absolute():
        raise RuntimeBlocked('absolute_runtime_paths_required')
    data = dict(schema=SCHEMA, runtime_version=provider.RUNTIME_VERSION,
                binary=resolved(binary, 'absolute_runtime_paths_required'), binary_sha256=expected,
                model=resolved(model, 'absolute_runtime_paths_required'), model_sha256=provider.MODEL_SHA256,
                release_asset=archive.name, release_archive_sha256=archive_digest)
    verify(data)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation cannot replace an earlier trusted pin, even in a race.
    payload = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    if output.exists():
        if read_config(output) != data:
            raise RuntimeBlocked('runtime_config_conflict')
        return data
    temporary = output.with_name(output.name + f'.{os.getpid()}.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            stream.write(payload)
        os.link(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    record = commands.add_parser('record-release')
    for name in ('archive', 'checksum', 'binary', 'model'):
        record.add_argument('--' + name, type=Path, required=True)
    record.add_argument('--output', type=Path, default=default_config())
    check = commands.add_parser('check')
    check.add_argument('--config', type=Path, default=default_config())
    for name in ('binary', 'binary-sha256', 'model'):
        check.add_argument('--' + name)
    args = parser.parse_args(argv)
    try:
        if args.operation == 'record-release':
            record_release(archive=args.archive, checksum=args.checksum,
                           binary=args.binary, model=args.model, output=args.output)
            reason = 'runtime_config_recorded'
        else:
            binary, digest, model = resolve(binary=args.binary, binary_sha256=args.binary_sha256,
                                            model=args.model, config=args.config)
            if model is None:
                raise RuntimeBlocked('explicit_model_and_checksum_required')
            verify(dict(binary=binary, binary_sha256=digest, model=model))
            reason = 'runtime_config_verified'
        result = dict(schema=SCHEMA, status='completed', reason=reason)
    except (RuntimeBlocked, provider.DiarizationUnavailable) as exc:
        result = dict(schema=SCHEMA, status='blocked', reason=str(exc))
    except (OSError, ValueError, TypeError, EOFError, tarfile.TarError) as exc:
        result = dict(schema=SCHEMA, status='blocked', reason='runtime_config_unavailable', detail=str(exc))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'completed' else 3


if __name__ == '__main__':
    raise SystemExit(main())
