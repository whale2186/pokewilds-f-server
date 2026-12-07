#!/usr/bin/env python3
"""Build portable client/server ZIPs using explicit inputs, never a workspace snapshot."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from distribution.launcher.launcher_core import launch_name
from distribution.launcher.release_assets import updater_binary_name, write_assets, write_updater_zip


def sha(path):
    with path.open('rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024*1024), b''): digest.update(block)
        return digest.hexdigest()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', required=True)
    parser.add_argument('--kind', choices=('client', 'server', 'both'), default='both')
    parser.add_argument('--skip-build', action='store_true')
    parser.add_argument('--output-dir', type=Path, default=ROOT/'build/releases',
                        help='Parent directory for the versioned build output')
    parser.add_argument('--platform', choices=('portable','windows-x64','linux-x64','android','android-tv','all'), default='portable')
    parser.add_argument('--updater-dir', type=Path,
                        help='Embed standalone updater binaries from this directory in Linux x64 ZIPs')
    args = parser.parse_args()
    if not re.fullmatch(r'v\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?', args.version):
        parser.error('Expected version such as v0.1.0')
    if args.updater_dir is not None:
        if args.platform != 'linux-x64':
            parser.error('--updater-dir requires --platform linux-x64')
        args.updater_dir = args.updater_dir.resolve(strict=True)
        for kind in ('client', 'server') if args.kind == 'both' else (args.kind,):
            binary = args.updater_dir / updater_binary_name(kind)
            if not binary.is_file():
                parser.error(f'Missing updater binary: {binary}')
    output = args.output_dir.resolve()/args.version
    output.mkdir(parents=True, exist_ok=True)
    if args.platform in ('android', 'android-tv'):
        subprocess.run(['./gradlew', ':android:assembleRelease'], cwd=ROOT, check=True)
        apk_source = ROOT / 'android/build/outputs/apk/release/android-release.apk'
        names = ['android', 'android-tv'] if args.platform == 'all' else [args.platform]
        for name in names:
            apk_target = output / f'pokewilds-f-{args.version}-{name}.apk'
            shutil.copy2(apk_source, apk_target)
            checksum = Path(str(apk_target) + '.sha256')
            checksum.write_text(sha(apk_target) + '  ' + apk_target.name + '\n', encoding='ascii')
            print(f'{apk_target} ({apk_target.stat().st_size:,} bytes)', flush=True)
        return
    if not args.skip_build:
        subprocess.run(['bash', str(ROOT/'scripts/dev.sh'), 'build'], check=True)
    deps = ROOT/'vendor/runtime-deps.jar'
    if not deps.is_file(): deps = ROOT/'lib/runtime-deps.jar'
    engine = ROOT/'build/pokewilds-engine.jar'
    if not deps.is_file() or not engine.is_file():
        raise SystemExit('Missing engine/runtime JAR; obtain matching runtime dependencies and build first')
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=ROOT))
    java_home = os.environ.get('JAVA_HOME')
    java = str(Path(java_home)/'bin/java') if java_home else 'java'
    classpath = os.pathsep.join(map(str, (engine, deps)))
    def read_protocol(main):
        return int(subprocess.check_output([java, '-cp', classpath, main, '--protocol-version'], text=True).strip())
    protocol = read_protocol('com.pkmngen.game.desktop.DesktopLauncher')
    if protocol != read_protocol('com.pkmngen.game.DedicatedServer'):
        raise SystemExit('Client and dedicated server report different LAN protocol versions')
    kinds = ('client', 'server') if args.kind == 'both' else (args.kind,)
    platforms=('windows-x64','linux-x64') if args.platform=='all' else (args.platform,)
    runtimes=json.loads((ROOT/'distribution/java-runtimes.json').read_text()) if args.platform!='portable' else {}
    for kind,platform in ((kind,platform) for kind in kinds for platform in platforms):
        name = 'pokewilds-f' if kind == 'client' else 'pokewilds-f-server'
        folder=name if platform=='portable' else name+'-'+platform
        package = output/folder
        if package.exists():
            raise SystemExit(f'{package} already exists; select a fresh output/version or remove the previous staging directory explicitly')
        (package/'lib').mkdir(parents=True)
        shutil.copy2(engine, package/'lib/pokewilds-engine.jar')
        shutil.copy2(deps, package/'lib/runtime-deps.jar')
        for file in (ROOT/'distribution'/kind).iterdir():
            if file.is_file() and (platform=='portable' or file.suffix==('.bat' if platform=='windows-x64' else '.sh')):
                shutil.copy2(file, package/file.name)
        if platform!='portable':
            launch = launch_name(kind, platform)
            runtime=ROOT/'downloads/platform-jre/extracted'/platform/'jre'
            if not runtime.exists(): raise SystemExit('Run python3 scripts/fetch-java-runtimes.py first')
            shutil.copytree(runtime,package/'jre',symlinks=True)
            if platform=='windows-x64':
                compile_command=['x86_64-w64-mingw32-gcc','-O2','-Wall','-Wextra','-Werror','-municode','-static']
                compile_command+=['-mwindows'] if kind=='client' else ['-DSERVER']
                compile_command += [str(ROOT/'distribution/windows/launcher.c'),'-lshell32','-o',str(package/launch)]
                subprocess.run(compile_command,check=True)
            else:
                (package/launch).chmod(0o755)
            (package/'START-HERE.txt').write_text('PokeWilds-F '+args.version+' ('+platform+')\n\nExtract the entire archive and run '+launch+'.\nJava 11 is bundled under jre/. Keep jre/, lib/ and the launcher together.\nSettings and saves go in runtime/; preserve it when upgrading.\nSee README.md and CREDITS.md.\n',encoding='utf-8')
        shutil.copy2(ROOT/('README.md' if kind == 'client' else 'docs/SERVER.md'), package/'README.md')
        for file in ('CREDITS.md','THIRD-PARTY-NOTICES.md'):
            shutil.copy2(ROOT/file, package/file)
        (package/'docs').mkdir()
        if (ROOT/'docs/screenshots').is_dir(): shutil.copytree(ROOT/'docs/screenshots',package/'docs/screenshots')
        shutil.copy2(ROOT/'docs/MULTIPLAYER.md',package/'docs/MULTIPLAYER.md')
        if kind == 'client':
            (package/'config').mkdir()
            settings = ROOT/'vendor/pokewilds-v0.8.11-otherplatforms/settings.txt'
            if settings.exists(): shutil.copy2(settings, package/'config/settings.txt')
            else:
                (package/'config/settings.txt').write_text('keyboard-A=Z\nkeyboard-B=X\nkeyboard-Left=Left\nkeyboard-Right=Right\nkeyboard-Up=Up\nkeyboard-Down=Down\nkeyboard-Start=Enter\nkeyboard-L=C\nkeyboard-R=V\nmuteMusic=false\nzoom=1.0\n',encoding='utf-8')
        manifest = {'project':name,'version':args.version,'base_version':'PokeWilds v0.8.11',
                    'source_commit':revision,'source_dirty':dirty,'upstream':'https://github.com/SheerSt/pokewilds',
                    'lan_protocol':protocol,'java':'11','platform':platform,'bundled_java':runtimes.get(platform),'engine_sha256':sha(engine),'runtime_sha256':sha(deps)}
        (package/'release.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
        archive = None
        if platform != 'portable':
            feed, bundle = write_assets(package, output, kind=kind, platform=platform, version=args.version, protocol=protocol)
            print(f'{feed} and {bundle} ({bundle.stat().st_size:,} payload bytes)', flush=True)
            if args.updater_dir is not None:
                archive = write_updater_zip(feed, bundle, args.updater_dir / updater_binary_name(kind), output)
        if archive is None:
            suffix='.tar.gz' if platform=='linux-x64' else '.zip'
            archive=output/(name+'-'+args.version+('' if platform=='portable' else '-'+platform)+suffix)
            if suffix=='.tar.gz':
                with tarfile.open(archive,'w:gz',compresslevel=6) as tar: tar.add(package,arcname=folder)
            else:
                with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as zip_file:
                    for file in sorted(package.rglob('*')):
                        if file.is_file(): zip_file.write(file,file.relative_to(output))
        checksum=Path(str(archive)+'.sha256')
        checksum.write_text(sha(archive)+'  '+archive.name+'\n',encoding='ascii')
        print(f'{archive} ({archive.stat().st_size:,} bytes)',flush=True)

if __name__ == '__main__': main()
