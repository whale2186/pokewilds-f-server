"""Update the installed Linux game from its public GitHub LFS artifact branch."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from io import RawIOBase
import os
from pathlib import Path
import re
import sys
from urllib.error import URLError
from zipfile import BadZipFile, ZipFile

if __package__:
    from .flat_install import FlatStore, MANIFEST, PENDING, validate_flat_payload
    from .launcher_core import (InstallError, JSON_LIMIT, Offer, REPOSITORIES, asset_names,
                                fetch_json, host_platform, load_json, request, validate_manifest)
else:
    from flat_install import FlatStore, MANIFEST, PENDING, validate_flat_payload
    from launcher_core import (InstallError, JSON_LIMIT, Offer, REPOSITORIES, asset_names,
                               fetch_json, host_platform, load_json, request, validate_manifest)

PLATFORM = 'linux-x64'
BRANCH = 'artifacts/v1.0.0-linux-x64'
SLOT = 'artifacts/linux-x64'
BLOCK = 128 * 1024
POINTER = re.compile(rb'version https://git-lfs.github.com/spec/v1\noid sha256:[0-9a-f]{64}\nsize ([1-9][0-9]{0,9})\n')


def version_key(version):
    main, separator, _ = version[1:].partition('-')
    # Only stable versions are offered; a stable build supersedes its prerelease.
    return tuple(int(part) for part in main.split('.')), not bool(separator)


class ZipMetadataReader(RawIOBase):
    """Give zipfile bounded random access without downloading a game archive."""
    def __init__(self, url, size):
        self.url, self.size, self.pos = url, size, 0
        self.blocks = {}

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=os.SEEK_SET):
        base = {os.SEEK_SET: 0, os.SEEK_CUR: self.pos, os.SEEK_END: self.size}.get(whence)
        if base is None or base + offset < 0:
            raise OSError('Invalid seek in GitHub ZIP.')
        self.pos = base + offset
        return self.pos

    def fetch_blocks(self, start, stop):
        end = min(self.size, stop) - 1
        new_blocks = (end - start) // BLOCK + 1
        if (len(self.blocks) + new_blocks) * BLOCK > JSON_LIMIT:
            raise InstallError('GitHub ZIP metadata exceeds the download limit.')
        try:
            with request(self.url, Range=f'bytes={start}-{end}', **{'Accept-Encoding': 'identity'}) as stream:
                if (stream.status != 206 or stream.headers.get('Content-Range') != f'bytes {start}-{end}/{self.size}'
                        or stream.headers.get('Content-Encoding', 'identity').lower() != 'identity'):
                    raise InstallError('GitHub did not return the exact ZIP metadata range.')
                data = stream.read(end - start + 2)
        except TimeoutError as exc:
            raise InstallError('GitHub timed out while reading the update ZIP. Try again, or download the ZIP from GitHub.') from exc
        if len(data) != end - start + 1:
            raise InstallError('GitHub returned incomplete ZIP metadata.')
        for offset in range(0, len(data), BLOCK):
            self.blocks[start + offset] = data[offset:offset + BLOCK]

    def read(self, count=-1):
        end = self.size if count < 0 else min(self.size, self.pos + count)
        if end - self.pos > JSON_LIMIT:
            raise InstallError('GitHub ZIP metadata is too large.')
        result = bytearray()
        while self.pos < end:
            start = self.pos // BLOCK * BLOCK
            if start not in self.blocks:
                # zipfile reads the end record first, then the central directory just before it.
                if not self.blocks and start > 0 and start + BLOCK >= self.size:
                    self.fetch_blocks(start - BLOCK, start + BLOCK)
                else:
                    self.fetch_blocks(start, start + BLOCK)
            chunk = self.blocks[start]
            offset = self.pos - start
            take = min(len(chunk) - offset, end - self.pos)
            result.extend(chunk[offset:offset + take])
            self.pos += take
        return bytes(result)


@dataclass(frozen=True)
class GitHubOffer(Offer):
    commit: str
    data: dict

    def manifest(self):
        return self.data


class GitHubFeed:
    """Resolve the channel once, then read pointers, ZIP metadata and payload at that commit."""
    def __init__(self, kind, *, api='https://api.github.com', raw='https://raw.githubusercontent.com',
                 media='https://media.githubusercontent.com/media'):
        self.kind = kind
        self.repo = REPOSITORIES[kind]
        self.api, self.raw, self.media = api, raw, media

    def lfs_size(self, prefix, name):
        with request(f'{self.raw}/{prefix}/{name}') as stream:
            pointer = POINTER.fullmatch(stream.read(256))
        if pointer is None:
            raise InstallError(f'Invalid Git LFS pointer for {name}.')
        return int(pointer.group(1))

    def latest(self):
        repo = f'{self.api}/repos/{self.repo}'
        ref = fetch_json(f'{repo}/git/ref/heads/{BRANCH}')
        obj = ref.get('object') if isinstance(ref, dict) else None
        commit = obj.get('sha') if isinstance(obj, dict) and obj.get('type') == 'commit' else None
        if not isinstance(commit, str) or not re.fullmatch('[0-9a-f]{40}', commit):
            raise InstallError('GitHub returned an invalid artifact branch tip.')
        listing = fetch_json(f'{repo}/contents/{SLOT}?ref={commit}')
        if not isinstance(listing, list):
            raise InstallError('GitHub did not return the artifact directory.')
        names = {item['name'] for item in listing if isinstance(item, dict) and item.get('type') == 'file'
                 and isinstance(item.get('name'), str)}
        pattern = re.compile(rf'pokewilds-f-{self.kind}-(v[0-9]{{1,9}}\.[0-9]{{1,9}}\.[0-9]{{1,9}})-{PLATFORM}\.zip')
        versions = [(match.group(1), name) for name in names if (match := pattern.fullmatch(name))]
        if not versions:
            raise InstallError(f'No stable {self.kind} update ZIP found on {BRANCH}.')
        version, archive_name = max(versions, key=lambda entry: version_key(entry[0]))
        manifest, bundle = asset_names(self.kind, PLATFORM)
        prefix = f'{self.repo}/{commit}/{SLOT}'
        bundle_size = self.lfs_size(prefix, bundle)
        if manifest in names:
            manifest_url = f'{self.raw}/{prefix}/{manifest}'
            data = fetch_json(manifest_url)
        else:
            manifest_url = f'{self.media}/{prefix}/{archive_name}'
            zip_size = self.lfs_size(prefix, archive_name)
            with ZipMetadataReader(manifest_url, zip_size) as reader, ZipFile(reader) as archive:
                label = archive_name.removesuffix('.zip')
                paths = {manifest, f'{label}/{MANIFEST}', f'{label}/single/.build-bundled/manifest.json'}
                entries = [entry for entry in archive.infolist() if entry.filename in paths]
                if len(entries) != 1 or entries[0].file_size > JSON_LIMIT:
                    raise InstallError('Update ZIP is missing a unique package manifest.')
                with archive.open(entries[0]) as stream:
                    data = load_json(stream)
        data = validate_flat_payload(validate_manifest(data, self.kind, PLATFORM, version, bundle_size))
        return GitHubOffer(self.kind, PLATFORM, version, manifest_url, f'{self.media}/{prefix}/{bundle}',
                           bundle_size, commit, data)


def update(store, feed, *, check=False, assume_yes=False, repair=False, emit=print):
    current = store.current(feed.kind, 'single')
    if current is None:
        raise InstallError('No installed game found. Run the updater from its extracted game package.')
    emit(f'Checking github.com/{feed.repo} for updates…')
    latest = feed.latest()
    if version_key(latest.version) < version_key(current.version):
        emit(f'Installed {current.version} is newer than GitHub {latest.version}; no downgrade applied.')
        return
    if current.manifest == latest.manifest() and not repair:
        emit(f'{feed.kind.title()} {current.version} is up to date ({latest.commit[:8]}).')
        return
    if current.manifest == latest.manifest():
        emit(f'{feed.kind.title()} {current.version}: checking installed files for repair.')
    elif current.version == latest.version:
        emit(f'{feed.kind.title()} {current.version}: updated build available (GitHub {latest.commit[:8]}).')
    else:
        emit(f'{feed.kind.title()}: {current.version} → {latest.version} (GitHub {latest.commit[:8]}).')
    if check:
        return
    if not assume_yes:
        if not sys.stdin.isatty():
            raise InstallError('Run this updater in a terminal to confirm, or use --yes.')
        if input(f'Apply this build? Saves stay in {current.runtime.name}/ [y/N] ').strip().lower() not in ('y', 'yes'):
            emit('Update cancelled. Nothing changed.')
            return
    installed, transferred = store.install(latest, 'single', lambda text: emit(text) if not text.startswith('Preparing file ') else None)
    emit(f'Installed {installed.version}. Downloaded {transferred:,} game bytes. Saves remain in {installed.runtime.name}/.')


@contextmanager
def game_lock(root):
    import fcntl

    with os.fdopen(os.open(root / '.game.lock', os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600), 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise InstallError('Close the game/server or other updater before making changes.') from exc
        yield


def main(kind):
    parser = argparse.ArgumentParser(description=f'Update PokeWilds-F {kind} from GitHub; does not launch the game.')
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument('--check', action='store_true', help='Check for an update without installing it')
    operation.add_argument('--repair', action='store_true', help='Verify and repair files even if already up to date')
    operation.add_argument('--import-saves', type=Path, metavar='FOLDER', help='Copy older saves into an empty game_data/')
    parser.add_argument('--yes', action='store_true', help='Apply available updates without prompting')
    root = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path.cwd()
    parser.add_argument('--root', type=Path, default=root, help='Installation folder (default: next to updater)')
    args = parser.parse_args()

    def progress(message):
        print(message, flush=True)

    try:
        if host_platform() != PLATFORM:
            raise InstallError('This updater is for Linux x64.')
        store = FlatStore(args.root, kind)
        if not store.root.is_dir():
            raise InstallError('Installation folder does not exist.')
        if args.check:
            if os.path.lexists(store.root / PENDING):
                raise InstallError('Run the updater without --check to recover an interrupted update.')
            update(store, GitHubFeed(kind), check=True, emit=progress)
        else:
            with game_lock(store.root):
                if store.recover():
                    print('Recovered the previous build after an interrupted update.')
                if args.import_saves is not None:
                    item = store.current(kind, 'single')
                    if item is None:
                        raise InstallError('No installed game found.')
                    copied = store.saves.import_saves(args.import_saves, item)
                    print(f'Copied {copied} save or settings entries into {item.runtime.name}/. Originals kept.')
                else:
                    update(store, GitHubFeed(kind), assume_yes=args.yes, repair=args.repair, emit=progress)
        return 0
    except (InstallError, OSError, ValueError, EOFError, BadZipFile, URLError) as exc:
        print(f'PokeWilds-F {kind} updater: {exc}', file=sys.stderr)
        return 1
