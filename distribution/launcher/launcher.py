#!/usr/bin/env python3
"""PokeWilds-F desktop launcher. Run with Python 3.10+ and Tk."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import os
from queue import Empty, Queue
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from .launcher_core import (DirectoryFeed, Feed, InstallError, KINDS, MODES, Store, WORLD_SIZES,
                                host_platform, launch_game, path_info, read_zip_offer, save_entries)
else:
    from launcher_core import (DirectoryFeed, Feed, InstallError, KINDS, MODES, Store, WORLD_SIZES,
                               host_platform, launch_game, path_info, read_zip_offer, save_entries)


class LauncherWindow:
    def __init__(self, root, store, feed):
        self.root, self.store, self.feed = root, store, feed
        fixed = store.portable_kind
        self.kinds = (fixed,) if fixed else KINDS
        self.offers = {kind: store.bundled_offers(kind) for kind in self.kinds}
        self.zip_offers = {kind: {} for kind in self.kinds}
        self.local = {}
        self.selection = {}
        self.protocols = {}
        self.children = {}
        self.stopping = set()
        self.busy = False
        self.messages = Queue()
        self.target = tk.StringVar(root, (fixed or 'client').capitalize())
        self.mode = tk.StringVar(root, 'Side-by-side')
        self.version = tk.StringVar(root)
        self.status = tk.StringVar(root, 'Ready.')
        self.detail = tk.StringVar(root)
        self.protocol = tk.StringVar(root)
        self.world = tk.StringVar(root, 'shared')
        self.port = tk.StringVar(root, '54555')
        self.procedural = tk.BooleanVar(root, False)
        self.world_size = tk.StringVar(root, WORLD_SIZES[0])

        title = f'PokeWilds-F {fixed.capitalize()} Launcher' if fixed else 'PokeWilds-F Launcher'
        root.title(title)
        root.minsize(590, 400)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame = ttk.Frame(root, padding=20)
        frame.grid(sticky='nsew')
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text=title, font=('TkDefaultFont', 16, 'bold')).grid(
            row=0, columnspan=3, sticky='w', pady=(0, 14))
        self.target_choice = None if fixed else self.choice(frame, 1, 'Target', self.target, ('Client', 'Server'))
        self.mode_choice = self.choice(frame, 2, 'Install mode', self.mode, ('Side-by-side', 'Single installation'))
        self.version_choice = self.choice(frame, 3, 'Version', self.version, ())
        if self.target_choice is not None:
            self.target_choice.bind('<<ComboboxSelected>>', self.render)
        self.mode_choice.bind('<<ComboboxSelected>>', self.render)
        self.version_choice.bind('<<ComboboxSelected>>', self.select_version)
        self.refresh_button = ttk.Button(frame, text='Refresh releases', command=self.refresh)
        self.refresh_button.grid(row=3, column=2, padx=(8, 0), sticky='ew')

        ttk.Label(frame, textvariable=self.detail, wraplength=540).grid(
            row=4, columnspan=3, sticky='nw', pady=(12, 6))
        checks = ttk.Frame(frame)
        checks.grid(row=5, columnspan=3, sticky='ew', pady=(0, 8))
        self.check_button = ttk.Button(checks, text='Check compatibility', command=self.check)
        if not fixed:
            self.check_button.pack(side='left', padx=(0, 8))
        ttk.Label(checks, textvariable=self.protocol, wraplength=390).pack(side='left')

        self.options = ttk.Frame(frame)
        self.options.grid(row=6, columnspan=3, sticky='w', pady=(0, 8))
        ttk.Label(self.options, text='World').pack(side='left')
        ttk.Entry(self.options, textvariable=self.world, width=20).pack(side='left', padx=(5, 12))
        ttk.Label(self.options, text='Port').pack(side='left')
        ttk.Entry(self.options, textvariable=self.port, width=8).pack(side='left', padx=5)
        self.procedural_check = ttk.Checkbutton(self.options, text='Procedural (new world)', variable=self.procedural,
                                                command=self.update_world_size)
        self.procedural_check.pack(side='left', padx=(8, 5))
        self.world_size_choice = ttk.Combobox(self.options, textvariable=self.world_size, values=WORLD_SIZES, width=5,
                                              state='disabled')
        self.world_size_choice.pack(side='left')

        actions = ttk.Frame(frame)
        actions.grid(row=7, columnspan=3, sticky='w', pady=(3, 10))
        self.install_button = ttk.Button(actions, text='Install', command=self.install)
        self.play_button = ttk.Button(actions, text='Play', command=self.play)
        self.stop_button = ttk.Button(actions, text='Stop server', command=self.stop)
        for button in (self.install_button, self.play_button, self.stop_button):
            button.pack(side='left', padx=(0, 8))

        tools = ttk.Frame(frame)
        tools.grid(row=8, columnspan=3, sticky='nw', pady=(3, 0))
        self.zip_button = ttk.Button(tools, text='Open update ZIP…', command=self.open_zip)
        self.import_button = ttk.Button(tools, text='Import saves…', command=self.import_saves)
        self.zip_button.pack(side='left', padx=(0, 8))
        self.import_button.pack(side='left')
        frame.rowconfigure(8, weight=1)
        ttk.Separator(frame).grid(row=9, columnspan=3, sticky='ew', pady=(6, 8))
        ttk.Label(frame, textvariable=self.status, wraplength=540).grid(row=10, columnspan=3, sticky='w')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.scan()
        self.render()
        if not fixed:
            self.refresh()
        self.timer = root.after(50, self.poll)

    @staticmethod
    def choice(frame, row, label, variable, values):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=4)
        widget = ttk.Combobox(frame, values=values, textvariable=variable, state='readonly')
        widget.grid(row=row, column=1, sticky='ew', pady=4)
        return widget

    def mode_key(self):
        return MODES[int(self.mode.get() == 'Single installation')]

    def selected(self):
        return self.target.get().lower(), self.mode_key(), self.version.get()

    def scan(self):
        for kind in self.kinds:
            for mode in MODES:
                try:
                    self.local[kind, mode] = self.store.installed(kind, mode)
                except (ValueError, OSError) as exc:
                    self.local[kind, mode] = {}
                    self.status.set(f'Could not read {mode} {kind} installations: {exc}')

    def versions(self, kind, mode):
        return list(dict.fromkeys((*self.local[kind, mode], *self.offers[kind])))

    def desired(self, kind, mode):
        versions = self.versions(kind, mode)
        saved = self.selection.get((kind, mode))
        return saved if saved is not None and saved in versions else next(iter(versions), '')

    def active_child(self, kind, mode, version):
        slot = self.store.slot(kind, mode, version)
        return slot in self.children

    def kind_running(self, kind):
        return any(item.kind == kind for _, item in self.children.values())

    def render(self, event=None):
        kind, mode, _ = self.selected()
        version = self.desired(kind, mode)
        self.version_choice.configure(values=self.versions(kind, mode))
        self.version.set(version)
        active = self.local[kind, mode]
        installed = active.get(version)
        description = ('Keep both versions. Copy saves into the new folder or start fresh.' if mode == 'side-by-side' else
                       'Replace the active build. Saves stay in game_data/ and are backed up before switching.'
                       if self.store.portable_kind else 'Replace the active build and back up saves before switching.')
        label = ('Installed: ' + version if installed else
                 'Current installation: ' + next(iter(active)) if mode == 'single' and active else
                 'Not installed' if version else 'No launcher-ready releases or local installations')
        self.detail.set(f'{label}. {description}')
        if self.store.portable_kind:
            self.protocol.set(f'Multiplayer protocol: {installed.protocol}' if installed else '')
        else:
            self.describe_compatibility(mode)
        for widget in (self.target_choice, self.mode_choice, self.version_choice):
            if widget is not None:
                widget.configure(state='disabled' if self.busy else 'readonly')
        running = bool(version) and self.active_child(kind, mode, version)
        slot = self.store.slot(kind, mode, version) if version else None
        writable = not self.busy and not self.kind_running(kind)
        self.refresh_button.configure(state='disabled' if self.busy else 'normal')
        self.check_button.configure(state='normal' if not self.busy and not self.store.portable_kind
                                    and all(self.desired(k, mode) for k in KINDS) else 'disabled')
        updating_zip = version in self.zip_offers[kind]
        self.install_button.configure(
            text=('Apply ZIP update' if installed and updating_zip else 'Verify / Repair' if installed else
                  'Replace current build' if mode == 'single' and active else
                  'Install in new folder' if mode == 'side-by-side' and active else 'Install'),
            state='normal' if writable and version in self.offers[kind] else 'disabled')
        self.zip_button.configure(state='normal' if writable else 'disabled')
        self.import_button.configure(state='normal' if writable and installed else 'disabled')
        self.play_button.configure(text='Start server' if kind == 'server' else 'Play',
                                   state='normal' if not self.busy and installed and not running else 'disabled')
        if kind == 'server':
            self.options.grid()
            self.stop_button.pack(side='left', padx=(0, 8))
            self.stop_button.configure(state='normal' if running and slot not in self.stopping else 'disabled')
        else:
            self.options.grid_remove()
            self.stop_button.pack_forget()

    def select_version(self, event=None):
        kind, mode, version = self.selected()
        self.selection[kind, mode] = version
        self.render()

    def update_world_size(self):
        self.world_size_choice.configure(state='readonly' if self.procedural.get() else 'disabled')

    def describe_compatibility(self, mode):
        versions = [self.desired(kind, mode) for kind in KINDS]
        pair = []
        for kind, version in zip(KINDS, versions):
            item = self.local[kind, mode].get(version)
            offer = self.offers[kind].get(version)
            pair.append(item.protocol if item else self.protocols.get(offer))
        if all(versions):
            client, server = (str(p) if p is not None else '?' for p in pair)
            result = ('Match' if pair[0] == pair[1] else 'Mismatch') if None not in pair else 'Not checked'
            self.protocol.set(f'{result} — Client {versions[0]} (protocol {client}) / '
                              f'Server {versions[1]} (protocol {server})')
        else:
            self.protocol.set('Select a client and server version in this mode to compare.')

    def submit(self, work, done, initial):
        if self.busy:
            return
        self.busy = True
        self.handle_result = done
        self.status.set(initial)
        self.render()
        messages = self.messages
        def worker():
            try:
                messages.put(('success', work(lambda text: messages.put(('progress', text)))))
            except Exception as exc:
                messages.put(('error', str(exc)))
        Thread(target=worker, daemon=True).start()

    def refresh(self):
        feed = self.feed
        kinds = self.kinds
        def work(progress):
            offers, errors = {}, []
            for kind in kinds:
                progress(f'Looking up {kind} releases…')
                try:
                    offers[kind] = feed.offers(kind)
                except Exception as exc:
                    errors.append(f'{kind}: {exc}')
            return offers, errors
        def done(result):
            offers, errors = result
            for kind, remote in offers.items():
                self.offers[kind] = {**self.store.bundled_offers(kind), **remote, **self.zip_offers[kind]}
            self.protocols.clear()
            self.scan()
            if errors:
                self.status.set('Release lookup failed for ' + '; '.join(errors) + '. Local versions can still play.')
            elif not any(offers.values()):
                self.status.set('No compatible updates found. Installed versions can still play.')
            else:
                self.status.set('Release list updated.')
        self.submit(work, done, 'Checking release feeds…')

    def check(self):
        mode = self.mode_key()
        offers = []
        for kind in KINDS:
            version = self.desired(kind, mode)
            offer = self.offers[kind].get(version)
            if offer is not None and version not in self.local[kind, mode]:
                offers.append(offer)
        def work(_progress):
            return {offer: offer.manifest()['protocol'] for offer in offers}
        def done(result):
            self.protocols.update(result)
            self.status.set('Release protocols checked. A match does not guarantee save compatibility.')
        self.submit(work, done, 'Checking multiplayer protocols…')

    def open_zip(self):
        kind, _, _ = self.selected()
        path = filedialog.askopenfilename(parent=self.root, title=f'Choose a trusted {kind} update ZIP',
                                          filetypes=[('PokeWilds-F ZIP', '*.zip')])
        if not path:
            return
        target = self.store.target
        def work(_progress):
            return read_zip_offer(path, kind, target)
        def done(offer):
            self.zip_offers[kind][offer.version] = offer
            self.offers[kind][offer.version] = offer
            for mode in MODES:
                self.selection[kind, mode] = offer.version
            self.status.set(f'{offer.version} ZIP loaded. Choose an install mode, then install the update.')
        self.submit(work, done, 'Checking update ZIP…')

    def import_saves(self):
        kind, mode, version = self.selected()
        item = self.local[kind, mode].get(version)
        if self.kind_running(kind) or item is None:
            return
        if not self.store.can_import(item.runtime):
            self.status.set('This installation already has data. Choose an empty version or install in a new folder.')
            return
        source = filedialog.askdirectory(parent=self.root, mustexist=True,
                                         title='Choose old installation, game_data, or runtime folder')
        if not source or not messagebox.askokcancel('Copy saves',
                f'Copy saves and settings into:\n{item.runtime}\n\n'
                'Close any game or server using these files first. The original folder stays untouched.', parent=self.root):
            return
        store = self.store
        def work(_progress):
            return store.import_saves(source, item)
        def done(count):
            self.status.set(f'Copied {count} save or settings entries; originals were kept.')
        self.submit(work, done, 'Copying saves and settings…')

    def install(self):
        kind, mode, version = self.selected()
        if self.kind_running(kind):
            return
        offer = self.offers[kind][version]
        store = self.store
        installs = self.local[kind, mode]
        current = installs.get(version) or (next(iter(installs.values()), None) if mode == 'single' else None)
        other_mode = 'single' if mode == 'side-by-side' else 'side-by-side'
        candidates = [*installs.values(), *self.local[kind, other_mode].values()]
        previous = current or next(iter(candidates), None)
        copy_from = None
        if current and (current.version != version or version in self.zip_offers[kind]):
            if not messagebox.askokcancel('Update this installation',
                    f'Apply {version} to this installation? Saves stay in place. The launcher backs up '
                    'existing saves before activating a different build. Close other instances first.', parent=self.root):
                return
        elif current is None:
            runtime = store.runtime_path(store.slot(kind, mode, version), mode)
            if store.can_import(runtime):
                for candidate in candidates:
                    try:
                        if save_entries(candidate.runtime):
                            previous = candidate
                            break
                    except (ValueError, OSError):
                        continue
                try:
                    has_saves = previous is not None and bool(save_entries(previous.runtime))
                except (ValueError, OSError):
                    has_saves = False
                if has_saves and previous is not None:
                    copy = messagebox.askyesnocancel('Copy saves into the new installation?',
                        f'Copy saves and settings from {previous.version}?\n{previous.runtime}\n\n'
                        'Yes: copy and keep the originals. No: start fresh. Close other instances before copying.',
                        parent=self.root)
                    if copy is None:
                        return
                    if copy:
                        copy_from = previous.runtime
        def work(progress):
            return store.install(offer, mode, progress, previous=previous, copy_from=copy_from)
        def done(result):
            _, size = result
            self.scan()
            self.selection[kind, mode] = version
            copied = ' Saves copied; originals kept.' if copy_from is not None else ''
            self.status.set(f'Installed {kind} {version}. Downloaded {size:,} file bytes.{copied}')
        self.submit(work, done, 'Preparing installation…')

    def play(self):
        kind, mode, version = self.selected()
        try:
            item = self.store.current(kind, mode, version)
            if item is None or item.version != version:
                raise InstallError('The selected version is no longer installed.')
            size = self.world_size.get() if kind == 'server' and self.procedural.get() else None
            child = launch_game(item, self.world.get(), self.port.get(), world_size=size)
        except (ValueError, OSError) as exc:
            self.status.set(f'Could not launch {kind}: {exc}')
            return
        self.children[self.store.slot(kind, mode, version)] = child, item
        self.status.set(f'{kind.capitalize()} {version} is running (PID {child.pid}). '
                        f'Log: {item.runtime / "launcher-output.log"}')
        self.render()

    def stop(self):
        kind, mode, version = self.selected()
        slot = self.store.slot(kind, mode, version)
        child, _ = self.children[slot]
        try:
            child.stdin.write(b'stop\n')
            child.stdin.flush()
        except OSError as exc:
            self.status.set(f'Could not request a server stop: {exc}')
        else:
            self.stopping.add(slot)
            self.status.set('Server stop requested. Waiting for the world to save…')
        self.render()

    def poll(self):
        # A worker never keeps a Tk widget, variable or bound UI callback.
        changed = False
        for _ in range(100):
            try:
                event, value = self.messages.get_nowait()
            except Empty:
                break
            if event == 'progress':
                self.status.set(value)
            else:
                self.busy = False
                changed = True
                if event == 'success' and self.handle_result is not None:
                    self.handle_result(value)
                elif event == 'error':
                    self.status.set(f'Operation failed: {value}')
                self.handle_result = None
        for slot, (child, item) in list(self.children.items()):
            code = child.poll()
            if code is not None:
                if child.stdin:
                    child.stdin.close()
                del self.children[slot]
                self.stopping.discard(slot)
                changed = True
                if not self.busy:
                    self.status.set(f'{item.kind.capitalize()} {item.version} exited ({code}). '
                                    f'Log: {item.runtime / "launcher-output.log"}')
        if changed:
            self.render()
        self.timer = self.root.after(50, self.poll)

    def close(self):
        if self.busy or self.children:
            self.status.set('Wait for the current operation, close the game, or stop the server before exiting.')
        else:
            self.root.after_cancel(self.timer)
            self.root.destroy()


def default_root():
    if os.name == 'nt':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'PokeWilds-F'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'pokewilds-f-launcher'


@contextmanager
def exclusive_root(path):
    """Keep a second launcher from changing a running installation in this root."""
    path.mkdir(parents=True, exist_ok=True)
    file = path / '.launcher.lock'
    try:
        path_info(file)
    except FileNotFoundError:
        pass
    with file.open('a+b') as lock:
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise InstallError(f'Another launcher is already using {path}.') from exc
        yield


def main(fixed_kind=None):
    packaged = fixed_kind is not None and getattr(sys, 'frozen', False)
    install_root = Path(sys.executable).resolve().parents[1] if packaged else default_root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=install_root, help='installation and runtime data directory')
    parser.add_argument('--release-dir', type=Path, help='read staged release assets from this folder instead of GitHub')
    args = parser.parse_args()
    try:
        target = host_platform()
        store = Store(args.root, target, portable_kind=fixed_kind)
        with exclusive_root(store.root):
            root = tk.Tk()
            feed = DirectoryFeed(target, args.release_dir) if args.release_dir else Feed(target)
            LauncherWindow(root, store, feed)
            root.mainloop()
    except (ValueError, OSError, tk.TclError) as exc:
        print(f'PokeWilds-F Launcher: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
