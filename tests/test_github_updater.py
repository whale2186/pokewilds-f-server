"""Exercise GitHub-style branch discovery and LFS ranges over real HTTP."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from distribution.launcher.flat_install import FlatStore, MANIFEST, PENDING
from distribution.launcher.launcher_core import DirectoryFeed
from distribution.launcher.release_assets import write_assets, write_updater_zip


class GitHubUpdaterTest(unittest.TestCase):
    def test_live_style_update_pins_ranges_and_keeps_saves(self):
        from distribution.launcher.github_updater import GitHubFeed, update

        with TemporaryDirectory() as temp:
            root = Path(temp)
            blobs = {}
            for version, changed in [('v1.0.0', b'before'), ('v1.1.0', b'after')]:
                package = root / (version + '-staging')
                package.mkdir()
                start = package / 'start-client.sh'
                start.write_text('#!/bin/sh\nexit 0\n')
                start.chmod(0o755)
                (package / 'change.jar').write_bytes(changed)
                (package / 'keep.jar').write_bytes(b'unchanged' * 100)
                output = root / version
                output.mkdir()
                manifest, bundle = write_assets(package, output, kind='client', platform='linux-x64',
                                                version=version, protocol=2)
                archive = output / f'pokewilds-f-client-{version}-linux-x64.zip'
                with ZipFile(archive, 'w', ZIP_DEFLATED) as file:
                    name = manifest.name if version == 'v1.0.0' else f'{archive.stem}/{MANIFEST}'
                    file.write(manifest, name)
                    file.write(package / 'keep.jar', 'unrelated/payload')
                blobs[archive.name] = archive.read_bytes()
                blobs[bundle.name] = bundle.read_bytes()
            repo = 'whale2186/pokewilds-f'
            rev = 'a' * 40
            zipname = 'pokewilds-f-client-v1.1.0-linux-x64.zip'
            ranges = []
            paths = []
            standalone = {}

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    paths.append(self.path)
                    name = self.path.rsplit('/', 1)[-1]
                    code, headers = 200, {}
                    if self.path == f'/repos/{repo}/git/ref/heads/artifacts/v1.0.0-linux-x64':
                        body = json.dumps({'object': {'type': 'commit', 'sha': rev}}).encode()
                    elif self.path == f'/repos/{repo}/contents/artifacts/linux-x64?ref={rev}':
                        body = json.dumps([{'name': name, 'type': 'file'} for name in blobs.keys() | standalone.keys()]).encode()
                    elif self.path == f'/raw/{repo}/{rev}/artifacts/linux-x64/{name}' and name in standalone:
                        body = standalone[name]
                    elif self.path == f'/raw/{repo}/{rev}/artifacts/linux-x64/{name}' and name in blobs:
                        blob = blobs[name]
                        body = (f'version https://git-lfs.github.com/spec/v1\noid sha256:{sha256(blob).hexdigest()}\n'
                                f'size {len(blob)}\n').encode()
                    elif self.path == f'/media/{repo}/{rev}/artifacts/linux-x64/{name}' and name in blobs:
                        blob = blobs[name]
                        match = re.fullmatch(r'bytes=(\d+)-(\d+)', self.headers.get('Range', ''))
                        if not match:
                            self.send_error(400)
                            return
                        start, end = map(int, match.groups())
                        ranges.append((name, start, end))
                        code = 206
                        headers['Content-Range'] = f'bytes {start}-{end}/{len(blob)}'
                        body = blob[start:end + 1]
                    else:
                        self.send_error(404)
                        return
                    self.send_response(code)
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, format, *args):
                    pass

            with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
                worker = Thread(target=http.serve_forever, daemon=True)
                worker.start()
                try:
                    url = f'http://127.0.0.1:{http.server_port}'
                    feed = GitHubFeed('client', api=url, raw=url + '/raw', media=url + '/media')
                    store = self.extract_flat(root, root / 'v1.0.0', 'client')
                    installed = store.current('client', 'single')
                    assert installed is not None
                    installed.runtime.mkdir()
                    (installed.runtime / 'settings.txt').write_text('keep me')
                    output = []
                    update(store, feed, check=True, emit=output.append)
                    self.assertIn('v1.1.0', ' '.join(output))
                    self.assertEqual(store.current('client', 'single'), installed)
                    self.assertTrue(ranges and all(name == zipname for name, _, _ in ranges))
                    ranges.clear()
                    update(store, feed, assume_yes=True, emit=output.append)
                    after = store.current('client', 'single')
                    assert after is not None
                    self.assertEqual(after.version, 'v1.1.0')
                    self.assertEqual((after.files / 'change.jar').read_bytes(), b'after')
                    self.assertEqual(after.files, store.root)
                    self.assertFalse((store.root / 'single').exists())
                    self.assertEqual((after.runtime / 'settings.txt').read_text(), 'keep me')
                    row = after.manifest['files']['change.jar']
                    self.assertEqual([(start, end) for name, start, end in ranges if name.endswith('.bin')],
                                     [(row['offset'], row['offset'] + row['size'] - 1)])
                    self.assertEqual(len(list((store.root / 'save_backups/client').iterdir())), 1)
                    ranges.clear()
                    output.clear()
                    update(store, feed, assume_yes=True, emit=output.append)
                    self.assertIn('up to date', ' '.join(output))
                    self.assertTrue(all(name == zipname for name, _, _ in ranges))
                    self.assertTrue(any(f'/contents/artifacts/linux-x64?ref={rev}' in path for path in paths))

                    # The same feed can publish the manifest directly without a ZIP range request.
                    manifest_name = 'launcher-client-linux-x64.json'
                    standalone[manifest_name] = (root / 'v1.1.0' / manifest_name).read_bytes()
                    paths.clear()
                    ranges.clear()
                    update(store, feed, check=True, emit=output.append)
                    self.assertIn('up to date', output[-1])
                    self.assertIn(f'/raw/{repo}/{rev}/artifacts/linux-x64/{manifest_name}', paths)
                    self.assertFalse(ranges)
                    self.assertFalse(any(path.endswith(zipname) for path in paths))
                    standalone[manifest_name] = (root / 'v1.0.0' / manifest_name).read_bytes()
                    from distribution.launcher.launcher_core import InstallError
                    with self.assertRaisesRegex(InstallError, 'Manifest identity'):
                        feed.latest()
                    self.assertEqual(store.current('client', 'single'), after)
                finally:
                    http.shutdown()
                    worker.join(timeout=3)

    def test_zip_metadata_reads_the_tail_in_one_request(self):
        from distribution.launcher.github_updater import BLOCK, ZipMetadataReader

        contents = b'A' * BLOCK + b'B' * BLOCK + b'C' * 32
        response = BytesIO(contents[BLOCK:])
        response.status = 206
        response.headers = {'Content-Range': f'bytes {BLOCK}-{len(contents) - 1}/{len(contents)}'}
        url = 'https://example.invalid/update.zip'
        with patch('distribution.launcher.github_updater.request', return_value=response) as request:
            with ZipMetadataReader(url, len(contents)) as reader:
                reader.seek(-22, os.SEEK_END)
                self.assertEqual(reader.read(), b'C' * 22)
                reader.seek(2 * BLOCK - 8)
                self.assertEqual(reader.read(16), b'B' * 8 + b'C' * 8)
        request.assert_called_once_with(url, Range=f'bytes={BLOCK}-{len(contents) - 1}',
                                        **{'Accept-Encoding': 'identity'})

    def extract_flat(self, root, assets, kind):
        build = root / 'flat-zip'
        build.mkdir()
        binary = build / f'pokewilds-{kind}-updater'
        binary.write_bytes(b'\x7fELF executable fixture')
        binary.chmod(0o755)
        stem = f'launcher-{kind}-linux-x64'
        archive = write_updater_zip(assets / f'{stem}.json', assets / f'{stem}-files.bin', binary, build)
        target = root / 'extracted'
        subprocess.run(['unzip', '-q', str(archive), '-d', target], check=True)
        return FlatStore(target / archive.stem, kind)

    def test_updater_zip_keeps_start_and_update_separate(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'stage'
            source.mkdir()
            start = source / 'start-server.sh'
            start.write_text('#!/bin/bash\nmkdir -p "$PW_RUNTIME"\nprintf "%s\\n" "$*" > "$PW_RUNTIME/args"\n')
            start.chmod(0o755)
            for relative in ('jre/bin/java', 'lib/pokewilds-engine.jar', 'docs/MULTIPLAYER.md', 'README.md'):
                path = source / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(relative.encode())
            write_assets(source, root, kind='server', platform='linux-x64', version='v1.0.0', protocol=2)
            store = self.extract_flat(root, root, 'server')
            target = store.root
            self.assertTrue(os.access(target / 'pokewilds-server-updater', os.X_OK))
            self.assertEqual({path.name for path in target.iterdir()},
                             {'pokewilds-server-updater', 'start-server.sh', 'jre', 'lib', 'docs', 'README.md'})

            item = store.current('server', 'single')
            assert item is not None
            self.assertEqual(item.version, 'v1.0.0')
            self.assertEqual(item.files, target)
            command = [target / 'start-server.sh', 'shared', '27182']
            subprocess.run(command, cwd=root, check=True)
            self.assertEqual((target / 'game_data/args').read_text(), 'shared 27182\n')
            from distribution.launcher.github_updater import game_lock
            with game_lock(target):
                self.assertNotEqual(subprocess.run(command, cwd=root, capture_output=True).returncode, 0)

    def test_flat_install_rolls_back_file_replacements_on_error(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'source'
            source.mkdir()
            start = source / 'start-client.sh'
            start.write_bytes(b'#!/bin/bash\nexit 0\n')
            start.chmod(0o755)
            for version, contents in [('v1.0.0', b'old'), ('v1.1.0', b'new')]:
                for name in ('a.jar', 'z.jar'):
                    (source / name).write_bytes(contents)
                output = root / version
                output.mkdir()
                write_assets(source, output, kind='client', platform='linux-x64', version=version, protocol=2)
            store = self.extract_flat(root, root / 'v1.0.0', 'client')
            update = DirectoryFeed('linux-x64', root / 'v1.1.0').offers('client')['v1.1.0']
            real_replace = os.replace

            def fail_second_file(source, destination):
                if destination == store.root / 'z.jar' and '.update-stage-' in str(source):
                    self.assertEqual((store.root / 'a.jar').read_bytes(), b'new')
                    raise OSError('simulated filesystem error')
                return real_replace(source, destination)

            with patch('distribution.launcher.flat_install.os.replace', side_effect=fail_second_file):
                with self.assertRaisesRegex(OSError, 'simulated filesystem error'):
                    store.install(update, 'single')
            for name in ('a.jar', 'z.jar'):
                self.assertEqual((store.root / name).read_bytes(), b'old')
            current = store.current('client', 'single')
            assert current is not None
            self.assertEqual(current.version, 'v1.0.0')
            self.assertFalse((store.root / PENDING).exists())
