"""Build the launcher's byte-range assets from a staged desktop package."""
from hashlib import sha256
import json
from pathlib import Path
from stat import S_IFREG, S_IMODE
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .flat_install import MANIFEST, START_GUARD, validate_flat_payload
from .launcher_core import asset_names, launch_name, load_json, regular_file, validate_manifest


def write_assets(package, output, *, kind, platform, version, protocol):
    package = Path(package).resolve(strict=True)
    output = Path(output).resolve(strict=True)
    manifest_name, bundle_name = asset_names(kind, platform)
    manifest = {'schema': 1, 'kind': kind, 'platform': platform, 'version': version,
                'protocol': protocol, 'launch': launch_name(kind, platform),
                'bundle': bundle_name, 'files': {}}
    files = manifest['files']
    if any((output / name).exists() for name in (manifest_name, bundle_name)):
        raise FileExistsError('Launcher assets already exist; build in a fresh output folder.')
    with TemporaryDirectory(prefix='.launcher-assets-', dir=output) as scratch:
        scratch = Path(scratch)
        with (scratch / bundle_name).open('wb') as bundle:
            for path in sorted(package.rglob('*')):
                relative = path.relative_to(package)
                if relative.parts[0] in {'runtime', 'game_data'}:
                    continue
                if path.is_symlink():
                    destination = path.resolve(strict=True)
                    java_man = package / 'jre/man'
                    # Some JREs alias locale directories in their manual pages.
                    # The canonical pages are bundled; directory aliases aren't launch files.
                    if relative.parts[:2] == ('jre', 'man') and destination.is_relative_to(java_man) and destination.is_dir():
                        continue
                    if not destination.is_relative_to(package) or not destination.is_file():
                        raise ValueError(f'Package link must point to a staged regular file: {relative}')
                if path.is_dir():
                    continue
                if not path.is_file():
                    raise ValueError(f'Expected a regular package file: {relative}')
                offset, digest = bundle.tell(), sha256()
                with path.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        bundle.write(block)
                        digest.update(block)
                files[relative.as_posix()] = {'offset': offset, 'size': bundle.tell() - offset,
                                             'sha256': digest.hexdigest(), 'mode': S_IMODE(path.stat().st_mode) & 0o777}
            size = bundle.tell()
        validate_manifest(manifest, kind, platform, version, size)
        (scratch / manifest_name).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        # Publish metadata last: an incomplete pair won't appear in a launcher feed.
        (scratch / bundle_name).replace(output / bundle_name)
        (scratch / manifest_name).replace(output / manifest_name)
    return output / manifest_name, output / bundle_name


def launcher_binary_name(kind):
    return f'pokewilds-{kind}-launcher'


def updater_binary_name(kind):
    return f'pokewilds-{kind}-updater'


def write_payload(zip_file, payload, folder, files, *, guarded_start=None):
    for relative, row in files.items():
        member = ZipInfo(f'{folder}/{relative}')
        member.create_system = 3
        member.external_attr = (S_IFREG | row['mode']) << 16
        member.compress_type = ZIP_DEFLATED
        payload.seek(row['offset'])
        remaining, digest = row['size'], sha256()
        with zip_file.open(member, 'w') as stream:
            if relative == guarded_start:
                stream.write(START_GUARD)
            while remaining:
                block = payload.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError(f'Truncated bundle file: {relative}')
                remaining -= len(block)
                digest.update(block)
                stream.write(block)
        if digest.hexdigest() != row['sha256']:
            raise ValueError(f'Bundle checksum mismatch: {relative}')


def require_linux_executable(executable):
    with executable.open('rb') as stream:
        if stream.read(4) != b'\x7fELF' or not executable.stat().st_mode & 0o100:
            raise ValueError(f'Expected an executable ELF binary: {executable}')


def write_launcher_zip(manifest_path, bundle_path, frozen, output):
    """Put a platform executable and an offline, preinstalled version in one ZIP."""
    with manifest_path.open('rb') as stream:
        data = load_json(stream)
    kind, platform, version = (data[key] for key in ('kind', 'platform', 'version'))
    if platform != 'linux-x64':
        raise ValueError('Embedded launchers are currently supported on Linux x64.')
    validate_manifest(data, kind, platform, version, bundle_path.stat().st_size)
    binary = launcher_binary_name(kind)
    frozen = frozen.resolve(strict=True)
    executable = regular_file(frozen, binary)
    require_linux_executable(executable)
    label = f'pokewilds-f-{kind}-{version}-{platform}'
    archive = output / (label + '.zip')
    if archive.exists():
        raise FileExistsError(archive)
    folder = f'{label}/versions/{version}'
    with TemporaryDirectory(prefix='.launcher-zip-', dir=output) as temp:
        staged = Path(temp) / archive.name
        with bundle_path.open('rb') as payload, ZipFile(staged, 'x', compression=ZIP_DEFLATED) as zip_file:
            zip_file.write(manifest_path, f'{folder}/manifest.json')
            for path in sorted(frozen.rglob('*')):
                relative = path.relative_to(frozen)
                source = path.resolve(strict=True)
                if not source.is_relative_to(frozen) or (path.is_symlink() and not source.is_file()):
                    raise ValueError(f'Unsafe launcher bundle link: {relative}')
                if source.is_file():
                    zip_file.write(source, f'{label}/launcher/{relative.as_posix()}')
                elif not source.is_dir():
                    raise ValueError(f'Unexpected launcher file type: {relative}')
            write_payload(zip_file, payload, f'{folder}/files', data['files'])
            action = 'Play' if kind == 'client' else 'Start server'
            zip_file.writestr(f'{label}/START-HERE.txt',
                              f'PokeWilds-F {kind.title()} {version}\n\n'
                              f'Extract the entire ZIP and run launcher/{binary}.\n'
                              f'Select {action} to use the bundled version offline. No Python installation is needed.\n\n'
                              'Side-by-side stores saves and settings in versions/<version>/runtime/.\n'
                              'Single installation uses game_data/ for saves and settings across updates.\n'
                              'Use Open update ZIP to replace the active build or install another version.\n'
                              'Use Import saves to copy from an older installation into an empty one.\n'
                              'Close the game or server before copying saves. Originals are not overwritten.\n')
        staged.replace(archive)
    return archive


def write_updater_zip(manifest_path, bundle_path, executable, output):
    """Package a direct-start game and a standalone, headless update binary."""
    with manifest_path.open('rb') as stream:
        data = load_json(stream)
    kind, platform, version = (data[key] for key in ('kind', 'platform', 'version'))
    if platform != 'linux-x64':
        raise ValueError('Embedded updaters are supported on Linux x64.')
    validate_flat_payload(validate_manifest(data, kind, platform, version, bundle_path.stat().st_size))
    require_linux_executable(executable)
    binary, start = updater_binary_name(kind), launch_name(kind, platform)
    label = f'pokewilds-f-{kind}-{version}-{platform}'
    archive = output / (label + '.zip')
    if archive.exists():
        raise FileExistsError(archive)
    with TemporaryDirectory(prefix='.updater-zip-', dir=output) as temp:
        staged = Path(temp) / archive.name
        with bundle_path.open('rb') as payload, ZipFile(staged, 'x', compression=ZIP_DEFLATED) as zip_file:
            zip_file.write(manifest_path, f'{label}/{MANIFEST}')
            zip_file.write(executable, f'{label}/{binary}')
            write_payload(zip_file, payload, label, data['files'], guarded_start=start)
        staged.replace(archive)
    return archive
