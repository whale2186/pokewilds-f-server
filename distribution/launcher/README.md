# PokeWilds-F desktop launcher

## Linux x64 ZIPs with a GitHub updater

Extract the client or server ZIP. Run `./start-client.sh` or `./start-server.sh` to start normally; there is no GUI launcher. To update, close the game or stop the server and run `./pokewilds-client-updater` or `./pokewilds-server-updater` in a terminal. `--check` does not change files; `--yes` applies a pending update without confirmation; `--repair` verifies installed files and replaces damaged ones. The updater has no display or system Python requirement. Linux startup needs `bash` and `flock` (util-linux).

The ZIP keeps the classic layout: `lib/`, `jre/`, `docs/`, and the start script sit next to the updater, with no `single/` or `launcher/` directory. The manifest lives at `lib/.update-manifest.json`. New installs write saves to `game_data/`; an existing `runtime/` is still used if `game_data/` does not exist.

The updater follows `artifacts/v1.0.0-linux-x64` in the corresponding client or server GitHub repository. It reads the manifest at a specific commit and downloads only changed or damaged files from the Git LFS BIN. It verifies replacement files and backs up saves before applying an update. If an update is interrupted, rerun the updater to restore the previous build.

Publish the versioned ZIP, matching BIN, and `launcher-<kind>-linux-x64.json` together in one commit under `artifacts/linux-x64/`. Keep the JSON as a regular Git file so checks can read it immediately. Keep one current ZIP alongside the rolling BIN. For older packages without a separate JSON file, the updater reads the manifest from the ZIP.

To move from an older ZIP, extract the new package into a separate directory and run its updater with `--import-saves /path/to/old/runtime` (or point to the old `game_data/`). Do this before first launch and while the old game/server is closed. The updater only copies into an empty `game_data/` and leaves the original intact.

## Previous ZIPs with embedded GUI launchers

Extract the full client or server ZIP and run `launcher/pokewilds-client-launcher` or `launcher/pokewilds-server-launcher` inside the extracted folder. Keep the whole `launcher/` folder, including `_internal/`. The binary includes Python and Tk; you need a Linux desktop with X11 or Xwayland and the graphics libraries required by the game client.

The executable controls only its own package. `v1.0.0` (or the version named in the ZIP) is already available for **Play** or **Start server**, even offline. To use **Single installation**, select that mode and click **Install** once; the initial copy comes from the ZIP. Server **Stop server** saves and shuts down normally.

- **Open update ZIP…** selects an archive of the same kind and platform without extracting it over the installation. Choose **Side-by-side** to put the update in `versions/<version>/` and leave the old version intact. When an existing installation has saves, the launcher offers to copy them or start fresh. Each version has its own `runtime/`.
- Choose **Single installation** to replace the active build in `single/`. The launcher first verifies the new build and backs up existing saves and settings to `save_backups/<kind>/`; it then activates the build without moving `game_data/`. From a compatible update feed it fetches only changed, missing, or damaged files. A ZIP update does not replace the files in `launcher/`.
- Use **Import saves…** to copy from an older installation, `game_data/`, or `runtime/` into an empty installation. Worlds (including server worlds), settings, bookmarks, and multiplayer player data are copied; the original stays untouched. If several old save folders exist, select the specific one. Close games and servers first. The launcher never merges or overwrites an existing destination, and copying does not convert save formats for older builds.
- **Refresh releases** checks only the relevant target. The current Git LFS BIN/ZIP handoff does not expose the GitHub Releases manifest required for online delta updates, but **Open update ZIP…** works offline. Locally staged incremental updates are also supported with `--release-dir`.

## Source and standalone launcher

From the repository root, run `python3 distribution/launcher/launcher.py` on Linux x64 or `py distribution\launcher\launcher.py` on Windows x64. This needs Python 3.10+ with Tk (some Linux distros ship Tk in `python3-tk`). There are no pip dependencies. Use `--root <path>` for a separate installation and saves directory. Defaults: `$XDG_DATA_HOME/pokewilds-f-launcher` (fallback `~/.local/share/pokewilds-f-launcher`) and `%LOCALAPPDATA%\PokeWilds-F`.

If you extracted the standalone launcher ZIP, run `python3 launcher.py` on Linux or `py launcher.py` on Windows from the extracted folder instead. Keep `launcher_core.py` next to `launcher.py`.

Select **Client** or **Server**, an install mode, and a version. Install, then use **Play** or **Start server**. Server options default to world `shared` and port `54555`; **Stop server** sends the normal `stop` console command and waits for it to exit. Logs are in each `runtime/launcher-output.log`. The launcher doesn't change the server's listening interface; use the server on a trusted LAN.

For a new island, enable **Procedural (new world)** and pick `S` or `M`. This needs a server build that supports `--procedural` and `--world-size`; leave the option off for older builds. Changing the size does not regenerate an existing world.

- **Side-by-side:** `<root>/side-by-side/<kind>/<version>/runtime` keeps each version's settings and saves separate.
- **Single installation:** `<root>/single/<kind>/runtime` is shared by that target's versions. Updates back up existing saves, reuse matching verified files, and activate only after verification. The previous build is retained if it contains locally modified or extra files; it won't show up as another single installation. These backups do not imply compatibility when downgrading.

Select client and server versions (switch Target to choose the other) in the same install mode, then choose **Check compatibility**. Matching multiplayer protocol numbers don't guarantee world/save compatibility. Locally installed versions are listed even if their releases disappear or the lookup fails. Archive-only releases have no launcher metadata and aren't listed.

## Release assets (schema 1)

The launcher reads public release catalogs from `whale2186/pokewilds-f` (client) and `whale2186/pokewilds-f-server` (server). For each platform, attach **both** assets to the release:

- `launcher-<kind>-<platform>.json`
- `launcher-<kind>-<platform>-files.bin`

`<kind>` is `client` or `server`; `<platform>` is `linux-x64` or `windows-x64`. Use tags like `v1.2.3` or `v1.2.3-rc.1`. The `.bin` is all package files concatenated, as **raw uncompressed bytes**, without any header or separators. Do not include mutable runtime data. Package files must be regular files (resolve any safe internal JRE file symlinks when assembling the bundle); directories are inferred from paths.

The JSON object contains `schema: 1`, `version` (the GitHub tag), `kind`, `platform`, `protocol` (positive multiplayer protocol integer), `bundle` (the `.bin` asset filename), `launch` (the package-relative entry point), and `files` (an object keyed by package-relative `/`-separated path). Each file record contains `sha256` (lowercase hex), `size` (byte count), `offset` (zero-based byte offset into `.bin`), and `mode` (permission bits as a JSON integer, e.g. `493` for `0755` or `420` for `0644`). Spans for nonempty files must cover the entire asset with no overlaps or gaps; zero-length files require the empty SHA-256 and an offset within or at the end of the asset. The Linux entry point is `start-client.sh` or `start-server.sh` and must have owner execute permission. Windows uses `pokewilds-f.exe` or `pokewilds-f-server.exe`.

The release host must answer `Range: bytes=<start>-<end>` with `206 Partial Content` and the exact `Content-Range: bytes <start>-<end>/<asset-size>` (identity encoding). There is no silent full-download fallback. SHA-256 verification checks payloads against the trusted release manifest; it is not a signature or an independent publisher verification.

## Build and try a local release

With the Linux x64 Java runtime staged by `scripts/fetch-java-runtimes.py`, build both packages and their launcher assets, then point the launcher at the build output:

```bash
python3 scripts/package-release.py --version v1.0.0 --kind both --platform linux-x64 --output-dir build/local-launcher-releases
python3 distribution/launcher/launcher.py --release-dir build/local-launcher-releases --root build/local-launcher-install
```

`--release-dir` accepts either a single version folder or a parent containing several version folders. Omit it to use GitHub. Keep local and live installations under separate `--root` paths when testing.

To produce Linux x64 ZIPs with the updater, use the Ubuntu 22.04 build image (glibc 2.35), then pass the frozen binaries to the package script:

```bash
docker build --tag pokewilds-launcher-build:ubuntu22.04 distribution/launcher
mkdir -p build/frozen-updaters
docker run --rm --network none --user "$(id -u):$(id -g)" --env HOME=/tmp \
  --mount "type=bind,source=$PWD/distribution/launcher,target=/source,readonly" \
  --mount "type=bind,source=$PWD/build/frozen-updaters,target=/output" \
  pokewilds-launcher-build:ubuntu22.04 sh -ec '
    for kind in client server; do
      pyinstaller --onefile --noconfirm --name "pokewilds-$kind-updater" \
        --distpath /output/frozen --workpath /output/work --specpath /output/spec \
        "/source/${kind}_updater.py"
    done'
python3 scripts/package-release.py --version v1.0.0 --kind both --platform linux-x64 \
  --updater-dir build/frozen-updaters/frozen --output-dir build/local-updater-zips
```

## Isolated verification

Run `python3 -B -m unittest discover -s tests -p test_launcher.py -v`. Tests use a temporary root, loopback release server and synthetic entry points. On Linux, set `DISPLAY` to a working X11/Xwayland server to run the Tk button test; otherwise it is skipped.
