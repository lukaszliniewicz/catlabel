# CatLabel MCP

CatLabel's MCP support lets a harness create and edit saved designs,
import images or PDFs, retrieve PNG previews, export portable designs, discover
printers and submit prints. It shares the editor's database, React renderer and
printer services. No AI provider is required in CatLabel.

## Easiest desktop connection

Fresh packaged desktop installations include MCP and preview support by default.
Choose **Connect AI harness** under Settings for the app address and connection
file location. Existing installations preserve their selected add-ons.

For ChatGPT Work or Codex desktop, open the app address in the harness's built-in
browser and ask for a label. CatLabel registers the same 22 MCP tool definitions
as browser site tools, using the same application services and validation. No
separate MCP configuration or token is needed for this browser route. Site tools
use the editor's normal authenticated session and remain unavailable on headless
renderer pages. A compatible browser, model and workspace policy are required;
see the [official site-tools guide](https://learn.chatgpt.com/docs/webmcp).

The tools edit saved projects, rather than an unsaved canvas. Save first or ask
the harness to create a named project, then inspect its preview before printing.
Cloud-only clients cannot reach this computer through a localhost address.

## Install and start

Close a running CatLabel server before enabling the add-on. From the application
folder, run `bash ./run.sh --install-mcp` on Linux/macOS, or
`run.bat --install-mcp` on Windows. MCP also installs the headless Chromium add-on.
Subsequent normal launches remember the choice. `--skip-mcp` disables the endpoint
without removing designs or job receipts. Linux installation, preview and export
have been checked, and Windows packaged setup is checked on native CI. macOS
installation and manual Windows/macOS credential-permission checks remain
unverified.

The endpoint is `http://127.0.0.1:8000/mcp/` by default. If you set
`CATLABEL_PORT`, use that port in the client configuration too. MCP requires a
loopback host and its own bearer credential even when the browser editor has no
sign-in. MCP cannot be enabled on a LAN-bound server; disable it before using
the optional LAN editor mode. Keep the app running while a harness uses it.

For an existing AppImage installation, enable MCP with `--install-mcp` if needed. Use its
launcher commands to generate the configuration or check readiness:

```sh
./CatLabel-VERSION-x86_64.AppImage --mcp-config
./CatLabel-VERSION-x86_64.AppImage --mcp-doctor
```

On Windows, use `CatLabel-Launcher.exe --mcp-config` and
`CatLabel-Launcher.exe --mcp-doctor` from the launcher folder.

Add `--mcp-port 18260` if the app uses port 18260 or
`--mcp-output /absolute/path/opencode.json` to create a new configuration file.
Configuration never starts a second server; the doctor requires the app to be
running. The commands use the installed release and its remembered add-ons.

For a source-folder installation, create the same private OpenCode v2 fragment
and check readiness:

```sh
export CATLABEL_DATA_DIR="$PWD/data"
export PLAYWRIGHT_BROWSERS_PATH="$CATLABEL_DATA_DIR/playwright-browsers"
./bin/pixi run --environment mcp-headless --locked --no-install \
  python -m catlabel.mcp config --port 8000
./bin/pixi run --environment mcp-headless --locked --no-install \
  python -m catlabel.mcp doctor --port 8000
```

For a Windows source-folder installation, run these commands in PowerShell from
the application folder after setup:

```powershell
$env:CATLABEL_DATA_DIR = Join-Path $PWD 'data'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $env:CATLABEL_DATA_DIR 'playwright-browsers'
.\bin\pixi.exe run --environment mcp-headless --locked --no-install python -m catlabel.mcp config --port 8000
.\bin\pixi.exe run --environment mcp-headless --locked --no-install python -m catlabel.mcp doctor --port 8000
```

If AI is also enabled, use environment `ai-mcp-headless`. Adjust the data path
consistently when using a separate data folder. The doctor launches Chromium and
checks the authenticated MCP endpoint; it never prints a label.

On normal startup, CatLabel creates `<data directory>/mcp-opencode-PORT.json`
automatically, with the selected port in its filename. Set `OPENCODE_CONFIG` to
that file when starting a private OpenCode session. That window can copy the
whole command for you:

```sh
OPENCODE_CONFIG='/absolute/path/to/data/mcp-opencode-8000.json' opencode --standalone
```

In PowerShell:

```powershell
$env:OPENCODE_CONFIG = 'C:\absolute\path\to\data\mcp-opencode-8000.json'
opencode --standalone
```

`OPENCODE_CONFIG` is an additional config layer, not an isolation switch. An
already-running shared OpenCode service does not inherit a new terminal’s
environment. For that service, merge the entry into its project config and run
`opencode reload`. After launch or reload, inspect `/mcps` and wait for CatLabel
to connect before asking for a design; status can initially be empty while
connections load. The app does not edit global harness files.

The explicit `config` command instead creates `<data directory>/mcp-opencode.json`
(or your `--output` path). Both files contain a `mcp.servers.catlabel` entry.
Its bearer header refers to a private local token file, so the token is not
printed or embedded in the JSON fragment. Copy that entry into your OpenCode
project configuration; preserve the project's existing entries. Alternatively,
`config --output /absolute/path/to/project/opencode.json` can create a new private
configuration. Existing different files are never overwritten; only the token file follows a new
credential. If CatLabel cannot use its credential file, the editor starts without MCP,
and **Connect AI harness** says why. Keep credential
and generated configuration files outside Git and shared folders.

For OpenCode v2, retain `oauth: false`, `protocol: "auto"` and `codemode: false`.
These select header authentication, July discovery with legacy fallback and
native tool exposure. After changing config, reload OpenCode and inspect the
connection with `/mcps`. If an already-running client has not loaded a new server,
register it from the intended project using the official command:

```sh
opencode mcp add catlabel --url http://127.0.0.1:8000/mcp/ \
  --header 'Authorization=Bearer {file:/absolute/path/to/CatLabel/data/mcp-token.txt}'
```

That command may replace the server entry; restore the three settings above from
the generated fragment afterwards. Do not assume `OPENCODE_CONFIG` isolates a
running OpenCode service. Check the connection in the intended project/session.
See the [OpenCode v2 MCP documentation](https://opencode.ai/v2/docs/mcp-servers)
for configuration and connection management. OpenCode names tools with its server
prefix, for example `catlabel_catlabel_design_create`.

## Workflow

1. Scan printers and choose an explicit address. Each printer comes with its `dpi`,
   the `width_mm` that it prints and often a `default_label`. For a device under
   `unrecognized`, ask the user which of its `detection_candidates` it is, and save the
   answer as `chosen_model` with `catlabel_printer_profile_update`.
2. Create a named design with that `dpi`, load an existing one or make a working
   copy. Start pre-cut labels from a `preset_id` in the presets catalog, which sets
   size and orientation. For other sizes give millimetres, and set `is_rotated` when
   the label reads along the roll. Ordinary element geometry uses document pixels.
   To move a design to another resolution, use `set_geometry` with the new `dpi`:
   its elements keep their size. `catlabel_catalog_get` lists presets, templates, fonts
   and printer models; add `query` to search or `id` for all details of one entry.
3. Apply supported edits with the saved `expected_revision`. Stale edits fail
   instead of overwriting somebody else's changes. The same tool renames a design or
   moves it to another category. Misspelt template values are refused, and `warnings`
   name element fields that have no effect.
4. Create a preview at that revision. The result includes a PNG of the first label,
   and the immutable preview ID and hash. `preview_get` accepts `image_index` for other
   pages or batch records. Full images are also resources. Previews show the label as
   it reads. Printing turns a rotated label to fit the print head.
5. Prepare a plan using the preview ID/hash. A design for another resolution than
   the printer's is refused. Inspect the plan's printer, frozen settings, copies,
   source pages, expiry and warnings, which say when a label is wider than the
   print head.
6. Start that plan with its exact hash and a unique idempotency key, using the
   harness's physical-action approval policy. Poll `job_get`, or list the latest
   receipts with `jobs_list`.

Every answer is one short JSON text, and a failure has a `code`, a `message` and, where
trying again helps, `retryable`. Answers leave out what can be large: a picture inside
a design appears as a `catlabel://embedded/` name, which edits of the same design may
use; long batches are cut to 20 records unless `all_records` is set; and an export of
more than 20 KB is a resource.

A repeated start with the same key and request returns the same job, including
across reconnects and restarts. Reusing a key for a different request fails.
`submitted` means the backend sent the label data; check the actual printer for
completion. A job interrupted after delivery begins becomes `delivery_uncertain`
and is never replayed automatically. Cancellation is available before delivery
starts. A deliberate retry after uncertainty needs a new key and physical review. So does
a print that failed before anything was sent: its `retry_with_new_key` says so.

Source previews freeze the rendered design. Vendor resizing, dithering, cut/feed
and firmware behavior may still transform the physical result; the plan reports
that these transformations are unresolved. Portable JSON export embeds managed
images so designs remain usable outside the original artifact store.

## Retention and boundaries

Assets/previews have a 24-hour default lifetime; saved designs retain their image
assets. Unstarted plans expire after 15 minutes. Job receipts and idempotency
reservations are retained for 90 days; uncertain delivery sources are retained
for seven days. The artifact quota is 1 GiB. When it is full, previews and pictures
that are older than ten minutes and that no design or print needs make room. Limits also bound request size,
image/PDF decoding, document complexity and rendered pixels.

The server supports July `2026-07-28` and legacy `2025-11-25` through the official
SDK. Ordinary durable job tools work without the Tasks extension. The MCP endpoint
uses local Streamable HTTP; stdio, legacy SSE, LAN MCP access and OAuth are not
implemented. Arbitrary server paths, shell commands, provider credentials and
automatic URL downloads are not tools.

The editor notices external saved revisions and offers a reload; it keeps the
current canvas and undo history until you choose to reload. Dirty edits still
require the normal replacement confirmation.

## Preview timeouts

A first preview may take longer while Chromium and fonts initialize. Heavy memory
or disk pressure can make it exceed the render deadline. Let setup finish and
retry the preview when the machine is less busy. Before retrying a print request,
inspect its job receipt and physical output; uncertain delivery is never safe to
replay automatically.
