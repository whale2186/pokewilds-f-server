"""Release discovery, verified range installs, and launch; no GUI dependency."""
from dataclasses import dataclass
from contextlib import ExitStack
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import os
import platform
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile


KINDS = ('client', 'server')
MODES = ('side-by-side', 'single')
REPOSITORIES = {'client': 'whale2186/pokewilds-f', 'server': 'whale2186/pokewilds-f-server'}
PLATFORMS = ('linux-x64', 'windows-x64')
VERSION = re.compile(r'v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?')
BUILD = re.compile(r'\.build-[a-z0-9_]+')
CHUNK = 256 * 1024
JSON_LIMIT = 8 * 1024 * 1024
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'} | {
    f'{prefix}{n}' for prefix in ('COM', 'LPT') for n in '0123456789¹²³'
}


class InstallError(ValueError):
    pass


def host_platform():
    if platform.machine().lower() in ('x86_64', 'amd64'):
        if sys.platform.startswith('linux'):
            return 'linux-x64'
        if sys.platform == 'win32':
            return 'windows-x64'
    raise InstallError('Only Windows x64 and Linux x64 are supported.')


def asset_names(kind, target):
    stem = f'launcher-{kind}-{target}'
    return stem + '.json', stem + '-files.bin'


def launch_name(kind, target):
    if target == 'linux-x64':
        return f'start-{kind}.sh'
    return 'pokewilds-f.exe' if kind == 'client' else 'pokewilds-f-server.exe'


@lru_cache(maxsize=1)
def https_context():
    if sys.platform.startswith('linux') and not (os.environ.get('SSL_CERT_FILE') or os.environ.get('SSL_CERT_DIR')):
        # Frozen OpenSSL may look in the build distribution's paths rather than
        # the running host's. Use a host-managed CA bundle, never disable TLS verification.
        for cafile in ('/etc/ssl/certs/ca-certificates.crt', '/etc/ssl/cert.pem',
                       '/etc/pki/tls/certs/ca-bundle.crt'):
            if Path(cafile).is_file():
                return ssl.create_default_context(cafile=cafile)
    return ssl.create_default_context()


def request(url, **headers):
    parsed = urlsplit(url)
    if not (parsed.scheme == 'https' and parsed.hostname or
            parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')):
        raise InstallError('Expected HTTPS (HTTP is allowed only for local fixtures).')
    return urlopen(Request(url, headers={'User-Agent': 'PokeWilds-F', **headers}), timeout=20,
                   context=https_context() if parsed.scheme == 'https' else None)


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InstallError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def load_json(stream):
    data = stream.read(JSON_LIMIT + 1)
    if len(data) > JSON_LIMIT:
        raise InstallError('Release metadata is too large.')
    return json.loads(data, object_pairs_hook=object_pairs)


def fetch_json(url):
    with request(url) as stream:
        return load_json(stream)


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def valid_version(value):
    return isinstance(value, str) and len(value) <= 80 and VERSION.fullmatch(value) is not None


@dataclass(frozen=True)
class Offer:
    kind: str
    platform: str
    version: str
    manifest_url: str | Path
    bundle_url: str | Path
    bundle_size: int

    def manifest(self):
        if isinstance(self.manifest_url, Path):
            with self.manifest_url.open('rb') as stream:
                data = load_json(stream)
        else:
            data = fetch_json(self.manifest_url)
        return validate_manifest(data, self.kind, self.platform, self.version, self.bundle_size)


class Feed:
    def __init__(self, target, endpoints=None):
        self.target = target
        self.endpoints = endpoints or {kind: f'https://api.github.com/repos/{repo}/releases'
                                       for kind, repo in REPOSITORIES.items()}

    def offers(self, kind):
        manifest, bundle = asset_names(kind, self.target)
        result = {}
        for page in range(1, 11):
            rows = fetch_json(f'{self.endpoints[kind]}?per_page=100&page={page}')
            if not isinstance(rows, list):
                raise InstallError('Expected a GitHub Releases list.')
            for row in rows:
                if not isinstance(row, dict) or row.get('draft'):
                    continue
                version, assets = row.get('tag_name'), row.get('assets')
                if not isinstance(version, str) or not valid_version(version) or not isinstance(assets, list):
                    continue
                assets = {a.get('name'): a for a in assets if isinstance(a, dict)
                          and isinstance(a.get('name'), str)}
                if manifest not in assets or bundle not in assets:
                    continue
                m, b = assets[manifest], assets[bundle]
                m_url, b_url = m.get('browser_download_url'), b.get('browser_download_url')
                if isinstance(m_url, str) and isinstance(b_url, str) and integer(b.get('size'), 1):
                    result.setdefault(version, Offer(kind, self.target, version, m_url, b_url, b['size']))
            if len(rows) < 100:
                return result
        return result


class DirectoryFeed:
    """Use staged release assets directly without starting a local HTTP service."""
    def __init__(self, target, directory):
        self.target = target
        self.directory = Path(directory).expanduser().resolve(strict=True)
        if not self.directory.is_dir():
            raise InstallError('Release directory is not a folder.')

    def offers(self, kind):
        manifest, bundle = asset_names(kind, self.target)
        versions = [self.directory] if valid_version(self.directory.name) else sorted(self.directory.iterdir(), reverse=True)
        result = {}
        for path in versions:
            if valid_version(path.name):
                try:
                    m = regular_file(path, manifest)
                    b = regular_file(path, bundle)
                except FileNotFoundError:
                    continue
                result[path.name] = Offer(kind, self.target, path.name, m, b, b.stat().st_size)
        return result


def validate_path(path, nodes):
    parts = path.split('/')
    if len(path) > 400 or any(
        not part or len(part) > 255 or re.search(r'[<>:"\\|?*\x00-\x1f\x7f]', part)
        or part.endswith(('.', ' ')) or part.partition('.')[0].rstrip().upper() in RESERVED
        for part in parts
    ):
        raise InstallError(f'Unsafe package path: {path!r}')
    for i in range(1, len(parts) + 1):
        name = '/'.join(parts[:i])
        key = name.casefold()
        record = (name, i == len(parts))
        prior = nodes.setdefault(key, record)
        if prior != record:
            raise InstallError(f'Conflicting package path: {path!r}')


def validate_manifest(data, kind, target, version, bundle_size=None):
    if kind not in KINDS or target not in PLATFORMS or not valid_version(version):
        raise InstallError('Invalid release identity.')
    _, bundle = asset_names(kind, target)
    launch = launch_name(kind, target)
    if (not isinstance(data, dict) or type(data.get('schema')) is not int or data['schema'] != 1
            or data.get('kind') != kind or data.get('platform') != target or data.get('version') != version
            or not integer(data.get('protocol'), 1) or data.get('bundle') != bundle
            or data.get('launch') != launch or not isinstance(data.get('files'), dict)):
        raise InstallError('Manifest identity, protocol, or schema is invalid.')
    files = data['files']
    nodes = {}
    spans = []
    for path, row in files.items():
        validate_path(path, nodes)
        if path.partition('/')[0].casefold() in {'runtime', 'game_data', 'save_backups'}:
            raise InstallError(f'Mutable data cannot be part of an update: {path!r}')
        if (not isinstance(row, dict) or not integer(row.get('size')) or not integer(row.get('offset'))
                or not integer(row.get('mode')) or row['mode'] > 0o777
                or not isinstance(row.get('sha256'), str) or not re.fullmatch('[0-9a-f]{64}', row['sha256'])):
            raise InstallError(f'Invalid file record: {path!r}')
        end = row['offset'] + row['size']
        if bundle_size is not None and end > bundle_size:
            raise InstallError(f'File outside release bundle: {path!r}')
        if row['size']:
            spans.append((row['offset'], end))
    cursor = 0
    for start, end in sorted(spans):
        if cursor != start:
            raise InstallError('Release bundle ranges overlap or contain gaps.')
        cursor = end
    if (bundle_size is not None and cursor != bundle_size or launch not in files or not files[launch]['size']
            or (target == 'linux-x64' and not files[launch]['mode'] & 0o100)):
        raise InstallError('Release bundle size or entry point is invalid.')
    return data


def path_info(path):
    """Refuse local symlinks and Windows junctions/reparse points."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise InstallError(f'Unexpected link in launcher data: {path}')
    return info


def regular_file(root, relative):
    path = root
    if not stat.S_ISDIR(path_info(path).st_mode):
        raise InstallError(f'Expected a directory: {path}')
    parts = relative.split('/')
    for i, name in enumerate(parts):
        path /= name
        is_type = stat.S_ISREG if i == len(parts) - 1 else stat.S_ISDIR
        if not is_type(path_info(path).st_mode):
            raise InstallError(f'Unexpected file type: {path}')
    return path


def write_verified(stream, dest, row):
    digest = sha256()
    left = row['size']
    with dest.open('wb') as output:
        while left:
            block = stream.read(min(CHUNK, left))
            if not block:
                raise InstallError('Unexpected file length.')
            output.write(block)
            digest.update(block)
            left -= len(block)

    if digest.hexdigest() != row['sha256']:
        raise InstallError('SHA-256 did not match the release manifest.')


def reuse_file(old, relative, dest, row):
    if old is None or relative not in old.manifest['files']:
        return False
    record = old.manifest['files'][relative]
    if record['size'] != row['size'] or record['sha256'] != row['sha256']:
        return False
    try:
        with old.release_stream(relative) as stream:
            write_verified(stream, dest, row)
            if stream.read(1):
                return False
    except (OSError, InstallError):
        return False
    return True


def range_groups(files):
    group = []
    end = None
    for dest, row in sorted(files, key=lambda item: item[1]['offset']):
        if group and row['offset'] != end:
            yield group
            group = []
        group.append((dest, row))
        end = row['offset'] + row['size']
    if group:
        yield group


def download(offer, files, progress):
    start = files[0][1]['offset']
    last = files[-1][1]
    end = last['offset'] + last['size'] - 1
    size = end - start + 1
    if isinstance(offer.bundle_url, Path):
        with offer.bundle_url.open('rb') as stream:
            if os.fstat(stream.fileno()).st_size != offer.bundle_size:
                raise InstallError('Local release bundle size changed.')
            stream.seek(start)
            copy_payload(stream, files, progress)
        return size
    with request(offer.bundle_url, Range=f'bytes={start}-{end}', **{'Accept-Encoding': 'identity'}) as stream:
        if (stream.status != 206 or stream.headers.get('Content-Range') != f'bytes {start}-{end}/{offer.bundle_size}'
                or stream.headers.get('Content-Encoding', 'identity').lower() != 'identity'):
            raise InstallError('Release server did not honor the exact byte range (HTTP 206 required).')
        length = stream.headers.get('Content-Length')
        if length is not None and length != str(size):
            raise InstallError('Unexpected range response length.')
        copy_payload(stream, files, progress)
        if stream.read(1):
            raise InstallError('Unexpected range response length.')
    return size


def copy_payload(stream, files, progress):
    for destination, row in files:
        progress(f'Getting {destination.name}…')
        try:
            write_verified(stream, destination, row)
        except InstallError as exc:
            raise InstallError(f'{destination.name}: {exc}') from exc


@dataclass(frozen=True)
class Installed:
    files: Path
    runtime: Path
    manifest: dict

    def release_stream(self, relative):
        return regular_file(self.files, relative).open('rb')

    @property
    def kind(self):
        return self.manifest['kind']

    @property
    def version(self):
        return self.manifest['version']

    @property
    def launch(self):
        return self.manifest['launch']

    @property
    def protocol(self):
        return self.manifest['protocol']


def compatibility(client, server):
    return None if client is None or server is None else client.protocol == server.protocol


@dataclass(frozen=True)
class BundledOffer:
    source: Installed

    @property
    def kind(self):
        return self.source.kind

    @property
    def platform(self):
        return self.source.manifest['platform']

    @property
    def version(self):
        return self.source.version

    def manifest(self):
        return self.source.manifest


@dataclass(frozen=True)
class ZipOffer:
    kind: str
    platform: str
    version: str
    path: Path
    prefix: str

    def read_manifest(self, archive):
        with archive.open(self.prefix + '/manifest.json') as source:
            return validate_manifest(load_json(source), self.kind, self.platform, self.version)

    def manifest(self):
        with ZipFile(self.path) as archive:
            return self.read_manifest(archive)


def read_zip_offer(path, kind, target):
    """Accept only the embedded version payload, never the ZIP launcher or runtime."""
    path = Path(path).resolve(strict=True)
    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            manifests = [name for name in names if re.fullmatch(r'[^/]+/versions/[^/]+/manifest\.json', name)]
            if len(manifests) != 1 or len(names) != len(set(names)):
                raise InstallError('Select a PokeWilds-F ZIP with one preinstalled version and no duplicate files.')
            pkg, _, version, _ = manifests[0].split('/')
            prefix = f'{pkg}/versions/{version}'
            offer = ZipOffer(kind, target, version, path, prefix)
            data = offer.read_manifest(archive)
            for relative, row in data['files'].items():
                info = archive.getinfo(f'{prefix}/files/{relative}')
                if info.file_size != row['size'] or info.is_dir() or stat.S_ISLNK(info.external_attr >> 16):
                    raise InstallError(f'Invalid ZIP payload for {relative}.')
            return offer
    except (BadZipFile, KeyError) as exc:
        raise InstallError('This is not a complete PokeWilds-F update ZIP.') from exc


SAVE_FILES = re.compile(r'(?:settings\.txt|servers\.json|coop-profile(?:-.+)?\.txt|'
                        r'coop-(?:player|storage|pending)-.+\.json\.zip|.+\.sav(?:\.zip)?)', re.IGNORECASE)


def save_entries(source):
    try:
        info = path_info(source)
    except FileNotFoundError:
        return []
    if not stat.S_ISDIR(info.st_mode):
        raise InstallError(f'Expected a save folder: {source}')
    return sorted(path for path in source.iterdir() if SAVE_FILES.fullmatch(path.name))


def save_source(path):
    source = Path(path).expanduser().absolute()
    if save_entries(source):
        return source
    candidates = [source / name for name in ('game_data', 'runtime') if save_entries(source / name)]
    versions = source / 'versions'
    try:
        if stat.S_ISDIR(path_info(versions).st_mode):
            for version in versions.iterdir():
                if valid_version(version.name) and stat.S_ISDIR(path_info(version).st_mode):
                    if save_entries(version / 'runtime'):
                        candidates.append(version / 'runtime')
    except FileNotFoundError:
        pass
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        raise InstallError('Several save folders were found. Choose the specific game_data or runtime folder.')
    raise InstallError(f'No PokeWilds saves or settings found in {source}.')


def copy_save_entry(source, destination):
    info = path_info(source)
    if stat.S_ISDIR(info.st_mode):
        destination.mkdir()
        for path in sorted(source.iterdir()):
            if path.name != 'dedicated.lock':
                copy_save_entry(path, destination / path.name)
    elif stat.S_ISREG(info.st_mode):
        shutil.copy2(source, destination)
    else:
        raise InstallError(f'Unexpected save file type: {source}')
    after = path_info(source)
    if (info.st_ino, info.st_size, info.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise InstallError(f'Save changed during copy: {source}. Close the game or server and retry.')


def stage_saves(entries, parent, prefix):
    stage = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    try:
        for entry in entries:
            copy_save_entry(entry, stage / entry.name)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return stage


def empty_save_target(runtime):
    try:
        info = path_info(runtime)
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(info.st_mode) or any(runtime.iterdir()):
        raise InstallError(f'{runtime} already contains data. Nothing was overwritten; choose an empty installation.')
    return True


def old_tree_unmodified(install):
    """Do not delete a retired generation if it contains local changes or extras."""
    try:
        generation = install.files.parent
        if {p.name for p in generation.iterdir()} != {'manifest.json', 'files'}:
            return False
        files = install.manifest['files']
        allowed_dirs = set()
        for name in files:
            allowed_dirs.update(str(parent) for parent in Path(name).parents)
        seen = set()
        for parent, dirs, names in os.walk(install.files):
            parent = Path(parent)
            for name in dirs:
                path = parent / name
                if str(path.relative_to(install.files)) not in allowed_dirs or not stat.S_ISDIR(path_info(path).st_mode):
                    return False
            for name in names:
                path = parent / name
                key = path.relative_to(install.files).as_posix()
                row = files.get(key)
                info = path_info(path)
                if row is None or not stat.S_ISREG(info.st_mode) or info.st_size != row['size']:
                    return False
                with path.open('rb') as stream:
                    digest = sha256()
                    for chunk in iter(lambda: stream.read(CHUNK), b''):
                        digest.update(chunk)
                if digest.hexdigest() != row['sha256']:
                    return False
                seen.add(key)
        return seen == files.keys()
    except (OSError, InstallError):
        return False


class Store:
    def __init__(self, root, target='linux-x64', *, portable_kind=None):
        if portable_kind is not None and portable_kind not in KINDS:
            raise InstallError('Invalid portable launcher kind.')
        self.root = Path(root).expanduser().resolve()
        self.target = target
        self.portable_kind = portable_kind

    def slot(self, kind, mode, version=None):
        if (kind not in KINDS or (self.portable_kind and kind != self.portable_kind)
                or mode not in MODES or mode == 'side-by-side' and not valid_version(version)):
            raise InstallError('Invalid installation selection.')
        if self.portable_kind:
            base = self.root / ('versions' if mode == 'side-by-side' else 'single')
        else:
            base = self.root / mode / kind
        if mode == 'side-by-side':
            assert isinstance(version, str)
            return base / version
        return base

    def check_slot(self, slot, create=False):
        path = self.root
        if create:
            path.mkdir(parents=True, exist_ok=True)
        for component in slot.relative_to(self.root).parts:
            path /= component
            if create:
                path.mkdir(exist_ok=True)
            if not stat.S_ISDIR(path_info(path).st_mode):
                raise InstallError(f'Invalid installation folder: {path}')

    def runtime_path(self, slot, mode):
        return self.root / 'game_data' if self.portable_kind and mode == 'single' else slot / 'runtime'

    def read_build(self, generation, runtime, kind, version):
        with regular_file(generation, 'manifest.json').open('rb') as stream:
            data = load_json(stream)
        expected = version if version is not None else data.get('version') if isinstance(data, dict) else None
        manifest = validate_manifest(data, kind, self.target, expected)
        files = generation / 'files'
        regular_file(files, manifest['launch'])
        return Installed(files, runtime, manifest)

    def bundled_offers(self, kind):
        if not self.portable_kind:
            return {}
        base = self.slot(kind, 'side-by-side', 'v0.0.0').parent
        try:
            self.check_slot(base)
        except FileNotFoundError:
            return {}
        result = {}
        for slot in sorted(base.iterdir(), reverse=True):
            if valid_version(slot.name):
                self.check_slot(slot)
                try:
                    regular_file(slot, 'manifest.json')
                except FileNotFoundError:
                    continue
                item = self.read_build(slot, slot / 'runtime', kind, slot.name)
                result[item.version] = BundledOffer(item)
        return result

    def current(self, kind, mode, version=None):
        slot = self.slot(kind, mode, version)
        runtime = self.runtime_path(slot, mode)
        try:
            self.check_slot(slot)
        except FileNotFoundError:
            return None
        try:
            pointer = regular_file(slot, 'current')
        except FileNotFoundError:
            if not self.portable_kind or mode != 'side-by-side':
                return None
            try:
                regular_file(slot, 'manifest.json')
            except FileNotFoundError:
                return None
            return self.read_build(slot, runtime, kind, version)
        with pointer.open(encoding='ascii') as stream:
            token = stream.read(100).strip()
        if not BUILD.fullmatch(token):
            raise InstallError(f'Invalid active build pointer in {slot}.')
        return self.read_build(slot / token, runtime, kind, version if mode == 'side-by-side' else None)

    def installed(self, kind, mode):
        if mode == 'single':
            item = self.current(kind, mode)
            return {item.version: item} if item else {}
        base = self.slot(kind, mode, 'v0.0.0').parent
        try:
            self.check_slot(base)
        except FileNotFoundError:
            return {}
        result = {}
        for path in sorted(base.iterdir(), reverse=True):
            if valid_version(path.name):
                item = self.current(kind, mode, path.name)
                if item:
                    result[item.version] = item
        return result

    def can_import(self, runtime):
        try:
            empty_save_target(runtime)
            return True
        except (InstallError, OSError):
            return False

    def import_saves(self, source, item):
        source = save_source(source)
        runtime = item.runtime
        if source.resolve().is_relative_to(runtime) or runtime.is_relative_to(source.resolve()):
            raise InstallError('The source and destination save folders must be separate.')
        self.check_slot(runtime.parent)
        empty_save_target(runtime)
        entries = save_entries(source)
        if not entries:
            raise InstallError('There are no saves to import.')
        staged = stage_saves(entries, runtime.parent, '.save-import-')
        try:
            if empty_save_target(runtime):
                runtime.rmdir()
            staged.rename(runtime)
        finally:
            if staged.exists():
                shutil.rmtree(staged, ignore_errors=True)
        return len(entries)

    def backup(self, runtime, kind, prefix):
        entries = save_entries(runtime)
        if not entries:
            return None
        base = self.root / 'save_backups' / kind
        self.check_slot(base, create=True)
        stage = stage_saves(entries, base, '.pending-')
        try:
            return stage.rename(base / (prefix + '-' + stage.name.removeprefix('.pending-')))
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)

    def install(self, offer, mode, progress=lambda text: None, *, previous=None, copy_from=None):
        if offer.platform != self.target:
            raise InstallError('Release platform does not match the installation store.')
        slot = self.slot(offer.kind, mode, offer.version)
        progress('Checking release manifest…')
        data = offer.manifest()
        self.check_slot(slot, create=True)
        old = self.current(offer.kind, mode, offer.version)
        runtime = self.runtime_path(slot, mode)
        if copy_from is not None:
            empty_save_target(runtime)
        if previous is not None and (previous.kind != offer.kind or previous.manifest['platform'] != self.target):
            raise InstallError('Cannot reuse files from a different package kind or platform.')
        bundled = offer.source if isinstance(offer, BundledOffer) else None
        # The active generation remains untouched until the new one is complete.
        build = Path(tempfile.mkdtemp(prefix='.build-', dir=slot))
        files = build / 'files'
        pending = slot / (build.name + '.current')
        transferred = 0
        imported = False
        runtime_existed = False
        item = Installed(files, runtime, data)
        try:
            needed = []
            with ExitStack() as stack:
                archive = stack.enter_context(ZipFile(offer.path)) if isinstance(offer, ZipOffer) else None
                for i, (relative, row) in enumerate(data['files'].items(), 1):
                    progress(f'Preparing file {i}/{len(data["files"])}: {relative}')
                    dest = files / relative
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if reuse_file(old, relative, dest, row) or (
                            previous is not old and reuse_file(previous, relative, dest, row)):
                        continue
                    if bundled is not None:
                        if not reuse_file(bundled, relative, dest, row):
                            raise InstallError(f'Bundled file failed verification: {relative}')
                    elif archive is not None and isinstance(offer, ZipOffer):
                        with archive.open(f'{offer.prefix}/files/{relative}') as stream:
                            write_verified(stream, dest, row)
                            if stream.read(1):
                                raise InstallError(f'Unexpected ZIP file length: {relative}')
                    elif row['size']:
                        needed.append((dest, row))
                    else:
                        write_verified(BytesIO(), dest, row)
            if isinstance(offer, Offer):
                for group in range_groups(needed):
                    transferred += download(offer, group, progress)
            for relative, row in data['files'].items():
                # Published releases may intentionally contain read-only files; keep
                # owner read/write to allow cleanup and avoid applying special bits.
                (files / relative).chmod(row['mode'] | 0o600)
            (build / 'manifest.json').write_text(json.dumps(data), encoding='utf-8')
            with pending.open('x', encoding='ascii') as stream:
                stream.write(build.name + '\n')
            if old is None or old.manifest != data:
                progress('Backing up existing saves and settings…')
                self.backup(runtime, offer.kind, old.version if old else 'before-install')
            if copy_from is not None:
                progress('Copying saves and settings into the new installation…')
                runtime_existed = empty_save_target(runtime)
                self.import_saves(copy_from, item)
                imported = True
            pending.replace(slot / 'current')
        except BaseException:
            if imported:
                shutil.rmtree(runtime, ignore_errors=True)
                if runtime_existed:
                    runtime.mkdir(exist_ok=True)
            pending.unlink(missing_ok=True)
            shutil.rmtree(build, ignore_errors=True)
            raise
        if old and BUILD.fullmatch(old.files.parent.name) and old_tree_unmodified(old):
            shutil.rmtree(old.files.parent, ignore_errors=True)
        return item, transferred


WORLD_SIZES = ('S', 'M')


def launch_game(install, world='shared', port='54555', *, world_size=None):
    command = [str(regular_file(install.files, install.launch))]
    is_server = install.kind == 'server'
    if is_server:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', world):
            raise InstallError('World name must be 1–32 letters, digits, underscores or hyphens.')
        if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
            raise InstallError('Port must be a number from 1 to 65535.')
        command.extend((world, port))
        if world_size is not None:
            if world_size not in WORLD_SIZES:
                raise InstallError('Choose a supported world size.')
            command.extend(('--procedural', f'--world-size={world_size}'))
    install.runtime.mkdir(exist_ok=True)
    if not stat.S_ISDIR(path_info(install.runtime).st_mode):
        raise InstallError('Invalid runtime directory.')
    log = install.runtime / 'launcher-output.log'
    if log.exists() or log.is_symlink():
        regular_file(install.runtime, log.name)
    env = {**os.environ, 'PW_RUNTIME': str(install.runtime)}
    if sys.platform.startswith('linux') and getattr(sys, 'frozen', False):
        original = env.pop('LD_LIBRARY_PATH_ORIG', None)
        if original is None:
            env.pop('LD_LIBRARY_PATH', None)
        else:
            env['LD_LIBRARY_PATH'] = original
    with log.open('ab') as stream:
        return subprocess.Popen(command, cwd=install.runtime, env=env,
                                stdin=subprocess.PIPE if is_server else subprocess.DEVNULL,
                                stdout=stream, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                                start_new_session=os.name != 'nt')
