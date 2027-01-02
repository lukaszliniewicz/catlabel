# Installation and recovery

CatLabel runs a local server and opens your browser when it is ready. The bundled
frontend needs no Node.js installation, and the setup scripts provide Python
through a locked Pixi environment.

## Windows launcher

Download `CatLabel-Launcher.exe` from the [latest release](https://github.com/lukaszliniewicz/catlabel/releases/latest),
place it in a short, writable folder (for example `C:\CatLabel`) and double-click
it. It installs the locked runtime, MCP and preview support on first use. Keep
the launcher folder: it also contains
release slots and your projects. Use `--installation-root` to select another folder.

Deeply nested folders can exceed Windows dependency path limits, even with the
system long-path setting enabled. If setup reports that a dependency path cannot
be found, retry from a shorter folder. Chromium is stored under the data folder
to keep preview-browser paths shorter; setup launches it before accepting the
runtime.

If you used the v0.2 launcher, close CatLabel and replace the executable **in the
same folder**. The new launcher detects and reuses projects under
`catlabel/data`; keep that folder and back it up before upgrading. For subsequent
packaged updates, use `--update-bundled --setup-only` as described below.

## Source-folder installation

Extract the portable application ZIP, download the source ZIP, or clone the repository into a writable folder.
Run `run.bat` on Windows or `bash ./run.sh` on Linux/macOS. The scripts resolve
their own location, and paths containing spaces are supported.

First setup needs internet access. Pixi downloads are checked against a pinned
SHA-256, size and version before use. Interrupted setup can be retried; repeat
verified launches reuse the installed environment. Chromium for the add-ons is
kept in `data/playwright-browsers`, and every installed version uses the same copy.
If that folder is missing, the next start downloads Chromium again. The source
scripts also keep the choice of add-ons in the data directory, so choose them again
with `--install-mcp` or `--install-headless` when you start with a new one.

Starting CatLabel while it is running opens the running one in the browser. To
stop it, use **Settings → Quit CatLabel** on the computer where it runs, or press
Ctrl+C in its terminal.

The runtime lock targets Linux x86_64/ARM64, Windows x86_64 and macOS Intel/ARM.
Its platform floors are Linux kernel 4.18+/glibc 2.28+, macOS 13+ and Windows 10+.
Linux has been verified with selected printer hardware. Windows launcher
packaging and fresh setup are checked on native CI; the
[v0.3 release also records Windows 11 laptop installation and MCP preview/export checks](https://github.com/lukaszliniewicz/catlabel/releases/tag/0.3).
macOS installation and Windows/macOS Bluetooth printing remain best effort.
Chromium has additional host-library
requirements. Use a current browser; the frontend requires Chrome 111+,
Firefox 128+ or Safari 16.4+.

## Linux AppImage

Download the x86_64 AppImage from the [latest release](https://github.com/lukaszliniewicz/catlabel/releases/latest) and its
SHA-256 sidecar. Make it executable, then run it:

```sh
chmod +x CatLabel-VERSION-x86_64.AppImage
./CatLabel-VERSION-x86_64.AppImage
```

Fresh packaged desktop installs enable MCP and Chromium previews by default.
Use `--skip-mcp --skip-headless` for a smaller browser-only first installation.
Existing installations keep their choices.

This is a launcher AppImage: it contains the selected application release and
launcher, then installs the locked runtime on first use. It is not an offline
bundle of Chromium and every optional AI provider SDK. The server still opens in
your normal browser. If the add-on for AI agents cannot be installed the first
time, setup goes on without it; add it later with `--install-mcp`.

Opened from a file manager, the AppImage has no terminal. It then shows desktop
notifications where the system supports them, and writes what it does to
`launcher.log` in the installation root. Stop it with **Settings → Quit CatLabel**.

The default writable installation root is `$XDG_DATA_HOME/catlabel`, or
`~/.local/share/catlabel` when that variable is unset. Release slots, the runtime,
cache and projects stay outside the read-only AppImage. Move or replace the
AppImage without moving that data. Override the root with
`--installation-root /absolute/path/to/CatLabel` if needed.

If FUSE is unavailable, use the runtime's extraction fallback:

```sh
./CatLabel-VERSION-x86_64.AppImage --appimage-extract-and-run
```

See [AppImage's FUSE guidance](https://docs.appimage.org/user-guide/troubleshooting/fuse.html)
for host-specific setup. The first packaged target is Linux x86_64; use the source
installation for Linux ARM64.

## Add-ons and diagnostics

Use these options with the source scripts, Windows launcher or AppImage:

| Option | Behavior |
| --- | --- |
| `--setup-only` | Prepare the environment without starting the normal server. |
| `--install-headless` | Install and remember Playwright/Chromium for backend rendering. |
| `--install-ai` | Install and remember provider SDKs for built-in cloud chat. |
| `--install-mcp` | Install MCP and Chromium, and enable the authenticated local endpoint. |
| `--skip-headless`, `--skip-ai`, `--skip-mcp` | Disable the corresponding add-on while retaining its installed files and user data. |
| `--repair` | Reinstall the selected runtime from the lock. |
| `--diagnose` | Report installation paths, selected environment and verification state without downloads. |

An install flag cannot be combined with its matching skip flag. MCP requires
headless support; disable MCP before disabling headless. AI is independent of MCP.
First setup, changed locks, repair and newly selected add-ons need internet access.
Normal verified repeat launches do not reinstall packages or Chromium.

Try `--diagnose`, then `--setup-only`, and use `--repair` if the runtime is damaged.
On Linux, ensure the Bluetooth service is running; enable the printer before
scanning. Classic/SPP devices may need OS pairing, while BLE devices usually
connect directly.

## Projects and backups

Source scripts use `<CatLabel folder>/data` by default. AppImage installations use
`<installation root>/data`. This holds the database, uploaded fonts, artifact/job
storage and cache. `CATLABEL_DATA_DIR` can select another absolute path; `~` expands
to your home directory. Relative paths are rejected.

Keep the data directory when replacing code. Back up `catlabel.db` and uploaded
fonts before a manual update. Direct `python -m catlabel` uses `./data` under its
working directory unless `CATLABEL_DATA_DIR` is set.

One setup runs per state directory. Close a running setup before retrying. Dead
recorded lock owners are recovered automatically. If a killed setup leaves an
empty `data/.bootstrap.lock` directory, close setup processes and remove only
that empty directory with `rmdir`.

## Selected updates and rollback

A packaged launcher keeps using its accepted local release. It never pulls Git
HEAD automatically. To adopt the release embedded in a replacement AppImage,
close CatLabel and run:

```sh
./CatLabel-VERSION-x86_64.AppImage --update-bundled --setup-only
```

On Windows, use `CatLabel-Launcher.exe --update-bundled --setup-only` after replacing the executable.

The launcher verifies the archive, prepares a separate release slot, backs up
SQLite and probes the candidate before atomically selecting it. Failed updates
retain the previous release and its add-on selection, and show the last lines the
new version wrote. A launcher that contains another release than the installed one
offers it once when it runs in a terminal. The current and the previous release are
kept, with the five newest database backups; older ones are removed.

If files of the installed release were changed or are missing, the launcher says
which one. It repairs the release itself when it contains the same one. Otherwise
use `--rollback`, or install the release again with `--artifact`.

Releases installed by version 0.3.2 or earlier keep working. Those older launchers do
not find releases that a newer launcher installed, so keep using the newer launcher.

For a separately downloaded release ZIP, use `--artifact /absolute/path/release.zip
--sha256 PUBLISHED_SHA256` with the launcher. Run `--rollback` to select the previous
verified code. Rollback retains the current database and uploaded fonts; restoring
an older database is a separate manual recovery step that can discard newer work.

See [MCP setup](mcp.md) for harness configuration and [release packaging](releases.md)
for contributor build commands and artifact verification.
