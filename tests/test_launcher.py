"""Local HTTP integration tests; no live repository or installed game is used."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from distribution.launcher.launcher_core import DirectoryFeed, Feed, InstallError, Store, compatibility, launch_game
from distribution.launcher.release_assets import write_assets


CLIENT = b'#!/bin/sh\nprintf "client:%s\\n" "$PW_RUNTIME"\n'
SERVER = b'#!/bin/sh\nprintf "server:%s:%s:%s\\n" "$PW_RUNTIME" "$1" "$2"\nif [ "$#" -gt 2 ]; then printf "%s %s\\n" "$3" "$4"; fi\nread -r command\n[ "$command" = stop ]\n'


def start_fixture(test, fixture):
    context = fixture.open()
    feed = context.__enter__()
    test.addCleanup(context.__exit__, None, None, None)
    return feed


class FixtureFeed:
    def __init__(self):
        self.catalog = {'client': [], 'server': []}
        self.assets = {}
        self.ranges = []
        self.bad_range = None

    @contextmanager
    def open(self):
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split('?')[0]
                header = self.headers.get('Range')
                if path.startswith('/api/'):
                    body = json.dumps(fixture.catalog[path.split('/')[2]]).encode()
                elif path in fixture.assets:
                    body = fixture.assets[path]
                else:
                    self.send_error(404)
                    return
                if header:
                    fixture.ranges.append((path, header))
                    start, end = map(int, re.fullmatch(r'bytes=(\d+)-(\d+)', header).groups())
                    if fixture.bad_range == 'ignore':
                        self.send_response(200)
                    else:
                        self.send_response(206)
                        actual_start = start + (fixture.bad_range == 'offset')
                        self.send_header('Content-Range', f'bytes {actual_start}-{end}/{len(body)}')
                        body = body[start:end + 1]
                        if fixture.bad_range == 'short':
                            body = body[:-1]
                else:
                    self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            self.origin = f'http://127.0.0.1:{http.server_port}'
            thread = Thread(target=http.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            try:
                yield Feed('linux-x64', {kind: f'{self.origin}/api/{kind}/releases' for kind in self.catalog})
            finally:
                http.shutdown()
                thread.join()

    def add(self, kind, version, protocol, files=None):
        contents = {f'start-{kind}.sh': CLIENT if kind == 'client' else SERVER, **(files or {})}
        launch = f'start-{kind}.sh'
        prefix = f'launcher-{kind}-linux-x64'
        folder = f'/{kind}/{version}/'
        bundle = bytearray()
        records = {}
        for path, data in contents.items():
            records[path] = {'sha256': sha256(data).hexdigest(), 'size': len(data),
                             'offset': len(bundle), 'mode': 0o755 if path == launch else 0o644}
            bundle.extend(data)
        manifest = {'schema': 1, 'version': version, 'platform': 'linux-x64', 'kind': kind,
                    'protocol': protocol, 'launch': launch, 'bundle': prefix + '-files.bin', 'files': records}
        names = [prefix + '.json', manifest['bundle']]
        self.catalog[kind].insert(0, {'tag_name': version, 'draft': False, 'assets': [
            {'name': name, 'browser_download_url': self.origin + folder + name,
             'size': len(bundle) if name.endswith('.bin') else len(json.dumps(manifest).encode())}
            for name in names]})
        self.assets[folder + names[0]] = json.dumps(manifest).encode()
        self.assets[folder + names[1]] = bytes(bundle)
        return manifest, folder + names[1]


class LauncherTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='launcher-test-')
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / 'PokeWilds launcher'
        self.store = Store(self.root)
        self.fixture = FixtureFeed()
        self.feed = start_fixture(self, self.fixture)

    def offer(self, kind, version):
        return self.feed.offers(kind)[version]

    def test_fresh_side_by_side_installs_have_separate_runtimes(self):
        self.fixture.add('client', 'v1.0.0', 2, {'engine.jar': b'first', 'empty': b''})
        self.fixture.add('client', 'v1.1.0', 2, {'engine.jar': b'second'})
        first, _ = self.store.install(self.offer('client', 'v1.0.0'), 'side-by-side')
        second, _ = self.store.install(self.offer('client', 'v1.1.0'), 'side-by-side')
        self.assertNotEqual(first.runtime, second.runtime)
        self.assertEqual((first.files / 'engine.jar').read_bytes(), b'first')
        self.assertEqual((first.files / 'empty').read_bytes(), b'')
        self.assertEqual((second.files / 'engine.jar').read_bytes(), b'second')
        self.assertEqual(set(self.store.installed('client', 'side-by-side')), {'v1.0.0', 'v1.1.0'})
        self.assertEqual((first.files / first.launch).stat().st_mode & 0o111, 0o111)

    def test_single_install_downloads_only_changed_file_and_keeps_runtime(self):
        files = {'lib/engine.jar': b'v1', 'lib/common.jar': b'unchanged', 'old.txt': b'obsolete'}
        self.fixture.add('client', 'v1.0.0', 2, files)
        new, bundle = self.fixture.add('client', 'v1.1.0', 2, {'lib/engine.jar': b'v2', 'lib/common.jar': b'unchanged'})
        first, _ = self.store.install(self.offer('client', 'v1.0.0'), 'single')
        first.runtime.mkdir(parents=True, exist_ok=True)
        (first.runtime / 'save.bin').write_bytes(b'player save')
        (first.runtime / 'settings.txt').write_bytes(b'user override')
        self.fixture.ranges.clear()
        updated, count = self.store.install(self.offer('client', 'v1.1.0'), 'single')
        changed = new['files']['lib/engine.jar']
        start = changed['offset']
        self.assertEqual(self.fixture.ranges, [(bundle, f'bytes={start}-{start + changed["size"] - 1}')])
        self.assertEqual(count, len(b'v2'))
        self.assertEqual((updated.files / 'lib/engine.jar').read_bytes(), b'v2')
        self.assertEqual((updated.files / 'lib/common.jar').read_bytes(), b'unchanged')
        self.assertFalse((updated.files / 'old.txt').exists())
        self.assertFalse(first.files.exists())
        self.assertEqual(updated.runtime, first.runtime)
        self.assertEqual((updated.runtime / 'save.bin').read_bytes(), b'player save')
        self.assertEqual((updated.runtime / 'settings.txt').read_bytes(), b'user override')
        self.assertEqual(set(self.store.installed('client', 'single')), {'v1.1.0'})

    def test_adjacent_changed_files_share_a_range_but_reused_bytes_are_excluded(self):
        paths = {'engine.jar': b'first', 'docs.txt': b'old', 'common.jar': b'unchanged', 'settings.txt': b'x'}
        self.fixture.add('client', 'v1.0.0', 2, paths)
        manifest, bundle = self.fixture.add('client', 'v1.1.0', 2, {
            **paths, 'engine.jar': b'updated', 'docs.txt': b'new', 'settings.txt': b'y'})
        self.store.install(self.offer('client', 'v1.0.0'), 'single')
        self.fixture.ranges.clear()
        updated, count = self.store.install(self.offer('client', 'v1.1.0'), 'single')
        files = manifest['files']
        first = files['engine.jar']['offset']
        last = files['docs.txt']['offset'] + files['docs.txt']['size'] - 1
        separate = files['settings.txt']['offset']
        self.assertEqual(self.fixture.ranges, [(bundle, f'bytes={first}-{last}'),
                                               (bundle, f'bytes={separate}-{separate}')])
        self.assertEqual(count, len(b'updatednewy'))
        self.assertEqual((updated.files / 'engine.jar').read_bytes(), b'updated')
        self.assertEqual((updated.files / 'common.jar').read_bytes(), b'unchanged')

    def test_digest_failure_does_not_replace_working_install(self):
        self.fixture.add('client', 'v1.0.0', 2, {'engine.jar': b'first'})
        manifest, bundle = self.fixture.add('client', 'v1.1.0', 3, {'engine.jar': b'second'})
        first, _ = self.store.install(self.offer('client', 'v1.0.0'), 'single')
        at = manifest['files']['engine.jar']['offset']
        data = self.fixture.assets[bundle]
        self.fixture.assets[bundle] = data[:at] + b'X' + data[at + 1:]
        before = set(first.files.parent.parent.iterdir())
        with self.assertRaisesRegex(InstallError, 'SHA-256'):
            self.store.install(self.offer('client', 'v1.1.0'), 'single')
        self.assertEqual(set(first.files.parent.parent.iterdir()), before)
        self.assertEqual(self.store.installed('client', 'single')['v1.0.0'].files, first.files)
        self.assertEqual((first.files / 'engine.jar').read_bytes(), b'first')

    def test_bad_http_ranges_are_rejected(self):
        self.fixture.add('server', 'v1.0.0', 2)
        for bad in ('ignore', 'offset', 'short'):
            with self.subTest(bad=bad):
                self.fixture.bad_range = bad
                with self.assertRaisesRegex(InstallError, 'range|length'):
                    self.store.install(self.offer('server', 'v1.0.0'), 'single')
                self.assertEqual(self.store.installed('server', 'single'), {})

    def test_unexpected_files_in_prior_build_are_not_deleted(self):
        self.fixture.add('server', 'v1.0.0', 2)
        self.fixture.add('server', 'v1.1.0', 3)
        first, _ = self.store.install(self.offer('server', 'v1.0.0'), 'single')
        (first.files / 'manual-world.sav').write_bytes(b'keep me')
        updated, _ = self.store.install(self.offer('server', 'v1.1.0'), 'single')
        self.assertEqual((first.files / 'manual-world.sav').read_bytes(), b'keep me')
        self.assertFalse((updated.files / 'manual-world.sav').exists())

    def test_unsafe_manifest_paths_are_rejected_before_download(self):
        for path in ('../escape', 'x\\escape', '/absolute', 'dir/../escape',
                     'C:/escape', 'dir//escape', 'CON.txt', 'dir/trailing.',
                     'a:b', 'START-client.sh', 'start-client.sh/child', 'jre/other'):
            with self.subTest(path=path):
                self.fixture.add('client', 'v1.0.0', 2, {'JRE/bin/java': b'java', path: b'payload'})
                with self.assertRaises(InstallError):
                    self.store.install(self.offer('client', 'v1.0.0'), 'single')
        self.assertEqual(self.fixture.ranges, [])

    def test_compatibility_uses_protocol_not_version_number(self):
        self.fixture.add('client', 'v1.0.0', 2)
        self.fixture.add('server', 'v1.1.0', 2)
        self.fixture.add('server', 'v1.0.0', 3)
        client, _ = self.store.install(self.offer('client', 'v1.0.0'), 'single')
        matched, _ = self.store.install(self.offer('server', 'v1.1.0'), 'side-by-side')
        mismatch, _ = self.store.install(self.offer('server', 'v1.0.0'), 'side-by-side')
        self.assertIs(compatibility(client, matched), True)
        self.assertIs(compatibility(client, mismatch), False)
        self.assertIsNone(compatibility(client, None))

    @unittest.skipUnless(os.name == 'posix', 'Linux launch fixture')
    def test_play_starts_real_client_and_server_child_processes(self):
        self.fixture.add('client', 'v1.0.0', 2)
        self.fixture.add('server', 'v1.0.0', 2)
        client, _ = self.store.install(self.offer('client', 'v1.0.0'), 'single')
        server, _ = self.store.install(self.offer('server', 'v1.0.0'), 'single')
        for install in (client, server):
            with launch_game(install) as child:
                if install.kind == 'server':
                    child.communicate(b'stop\n', timeout=5)
                self.assertEqual(child.wait(timeout=5), 0)
            suffix = ':shared:54555' if install.kind == 'server' else ''
            self.assertIn(f'{install.kind}:{install.runtime}{suffix}',
                          (install.runtime / 'launcher-output.log').read_text())

    def test_malformed_portable_asset_offers_are_filtered(self):
        self.fixture.catalog['client'] = [{'tag_name': '../bad', 'assets': []},
                                         {'tag_name': 'v1.2.3', 'assets': [{'name': 'legacy.tar.gz'}]}]
        self.fixture.add('client', 'v1.1.0', 2)
        self.assertEqual(list(self.feed.offers('client')), ['v1.1.0'])

    @unittest.skipUnless(os.name == 'posix', 'Linux launch fixture')
    def test_server_creation_options_reach_the_server_process(self):
        self.fixture.add('server', 'v1.0.0', 2)
        server, _ = self.store.install(self.offer('server', 'v1.0.0'), 'single')
        with self.assertRaisesRegex(InstallError, 'supported world size'):
            launch_game(server, world_size='XXL')
        with launch_game(server, world_size='M') as child:
            child.communicate(b'stop\n', timeout=5)
            self.assertEqual(child.returncode, 0)
        self.assertIn('--procedural --world-size=M', (server.runtime / 'launcher-output.log').read_text())


@unittest.skipUnless(os.name == 'posix', 'Linux package permission and link fixture')
class ReleaseAssetsTest(unittest.TestCase):
    def test_embedded_archives_bootstrap_their_own_kind_offline(self):
        from zipfile import ZipFile
        from distribution.launcher.release_assets import write_launcher_zip

        with tempfile.TemporaryDirectory(prefix='launcher-archive-') as tmp:
            root = Path(tmp)
            for kind, script in [('client', CLIENT), ('server', SERVER)]:
                with self.subTest(kind=kind):
                    folder = root / kind
                    package, frozen, output = (folder / part for part in ('stage', 'frozen', 'output'))
                    for path in (package, frozen, output):
                        path.mkdir(parents=True)
                    start = package / f'start-{kind}.sh'
                    start.write_bytes(script)
                    start.chmod(0o755)
                    binary = frozen / f'pokewilds-{kind}-launcher'
                    binary.write_bytes(b'\x7fELF synthetic fixture')
                    binary.chmod(0o755)
                    (frozen / '_internal').mkdir()
                    (frozen / '_internal' / 'libfixture.so').write_bytes(b'fixture')
                    feed, bundle = write_assets(package, output, kind=kind, platform='linux-x64', version='v1.0.0', protocol=2)
                    archive = write_launcher_zip(feed, bundle, frozen, output)
                    label = f'pokewilds-f-{kind}-v1.0.0-linux-x64'
                    extracted = folder / 'extracted'
                    subprocess.run(['unzip', '-q', str(archive), '-d', str(extracted)], check=True)
                    app = extracted / label
                    self.assertTrue(os.access(app / 'launcher' / binary.name, os.X_OK))
                    self.assertEqual({path.name for path in app.iterdir()}, {'launcher', 'versions', 'START-HERE.txt'})
                    store = Store(app, 'linux-x64', portable_kind=kind)
                    version = store.installed(kind, 'side-by-side')['v1.0.0']
                    self.assertEqual(version.files, app / 'versions' / 'v1.0.0' / 'files')
                    self.assertEqual(version.runtime, app / 'versions' / 'v1.0.0' / 'runtime')
                    first, transferred = store.install(store.bundled_offers(kind)['v1.0.0'], 'single')
                    self.assertEqual(transferred, 0)
                    self.assertEqual(first.runtime, app / 'game_data')
                    self.assertEqual((first.files / first.launch).read_bytes(), script)
                    self.assertTrue((version.files / version.launch).is_file())
                    with ZipFile(archive) as entries:
                        self.assertIsNone(entries.testzip())
                    other = 'server' if kind == 'client' else 'client'
                    with self.assertRaises(InstallError):
                        store.slot(other, 'side-by-side', 'v1.0.0')

    def test_portable_single_update_retains_game_data_and_bundled_files(self):
        with tempfile.TemporaryDirectory(prefix='launcher-portable-update-') as tmp:
            root = Path(tmp)
            bundled = root / 'versions' / 'v1.0.0'
            package = bundled / 'files'
            package.mkdir(parents=True)
            launcher = package / 'start-client.sh'
            launcher.write_bytes(CLIENT)
            launcher.chmod(0o755)
            (package / 'engine.jar').write_bytes(b'old')
            release_dir = root / 'updates' / 'v1.0.0'
            release_dir.mkdir(parents=True)
            manifest, _ = write_assets(package, release_dir, kind='client', platform='linux-x64', version='v1.0.0', protocol=2)
            (bundled / 'manifest.json').write_bytes(manifest.read_bytes())
            store = Store(root, portable_kind='client')
            first, _ = store.install(store.bundled_offers('client')['v1.0.0'], 'single')
            first.runtime.mkdir()
            (first.runtime / 'save.sav').write_bytes(b'keep this')
            (first.runtime / 'settings.txt').write_bytes(b'keep those')
            update = root / 'updates' / 'v1.1.0'
            update.mkdir()
            next_package = root / 'component-update'
            next_package.mkdir()
            (next_package / launcher.name).write_bytes(CLIENT)
            (next_package / launcher.name).chmod(0o755)
            (next_package / 'engine.jar').write_bytes(b'new')
            write_assets(next_package, update, kind='client', platform='linux-x64', version='v1.1.0', protocol=2)
            next_offer = DirectoryFeed('linux-x64', update).offers('client')['v1.1.0']
            latest, count = store.install(next_offer, 'single')
            self.assertEqual(count, len(b'new'))
            self.assertEqual(latest.runtime, root / 'game_data')
            self.assertEqual((latest.runtime / 'save.sav').read_bytes(), b'keep this')
            self.assertEqual((latest.runtime / 'settings.txt').read_bytes(), b'keep those')
            self.assertEqual((package / 'engine.jar').read_bytes(), b'old')
            self.assertFalse(first.files.exists())

    def test_packaged_release_loads_from_disk_and_only_changed_bytes_are_read(self):
        with tempfile.TemporaryDirectory(prefix='launcher-assets-') as tmp:
            root = Path(tmp)
            package = root / 'stage'
            package.mkdir()
            launch = package / 'start-client.sh'
            launch.write_bytes(CLIENT)
            launch.chmod(0o755)
            (package / 'runtime').mkdir()
            (package / 'runtime' / 'private.sav').write_bytes(b'private data, not a release file')
            (package / 'alias.sh').symlink_to(launch.name)
            java_man = package / 'jre/man'
            (java_man / 'ja_JP.UTF-8').mkdir(parents=True)
            (java_man / 'ja_JP.UTF-8/java.1').write_text('canonical Java manual')
            (java_man / 'ja').symlink_to('ja_JP.UTF-8', target_is_directory=True)
            store = Store(root / 'install', 'linux-x64')
            feed_dir = root / 'releases'
            for version, engine in [('v1.0.0', b'old'), ('v1.1.0', b'updated')]:
                output = feed_dir / version
                output.mkdir(parents=True)
                (package / 'engine.jar').write_bytes(engine)
                write_assets(package, output, kind='client', platform='linux-x64', version=version, protocol=2)
            offers = DirectoryFeed('linux-x64', feed_dir).offers('client')
            first, _ = store.install(offers['v1.0.0'], 'single')
            first.runtime.mkdir()
            save = first.runtime / 'world.sav'
            save.write_bytes(b'world')
            updated, read_bytes = store.install(offers['v1.1.0'], 'single')
            self.assertEqual(read_bytes, len(b'updated'))
            self.assertEqual(save.read_bytes(), b'world')
            self.assertEqual((updated.files / 'engine.jar').read_bytes(), b'updated')
            self.assertEqual((updated.files / 'alias.sh').read_bytes(), CLIENT)
            self.assertTrue((updated.files / 'jre/man/ja_JP.UTF-8/java.1').is_file())
            self.assertFalse((updated.files / 'jre/man/ja').exists())
            self.assertFalse((updated.files / 'runtime').exists())

    def test_external_and_directory_links_are_not_published(self):
        with tempfile.TemporaryDirectory(prefix='launcher-assets-') as tmp:
            root = Path(tmp)
            package = root / 'stage'
            package.mkdir()
            (package / 'nested').mkdir()
            out = root / 'output'
            out.mkdir()
            outside = root / 'private.txt'
            outside.write_bytes(b'private')
            link = package / 'link'
            for target in (outside, package / 'nested'):
                with self.subTest(target=target):
                    link.symlink_to(target)
                    with self.assertRaisesRegex(ValueError, 'staged regular file'):
                        write_assets(package, out, kind='client', platform='linux-x64', version='v1.0.0', protocol=2)
                    self.assertEqual(list(out.iterdir()), [])
                    link.unlink()


@unittest.skipUnless(os.name == 'posix' and os.environ.get('DISPLAY'), 'requires X11/Tk')
class LauncherWindowTest(unittest.TestCase):
    def test_window_installs_compares_starts_and_stops(self):
        from time import monotonic, sleep
        import tkinter as tk
        from distribution.launcher.launcher import LauncherWindow

        def wait(check):
            deadline = monotonic() + 10
            while not check():
                root.update()
                self.assertLess(monotonic(), deadline, panel.status.get())
                sleep(0.01)
            root.update()

        fixture = FixtureFeed()
        feed = start_fixture(self, fixture)
        fixture.add('client', 'v1.0.0', 2)
        fixture.add('server', 'v1.0.0', 3)
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'Synthetic fixture')
            root = tk.Tk()
            panel = LauncherWindow(root, store, feed)
            try:
                wait(lambda: not panel.busy)
                target_choice = panel.target_choice
                assert target_choice is not None
                for widget in (target_choice, panel.mode_choice, panel.version_choice,
                               panel.install_button, panel.play_button):
                    self.assertTrue(widget.winfo_viewable())
                self.assertIn('disabled', panel.play_button.state())
                panel.check_button.invoke()
                wait(lambda: not panel.busy)
                self.assertIn('mismatch', panel.protocol.get().lower())
                panel.install_button.invoke()
                wait(lambda: not panel.busy)
                self.assertIn('Installed', panel.status.get())
                panel.play_button.invoke()
                wait(lambda: 'exited (0)' in panel.status.get())
                target_choice.current(1)
                target_choice.event_generate('<<ComboboxSelected>>')
                panel.mode_choice.current(1)
                panel.mode_choice.event_generate('<<ComboboxSelected>>')
                root.update()
                panel.install_button.invoke()
                wait(lambda: not panel.busy)
                panel.world.set('test-world')
                panel.port.set('54789')
                self.assertIn('disabled', panel.world_size_choice.state())
                panel.procedural_check.invoke()
                self.assertIn('readonly', panel.world_size_choice.state())
                self.assertNotIn('disabled', panel.world_size_choice.state())
                panel.world_size_choice.set('M')
                panel.play_button.invoke()
                wait(lambda: 'running' in panel.status.get().lower())
                panel.stop_button.invoke()
                wait(lambda: 'exited (0)' in panel.status.get())
                server = store.installed('server', 'single')['v1.0.0']
                log = (server.runtime / 'launcher-output.log').read_text()
                self.assertIn(':test-world:54789', log)
                self.assertIn('--procedural --world-size=M', log)
            finally:
                for child, _ in panel.children.values():
                    if child.poll() is None:
                        child.terminate()
                    child.communicate(timeout=5)
                root.destroy()


if __name__ == '__main__':
    unittest.main()
