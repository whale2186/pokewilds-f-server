"""Compare the solo and LAN reflection passes in a hidden desktop game window."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get('DISPLAY'), 'requires an X11 display with OpenGL')
class ReflectionTest(unittest.TestCase):
    def test_lan_reflections_match_solo(self):
        build = subprocess.run([str(ROOT / 'scripts/dev.sh'), 'build'], capture_output=True, text=True, timeout=120)
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
        jdk = Path(os.environ.get('JAVA_HOME', '/usr/lib/jvm/java-11-openjdk')) / 'bin'
        env = {key: value for key, value in os.environ.items() if key != 'WAYLAND_DISPLAY'}
        with tempfile.TemporaryDirectory(prefix='reflect-', dir=ROOT / 'build') as tmp:
            cp = os.pathsep.join(map(str, (tmp, ROOT / 'build/pokewilds-engine.jar', ROOT / 'vendor/runtime-deps.jar')))
            compile_test = subprocess.run([str(jdk / 'javac'), '--release', '8', '-cp', cp, '-d', tmp,
                                           str(ROOT / 'tests/java/LanReflectionE2E.java')], capture_output=True, text=True, timeout=30)
            self.assertEqual(compile_test.returncode, 0, compile_test.stdout + compile_test.stderr)
            result = subprocess.run([str(jdk / 'java'), '-Djava.io.tmpdir=' + tmp, '-cp', cp, 'com.pkmngen.game.LanReflectionE2E'],
                                    env=env, cwd=tmp, capture_output=True, text=True, timeout=40)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS LAN avatar reflections match solo framebuffer pixels', result.stdout)
