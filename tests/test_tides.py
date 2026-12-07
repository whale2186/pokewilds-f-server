"""Dedicated clock and saved shoreline behavior on disposable worlds."""
from pathlib import Path
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


class TideTest(unittest.TestCase):
    def test_land_tides_match_solo_clock_and_persist(self):
        subprocess.run([str(ROOT / "scripts/dev.sh"), "build"], check=True, capture_output=True)
        java = Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/java-11-openjdk")) / "bin/java"
        cp = os.pathsep.join(str(ROOT / f) for f in ("build/pokewilds-engine.jar", "vendor/runtime-deps.jar"))
        with tempfile.TemporaryDirectory(prefix="tide-world-", dir=ROOT / "build") as tmp:
            run = Path(tmp)
            world = run / "test.sav"
            world.mkdir()
            save = world / "dedicated-state.json.zip"
            meta = {"worldId": "test", "worldUid": "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee", "dedicated": True,
                    "mapId": "0,0", "timeOfDay": "day", "dayTimer": 13030, "bottomLeft": 0,
                    "topRight": 1048592, "edges": [0], "spawn": 0, "interiorIndex": 0, "routes": {}}
            tidal = {"pos": 0, "tileName": "sand3_tidalwater", "tileNameUpper": "", "interiorIndex": -1,
                     "items": {"log": 2}, "message": "preserve this"}
            dry = {"pos": 1048592, "tileName": "sand3", "tileNameUpper": "", "interiorIndex": -1}
            interior = dict(tidal, interiorIndex=0)
            resources = {"clock": json.dumps({"timeOfDay": "day", "dayTimer": 13030}),
                         "tile:-1:0:0": json.dumps(tidal), "tile:-1:16:16": json.dumps(dry),
                         "tile:0:0:0": json.dumps(interior)}
            def write_state(state):
                with zipfile.ZipFile(save, "w") as archive:
                    archive.writestr("data.json", json.dumps(state))

            write_state({"world": meta, "players": {}, "resources": resources})
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = str(probe.getsockname()[1])

            def contents():
                with zipfile.ZipFile(save) as archive:
                    return {key: json.loads(value) for key, value in json.loads(archive.read("data.json"))["resources"].items()}

            for stage in ("natural", "restart", "late-day"):
                if stage == "late-day":
                    with zipfile.ZipFile(save) as archive:
                        state = json.loads(archive.read("data.json"))
                    state["resources"]["clock"] = json.dumps({"timeOfDay": "day", "dayTimer": 5030})
                    write_state(state)
                log = run / f"{stage}.log"
                with log.open("w") as stream:
                    proc = subprocess.Popen([str(java), "-Djava.awt.headless=true", "-cp", cp,
                                             "com.pkmngen.game.DedicatedServer", "test", port], cwd=tmp,
                                            stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT, text=True)
                    stdin = proc.stdin
                    assert stdin is not None
                    try:
                        def wait(marker, count=1):
                            deadline = time.monotonic() + 8
                            while time.monotonic() < deadline:
                                text = log.read_text()
                                if text.count(marker) >= count:
                                    return
                                if proc.poll() is not None:
                                    break
                                time.sleep(.02)
                            self.fail(log.read_text())

                        def command(line, pipe=stdin):
                            pipe.write(line + "\n")
                            pipe.flush()

                        def verify_tide(expected, marker_count):
                            deadline = time.monotonic() + 5
                            saved = contents()
                            while time.monotonic() < deadline:
                                command("save")
                                wait("World saved", marker_count)
                                marker_count += 1
                                saved = contents()
                                if saved["tile:-1:0:0"]["tileName"] == expected:
                                    self.assertEqual(saved["tile:-1:0:0"]["items"], tidal["items"])
                                    self.assertEqual(saved["tile:-1:0:0"]["message"], tidal["message"])
                                    self.assertEqual(saved["tile:-1:16:16"]["tileName"], dry["tileName"])
                                    self.assertEqual(saved["tile:0:0:0"]["tileName"], interior["tileName"])
                                    return marker_count
                                time.sleep(.1)
                            self.fail(f"expected tide {expected}, got {saved['tile:-1:0:0']['tileName']}")

                        wait("DEDICATED_READY")
                        if stage == "natural":
                            count = verify_tide("sand3_tidaloff", 1)  # skips over the exact 13000 frame
                            command("time day")
                            wait("Time set to day")
                            count = verify_tide("sand3_tidalwater", count)
                            command("time night")
                            wait("Time set to night")
                            verify_tide("sand3_tidaloff", count)
                        elif stage == "restart":
                            self.assertEqual(contents()["tile:-1:0:0"]["tileName"], "sand3_tidaloff")
                        else:
                            verify_tide("sand3_tidalwater", 1)  # 5000 on a day clock is high, not low
                        command("stop")
                        self.assertEqual(proc.wait(timeout=10), 0, log.read_text())
                    finally:
                        if proc.poll() is None:
                            proc.terminate()
                            proc.wait(timeout=10)
                        stdin.close()
