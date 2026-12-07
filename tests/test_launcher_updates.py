"""Exercise portable updates and save migration without a live release feed."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from distribution.launcher.launcher_core import DirectoryFeed, InstallError, Store
from distribution.launcher.release_assets import write_assets


class SmartUpdateTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='pw-smart-update-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = Store(self.root / 'install', portable_kind='client')

    def release(self, version, engine, kind='client'):
        package = self.root / ('stage-' + kind + '-' + version)
        package.mkdir()
        start = package / f'start-{kind}.sh'
        start.write_text('#!/bin/sh\nexit 0\n')
        start.chmod(0o755)
        (package / 'engine.jar').write_bytes(engine)
        (package / 'shared.jar').write_bytes(b'shared')
        output = self.root / 'feed' / kind / version
        output.mkdir(parents=True)
        feed, _ = write_assets(package, output, kind=kind, platform='linux-x64', version=version, protocol=2)
        offer = DirectoryFeed('linux-x64', output).offers(kind)[version]
        return offer, package, feed

    def seed_runtime(self, runtime, value=b'original'):
        world = runtime / 'island.sav'
        world.mkdir(parents=True)
        (world / 'game.json.zip').write_bytes(value)
        (world / 'coop-world-id.txt').write_text('world-id')
        (runtime / 'island.sav.zip').write_bytes(value)
        (runtime / 'coop-profile.txt').write_text('profile-id')
        (runtime / 'coop-player-world-profile.json.zip').write_bytes(value)
        (runtime / 'settings.txt').write_text('my controls')
        (runtime / 'servers.json').write_text('[]')
        (runtime / 'launcher-output.log').write_text('not a save')

    def test_single_update_backs_up_saves_and_keeps_game_data(self):
        first, _, _ = self.release('v1.0.0', b'old')
        newer, _, _ = self.release('v1.1.0', b'new')
        item, _ = self.store.install(first, 'single')
        self.seed_runtime(item.runtime)
        updated, transferred = self.store.install(newer, 'single')
        self.assertEqual(updated.runtime, self.store.root / 'game_data')
        self.assertEqual(transferred, len(b'new'))
        self.assertEqual((item.runtime / 'island.sav/game.json.zip').read_bytes(), b'original')
        backups = list((self.store.root / 'save_backups/client').iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / 'island.sav/coop-world-id.txt').read_text(), 'world-id')
        self.assertEqual((backups[0] / 'coop-player-world-profile.json.zip').read_bytes(), b'original')
        self.assertFalse((backups[0] / 'launcher-output.log').exists())
        self.store.install(newer, 'single')
        self.assertEqual(list((self.store.root / 'save_backups/client').iterdir()), backups)

    def test_side_by_side_reuses_files_and_copies_a_save_without_moving_it(self):
        first, _, _ = self.release('v1.0.0', b'old')
        newer, _, _ = self.release('v1.1.0', b'new')
        item, _ = self.store.install(first, 'side-by-side')
        self.seed_runtime(item.runtime)
        updated, transferred = self.store.install(newer, 'side-by-side', previous=item, copy_from=item.runtime)
        self.assertEqual(transferred, len(b'new'))
        self.assertNotEqual(updated.runtime, item.runtime)
        self.assertEqual((updated.runtime / 'settings.txt').read_text(), 'my controls')
        self.assertFalse((updated.runtime / 'launcher-output.log').exists())
        (updated.runtime / 'island.sav/game.json.zip').write_bytes(b'new progress')
        self.assertEqual((item.runtime / 'island.sav/game.json.zip').read_bytes(), b'original')
        self.assertEqual(set(self.store.installed('client', 'side-by-side')), {'v1.0.0', 'v1.1.0'})

    def test_import_conflict_or_symlink_preserves_both_sides(self):
        offer, _, _ = self.release('v1.0.0', b'old')
        item, _ = self.store.install(offer, 'single')
        self.seed_runtime(item.runtime, b'existing')
        source = self.root / 'old-install/runtime'
        self.seed_runtime(source)
        with self.assertRaisesRegex(InstallError, 'already contains'):
            self.store.import_saves(self.root / 'old-install', item)
        self.assertEqual((item.runtime / 'island.sav/game.json.zip').read_bytes(), b'existing')
        second, _, _ = self.release('v1.1.0', b'new')
        item2, _ = self.store.install(second, 'side-by-side')
        (source / 'linked.sav').symlink_to(item.runtime / 'island.sav', target_is_directory=True)
        with self.assertRaisesRegex(InstallError, 'link'):
            self.store.import_saves(source, item2)
        self.assertFalse(item2.runtime.exists())
        self.assertTrue((source / 'island.sav').is_dir())

    def test_failed_update_never_copies_data_or_switches_the_build(self):
        first, _, _ = self.release('v1.0.0', b'old')
        newer, _, _ = self.release('v1.1.0', b'new')
        item, _ = self.store.install(first, 'single')
        source = self.root / 'manual'
        self.seed_runtime(source)
        newer.bundle_url.write_bytes(b'bad')
        with self.assertRaises(InstallError):
            self.store.install(newer, 'single', copy_from=source)
        current = self.store.current('client', 'single')
        assert current is not None
        self.assertEqual(current.files, item.files)
        self.assertFalse(item.runtime.exists())
        self.assertTrue((source / 'island.sav').exists())

    def update_zip(self, *, corrupt=False):
        _, package, manifest = self.release('v1.1.0', b'new')
        archive = self.root / 'update.zip'
        prefix = 'pokewilds-f-client-v1.1.0-linux-x64/versions/v1.1.0'
        with ZipFile(archive, 'w') as zip_file:
            zip_file.write(manifest, prefix + '/manifest.json')
            for path in package.iterdir():
                if corrupt and path.name == 'engine.jar':
                    zip_file.writestr(f'{prefix}/files/{path.name}', b'bad')
                else:
                    zip_file.write(path, f'{prefix}/files/{path.name}')
            zip_file.writestr('pokewilds-f-client-v1.1.0-linux-x64/launcher/ignored', b'do not copy')
        return archive

    def test_offline_zip_uses_only_versioned_payload_and_rejects_wrong_kind(self):
        from distribution.launcher.launcher_core import read_zip_offer
        first, _, _ = self.release('v1.0.0', b'old')
        item, _ = self.store.install(first, 'single')
        self.seed_runtime(item.runtime)
        archive = self.update_zip()
        with self.assertRaises(InstallError):
            read_zip_offer(archive, 'server', 'linux-x64')
        offer = read_zip_offer(archive, 'client', 'linux-x64')
        updated, transferred = self.store.install(offer, 'single')
        self.assertEqual(transferred, 0)
        self.assertEqual((updated.files / 'engine.jar').read_bytes(), b'new')
        self.assertFalse((updated.files / 'launcher').exists())
        self.assertEqual((updated.runtime / 'island.sav/game.json.zip').read_bytes(), b'original')

    def test_same_length_corrupt_zip_cannot_activate_or_create_a_backup(self):
        from distribution.launcher.launcher_core import read_zip_offer
        first, _, _ = self.release('v1.0.0', b'old')
        item, _ = self.store.install(first, 'single')
        self.seed_runtime(item.runtime)
        offer = read_zip_offer(self.update_zip(corrupt=True), 'client', 'linux-x64')
        with self.assertRaisesRegex(InstallError, 'SHA-256'):
            self.store.install(offer, 'single')
        self.assertEqual(self.store.current('client', 'single'), item)
        self.assertFalse((self.store.root / 'save_backups').exists())

    def test_earlier_zip_root_can_be_imported_but_ambiguous_sources_are_refused(self):
        first, _, _ = self.release('v1.0.0', b'old')
        item, _ = self.store.install(first, 'single')
        old = self.root / 'earlier extraction'
        self.seed_runtime(old / 'versions/v0.9.0/runtime')
        self.seed_runtime(old / 'game_data', b'other progress')
        with self.assertRaisesRegex(InstallError, 'Several save folders'):
            self.store.import_saves(old, item)
        self.assertFalse(item.runtime.exists())
        count = self.store.import_saves(old / 'versions/v0.9.0/runtime', item)
        self.assertGreater(count, 0)
        self.assertEqual((item.runtime / 'island.sav/game.json.zip').read_bytes(), b'original')

    @unittest.skipUnless(os.environ.get('DISPLAY'), 'requires X11/Tk')
    def test_update_buttons_preserve_selection_and_offer_copy_or_replace(self):
        from time import monotonic, sleep
        import tkinter as tk
        from distribution.launcher.launcher import LauncherWindow

        first, _, _ = self.release('v1.0.0', b'old')
        for mode in ('side-by-side', 'single'):
            item, _ = self.store.install(first, mode)
            self.seed_runtime(item.runtime)
        archive = self.update_zip()
        root = tk.Tk()
        panel = LauncherWindow(root, self.store, None)

        def wait():
            deadline = monotonic() + 5
            while panel.busy:
                root.update()
                self.assertLess(monotonic(), deadline, panel.status.get())
                sleep(0.01)
            root.update()

        try:
            root.update()
            self.assertTrue(panel.zip_button.winfo_viewable())
            self.assertTrue(panel.import_button.winfo_viewable())
            with patch('tkinter.filedialog.askopenfilename', return_value=str(archive)):
                panel.zip_button.invoke()
                wait()
            self.assertEqual(panel.version.get(), 'v1.1.0')
            self.assertEqual(panel.install_button.cget('text'), 'Install in new folder')
            with patch('tkinter.messagebox.askyesnocancel', return_value=True) as prompt:
                panel.install_button.invoke()
                wait()
                prompt.assert_called_once()
            item = self.store.current('client', 'side-by-side', 'v1.1.0')
            assert item is not None
            self.assertTrue((item.runtime / 'island.sav/game.json.zip').is_file())
            panel.mode_choice.current(1)
            panel.mode_choice.event_generate('<<ComboboxSelected>>')
            root.update()
            self.assertEqual(panel.version.get(), 'v1.1.0')
            self.assertEqual(panel.install_button.cget('text'), 'Replace current build')
            with patch('tkinter.messagebox.askokcancel', return_value=True) as prompt:
                panel.install_button.invoke()
                wait()
                prompt.assert_called_once()
            self.assertEqual(list(self.store.installed('client', 'single')), ['v1.1.0'])
            self.assertTrue((self.store.root / 'game_data/island.sav/game.json.zip').is_file())
            self.assertEqual(len(list((self.store.root / 'save_backups/client').iterdir())), 1)
        finally:
            panel.close()
