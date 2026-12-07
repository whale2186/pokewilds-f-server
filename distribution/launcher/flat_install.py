"""In-place updates for the classic Linux package layout."""
from dataclasses import dataclass
from filecmp import cmp
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory

if __package__:
    from .launcher_core import Installed, InstallError, Store, load_json, path_info, regular_file, validate_manifest, validate_path
else:
    from launcher_core import Installed, InstallError, Store, load_json, path_info, regular_file, validate_manifest, validate_path

MANIFEST = 'lib/.update-manifest.json'
PENDING = '.update-pending'
START_GUARD = b'''#!/usr/bin/env bash
_pw_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)" || exit 1
exec 9>>"$_pw_root/.game.lock" || exit 1
if ! flock -sn 9; then
  printf 'Close the updater before starting the game or server.\\n' >&2
  exit 1
fi
if [[ -e "$_pw_root/.update-pending" || -L "$_pw_root/.update-pending" ]]; then
  printf 'An update was interrupted. Run the updater to recover before starting.\\n' >&2
  exit 1
fi
if [[ -d "$_pw_root/runtime" && ! -e "$_pw_root/game_data" ]]; then
  export PW_RUNTIME="${PW_RUNTIME:-$_pw_root/runtime}"
else
  export PW_RUNTIME="${PW_RUNTIME:-$_pw_root/game_data}"
fi
unset _pw_root
'''


def validate_flat_payload(data):
    for path in data['files']:
        lower = path.casefold()
        head = lower.partition('/')[0]
        if (lower == MANIFEST or lower.startswith(MANIFEST + '/') or lower == 'lib'
                or head.startswith('.update-') or head in {'runtime', 'game_data', 'save_backups',
                      '.game.lock', 'pokewilds-client-updater', 'pokewilds-server-updater'}):
            raise InstallError(f'Update payload conflicts with updater state: {path}')
    return data


def existing_file(root, relative):
    try:
        return regular_file(root, relative)
    except FileNotFoundError:
        return None


@dataclass(frozen=True)
class FlatInstalled(Installed):
    def release_stream(self, relative):
        stream = super().release_stream(relative)
        if relative == self.launch and stream.read(len(START_GUARD)) != START_GUARD:
            stream.close()
            raise InstallError('The installed start script was modified.')
        return stream


def same_file(source, target):
    return (target is not None and stat.S_IMODE(source.stat().st_mode) == stat.S_IMODE(target.stat().st_mode)
            and cmp(source, target, shallow=False))


def replace_from_backup(source, destination, workspace):
    temporary = workspace / 'restore'
    shutil.copy2(source, temporary)
    os.replace(temporary, destination)


class FlatStore:
    def __init__(self, root, kind):
        self.saves = Store(root, 'linux-x64', portable_kind=kind)
        self.root, self.target = self.saves.root, self.saves.target
        self.kind = kind

    def current(self, kind, mode):
        if kind != self.kind or mode != 'single':
            raise InstallError('The updater modifies only its own installation.')
        manifest = existing_file(self.root, MANIFEST)
        if manifest is None:
            return None
        with manifest.open('rb') as stream:
            data = load_json(stream)
        version = data.get('version') if isinstance(data, dict) else None
        validate_flat_payload(validate_manifest(data, kind, self.target, version))
        runtime = self.root / 'game_data'
        legacy = self.root / 'runtime'
        if legacy.is_dir() and not os.path.lexists(runtime):
            runtime = legacy
        return FlatInstalled(self.root, runtime, data)

    def recover(self):
        pending = self.root / PENDING
        try:
            plan = regular_file(pending, 'plan.json')
        except FileNotFoundError:
            if os.path.lexists(pending):
                raise InstallError('Update recovery files are incomplete; do not launch this installation.')
            return False
        with plan.open('rb') as stream:
            changes = load_json(stream)
        if not isinstance(changes, dict) or any(type(value) is not bool for value in changes.values()):
            raise InstallError('Invalid recovery plan; do not launch this installation.')
        nodes = {}
        for relative in changes:
            validate_path(relative, nodes)
            if relative != MANIFEST:
                validate_flat_payload({'files': {relative: None}})
        with TemporaryDirectory(prefix='.update-restore-', dir=self.root) as scratch:
            for relative, was_present in changes.items():
                destination = self.root / relative
                existing = existing_file(self.root, relative)
                if was_present:
                    backup = regular_file(pending / 'originals', relative)
                    replace_from_backup(backup, destination, Path(scratch))
                elif existing is not None:
                    existing.unlink()
            pending.rename(Path(scratch) / 'restored')
        return True

    def install(self, offer, mode, progress=lambda text: None):
        old = self.current(offer.kind, mode)
        if old is None:
            raise InstallError('No installed game found.')
        data = validate_flat_payload(offer.manifest())
        with TemporaryDirectory(prefix='.update-stage-', dir=self.root) as temporary:
            stage = Path(temporary)
            staged, transferred = Store(stage / 'payload', self.target, portable_kind=self.kind).install(
                offer, mode, progress, previous=old)
            start = staged.files / staged.launch
            with (stage / 'start').open('wb') as stream, start.open('rb') as plain:
                stream.write(START_GUARD)
                shutil.copyfileobj(plain, stream)
            shutil.copymode(start, stage / 'start')
            os.replace(stage / 'start', start)
            changes = {}
            for relative in data['files']:
                destination = existing_file(self.root, relative)
                if destination is not None and relative not in old.manifest['files']:
                    raise InstallError(f'Update would overwrite a local file: {relative}')
                source = staged.files / relative
                if not same_file(source, destination):
                    changes[relative] = source, destination
            for relative in old.manifest['files'].keys() - data['files'].keys():
                destination = existing_file(self.root, relative)
                if destination is not None:
                    with old.release_stream(relative) as stream:
                        digest = sha256()
                        for block in iter(lambda: stream.read(1024 * 1024), b''):
                            digest.update(block)
                        if digest.hexdigest() == old.manifest['files'][relative]['sha256']:
                            changes[relative] = None, destination
            if old.manifest != data:
                candidate = stage / 'manifest.json'
                candidate.write_text(json.dumps(data) + '\n', encoding='utf-8')
                changes[MANIFEST] = candidate, self.root / MANIFEST
                self.saves.backup(old.runtime, old.kind, old.version)
            if changes:
                journal = stage / 'journal'
                journal.mkdir()
                for relative, (_, original) in changes.items():
                    if original is not None:
                        saved = journal / 'originals' / relative
                        saved.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(original, saved)
                (journal / 'plan.json').write_text(json.dumps({name: original is not None
                                                 for name, (_, original) in changes.items()}), encoding='utf-8')
                pending = journal.rename(self.root / PENDING)
                try:
                    for relative, (source, original) in changes.items():
                        if source is None:
                            assert original is not None
                            original.unlink()
                        else:
                            destination = self.root / relative
                            destination.parent.mkdir(parents=True, exist_ok=True)
                            os.replace(source, destination)
                    pending.rename(stage / 'completed')
                except BaseException:
                    self.recover()
                    raise
        return FlatInstalled(self.root, old.runtime, data), transferred
