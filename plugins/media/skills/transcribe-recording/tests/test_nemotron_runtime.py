"""Fictional release evidence must survive fresh callers without trusting local files."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nemotron_runtime as runtime  # noqa: E402


@pytest.fixture
def installation(tmp_path, monkeypatch):
    """No real model, runtime, user configuration, or network is involved."""
    binary = tmp_path / 'bin/nemo-speech'
    binary.parent.mkdir()
    binary.write_bytes(b'fictional native runtime, not executable')
    binary.chmod(0o755)
    model = tmp_path / 'model.gguf'
    model.write_bytes(b'fictional pinned model')
    monkeypatch.setattr(runtime.provider, 'MODEL_SHA256', runtime.provider.file_sha256(model))
    commands = []

    def version(command, **kwargs):
        commands.append(command)
        assert command == [str(binary), '--version']
        return subprocess.CompletedProcess(command, 0, runtime.provider.RUNTIME_VERSION + '\n', '')

    monkeypatch.setattr(runtime.provider.subprocess, 'run', version)
    config = tmp_path / 'shared/runtime.json'
    monkeypatch.setattr(runtime, 'default_config', lambda: config)
    return dict(binary=binary, model=model, output=config, commands=commands)


def release_evidence(tmp_path, *, payload=b'fictional native runtime, not executable',
                     member=None, duplicate=False, symlink=False):
    archive = tmp_path / 'nemo-speech-0.2.0-linux-x86_64-cpu.tar.gz'
    name = member or archive.name.removesuffix('.tar.gz') + '/bin/nemo-speech'
    with tarfile.open(archive, 'w:gz') as stream:
        for _ in range(2 if duplicate else 1):
            info = tarfile.TarInfo(name)
            if symlink:
                info.type = tarfile.SYMTYPE
                info.linkname = 'another-binary'
                stream.addfile(info)
            else:
                info.size = len(payload)
                stream.addfile(info, io.BytesIO(payload))
    checksum = archive.with_name(archive.name + '.sha256')
    checksum.write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + '  ' + archive.name + '\n')
    return dict(archive=archive, checksum=checksum)


def record(installation, evidence):
    return runtime.record_release(**evidence, **{k: installation[k] for k in ('binary', 'model', 'output')})


def test_record_reuses_verified_inputs_without_shell_exports(tmp_path, installation):
    data = record(installation, release_evidence(tmp_path))
    assert data == runtime.read_config(installation['output'])
    assert runtime.resolve() == (str(installation['binary']), data['binary_sha256'], str(installation['model']))
    assert runtime.verify(runtime.read_config(installation['output']))['sha256_verified'] is True
    assert set(data) == {'schema', 'runtime_version', 'binary', 'binary_sha256', 'model',
                         'model_sha256', 'release_asset', 'release_archive_sha256'}


def test_saved_record_can_be_checked_in_fresh_process(tmp_path, installation):
    record(installation, release_evidence(tmp_path))
    # Deliberately use a fresh process: only fixture paths and pins are supplied,
    # with the external runtime's version call stubbed before reading the record.
    program = '''
import json, subprocess, sys
sys.path.insert(0, sys.argv[1])
import nemotron_runtime as runtime
runtime.provider.MODEL_SHA256 = sys.argv[3]
runtime.provider.subprocess.run = lambda command, **kwargs: subprocess.CompletedProcess(
    command, 0, runtime.provider.RUNTIME_VERSION + '\\n', '')
raise SystemExit(runtime.main(['check', '--config', sys.argv[2]]))
'''
    # subprocess.run is patched by the fixture; use Popen for this isolated caller.
    process = subprocess.Popen([sys.executable, '-c', program, str(Path(runtime.__file__).parent),
                                str(installation['output']), runtime.provider.MODEL_SHA256],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    stdout, stderr = process.communicate(timeout=30)
    assert process.returncode == 0, stderr
    assert json.loads(stdout)['reason'] == 'runtime_config_verified'


def test_explicit_complete_inputs_do_not_read_default_record(installation):
    installation['output'].parent.mkdir()
    installation['output'].write_text('invalid saved record')
    assert runtime.resolve(binary=str(installation['binary']), binary_sha256='a' * 64,
                           model=str(installation['model'])) == (
                               str(installation['binary']), 'a' * 64, str(installation['model']))


@pytest.mark.parametrize('saved_record', ['missing', 'malformed'])
def test_check_cli_accepts_verified_explicit_inputs_without_saved_record(installation, saved_record, capsys):
    if saved_record == 'malformed':
        installation['output'].parent.mkdir()
        installation['output'].write_text('invalid saved record')
    assert runtime.main(['check', '--binary', str(installation['binary']),
                         '--binary-sha256', runtime.provider.file_sha256(installation['binary']),
                         '--model', str(installation['model'])]) == 0
    assert json.loads(capsys.readouterr().out)['reason'] == 'runtime_config_verified'
    assert len(installation['commands']) == 1
    if saved_record == 'missing':
        assert not installation['output'].exists()
    else:
        assert installation['output'].read_text() == 'invalid saved record'


def test_missing_record_blocks_without_executing_runtime(installation):
    with pytest.raises(runtime.RuntimeBlocked, match='runtime_checksum_required'):
        runtime.resolve()
    assert installation['commands'] == []


@pytest.mark.parametrize('field,value', [
    ('schema', 'other/v1'), ('runtime_version', 'nemo-speech 9.9'),
    ('binary_sha256', 'not-a-digest'), ('model_sha256', '0' * 64),
    ('binary', 'relative/bin/nemo-speech'), ('model', None),
    ('release_asset', 'arbitrary-archive.tar.gz'), ('release_archive_sha256', None),
])
def test_invalid_saved_record_blocks(tmp_path, installation, field, value):
    data = record(installation, release_evidence(tmp_path))
    installation['output'].write_text(json.dumps(dict(data, **{field: value})))
    installation['commands'].clear()
    with pytest.raises(runtime.RuntimeBlocked, match='runtime_config_invalid'):
        runtime.resolve()
    assert installation['commands'] == []


@pytest.mark.parametrize('payload', ['{', '[]', 'null'])
def test_malformed_record_is_a_structured_cli_block(installation, payload, capsys):
    installation['output'].parent.mkdir()
    installation['output'].write_text(payload)
    assert runtime.main(['check', '--config', str(installation['output'])]) == 3
    assert json.loads(capsys.readouterr().out)['reason'] == 'runtime_config_invalid'
    assert installation['commands'] == []


@pytest.mark.parametrize('field', ['binary', 'model'])
def test_partial_explicit_paths_cannot_conflict_with_record(tmp_path, installation, field):
    record(installation, release_evidence(tmp_path))
    with pytest.raises(runtime.RuntimeBlocked, match='runtime_config_conflict'):
        runtime.resolve(**{field: str(tmp_path / 'other')})
    assert runtime.resolve(**{field: str(installation[field])})[0] == str(installation['binary'])


@pytest.mark.parametrize('field', ['binary', 'model'])
def test_symlink_loop_in_explicit_path_is_a_structured_block(tmp_path, installation, field, monkeypatch):
    record(installation, release_evidence(tmp_path))
    real_resolve = runtime.Path.resolve
    loop = tmp_path / 'loop'

    def resolve(self, *args, **kwargs):
        if self == loop:
            raise RuntimeError(f'Symlink loop from {self!r}')
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(runtime.Path, 'resolve', resolve)
    with pytest.raises(runtime.RuntimeBlocked, match='runtime_config_conflict'):
        runtime.resolve(**{field: str(loop)})


def test_symlink_loop_while_recording_is_a_structured_block(tmp_path, installation, monkeypatch):
    evidence = release_evidence(tmp_path)
    real_resolve = runtime.Path.resolve

    def resolve(self, *args, **kwargs):
        if self == installation['binary']:
            raise RuntimeError(f'Symlink loop from {self!r}')
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(runtime.Path, 'resolve', resolve)
    with pytest.raises(runtime.RuntimeBlocked, match='absolute_runtime_paths_required'):
        record(installation, evidence)
    assert not installation['output'].exists()


def test_changed_binary_is_rejected_before_even_version_command(tmp_path, installation):
    record(installation, release_evidence(tmp_path))
    installation['commands'].clear()
    installation['binary'].write_bytes(b'replaced runtime')
    with pytest.raises(runtime.provider.DiarizationUnavailable, match='runtime_checksum_mismatch'):
        runtime.verify(runtime.read_config(installation['output']))
    assert installation['commands'] == []


def test_changed_model_remains_blocked(tmp_path, installation):
    record(installation, release_evidence(tmp_path))
    installation['model'].write_bytes(b'replaced model')
    with pytest.raises(runtime.RuntimeBlocked, match='model_checksum_mismatch'):
        runtime.verify(runtime.read_config(installation['output']))


def test_archive_must_match_adjacent_checksum_before_runtime_execution(tmp_path, installation):
    evidence = release_evidence(tmp_path)
    evidence['archive'].write_bytes(evidence['archive'].read_bytes() + b'changed')
    with pytest.raises(runtime.RuntimeBlocked, match='release_checksum_mismatch'):
        record(installation, evidence)
    assert installation['commands'] == []
    assert not installation['output'].exists()


def test_truncated_gzip_produces_blocked_cli_receipt(tmp_path, installation, capsys):
    evidence = release_evidence(tmp_path, payload=b'x' * 100000)
    evidence['archive'].write_bytes(evidence['archive'].read_bytes()[:100])
    evidence['checksum'].write_text(runtime.provider.file_sha256(evidence['archive']) +
                                    '  ' + evidence['archive'].name + '\n')
    args = ['record-release']
    for key, value in {**evidence, **{k: installation[k] for k in ('binary', 'model', 'output')}}.items():
        args.extend(['--' + key, str(value)])
    assert runtime.main(args) == 3
    receipt = json.loads(capsys.readouterr().out)
    assert (receipt['status'], receipt['reason']) == ('blocked', 'runtime_config_unavailable')
    assert 'Compressed file ended' in receipt['detail']
    assert installation['commands'] == []
    assert not installation['output'].exists()


@pytest.mark.parametrize('checksum', ['bad', '0' * 64 + '  different.tar.gz',
                                      '0' * 64 + '  ../nemo-speech.tar.gz',
                                      '0' * 64 + '  archive\n' + '0' * 64 + '  archive'])
def test_invalid_checksum_evidence_is_rejected(tmp_path, installation, checksum):
    evidence = release_evidence(tmp_path)
    evidence['checksum'].write_text(checksum)
    with pytest.raises(runtime.RuntimeBlocked, match='release_checksum_invalid'):
        record(installation, evidence)
    assert installation['commands'] == []


@pytest.mark.parametrize('options', [{'member': 'other/bin/nemo-speech'}, {'duplicate': True},
                                    {'symlink': True}, {'payload': b''}])
def test_invalid_archive_binary_members_are_rejected(tmp_path, installation, options):
    with pytest.raises(runtime.RuntimeBlocked, match='release_binary_invalid'):
        record(installation, release_evidence(tmp_path, **options))
    assert installation['commands'] == []
    assert not installation['output'].exists()


def test_arbitrary_existing_binary_cannot_supply_its_own_pin(tmp_path, installation):
    with pytest.raises(runtime.provider.DiarizationUnavailable, match='runtime_checksum_mismatch'):
        record(installation, release_evidence(tmp_path, payload=b'actual release binary'))
    assert installation['commands'] == []
    assert not installation['output'].exists()


def test_record_is_idempotent_but_conflicting_prior_record_is_preserved(tmp_path, installation):
    evidence = release_evidence(tmp_path)
    data = record(installation, evidence)
    before = installation['output'].read_bytes()
    assert record(installation, evidence) == data
    assert installation['output'].read_bytes() == before
    other_model = tmp_path / 'another-model.gguf'
    other_model.write_bytes(installation['model'].read_bytes())
    with pytest.raises(runtime.RuntimeBlocked, match='runtime_config_conflict'):
        record(dict(installation, model=other_model), evidence)
    assert installation['output'].read_bytes() == before
    assert list(installation['output'].parent.glob('*.tmp')) == []
