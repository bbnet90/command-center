# command-center

[Hızlı başlangıç (Türkçe)](README.tr.md)

Command Center is a local-first terminal dashboard for Python 3.11+. Installed
Python packages and configured commands supply independent panels. A slow panel
loads in the background. A failed refresh keeps its last successful snapshot.

![Dashboard with tasks, budget, home inventory and disk cleaner panels](docs/images/dashboard.png)

![Module catalog](docs/images/modules.png)

The pictures show made-up data.

## Installation and first run

With pipx and Git installed, run:

```sh
pipx install git+https://github.com/bbnet90/command-center.git
command-center
```

For a checkout of this version, run `pipx install .` from the repository.
A terminal opens the dashboard. With no panels the catalog opens automatically:
select a panel, press Enter to inspect the source and installation command,
then press y to confirm. A verified panel appears immediately. Redirected
input or output and `command-center --plain` select the static snapshot.

## Now Playing on Android

1. Install the Termux:API app from the same place as Termux (F-Droid or GitHub).
2. Run `pkg install termux-api` in Termux.
3. Give Termux:API notification access in the Android settings.

The title, artist and app come from the music app's notification; Android does
not give the length this way. Command Center does not show, store or send any
other notification.

## Update

The first row of the module list (`m`) is Command Center itself: the installed
version, whether it is current, the new version and its size. Press Enter or `u`
to update, then close the app and open it again.

## Uninstall

`command-center uninstall` removes the program, its modules, settings and cache.
It lists what will be deleted and asks first. Data that modules keep (budget,
items, tasks) stays.

## Dashboard keys

| Key | Action |
| --- | --- |
| Tab / Shift+Tab | Focus the next / previous block |
| ← → | Move between columns, returning to the block you last used there |
| ↑ ↓ | Scroll inside the block; at its edge, move to the previous / next block |
| PageUp PageDown | Scroll one page inside the focused block |
| w a s d | Resize the focused side block or pinned panel (height / width) |
| r / R | Refresh the focused panel / all panels |
| + | Move the focused panel one place down in its column; from the bottom it goes to the top |
| Enter | Open the focused panel's optional program |
| t | Cycle six fixed color themes |
| o | Preferences: theme, language (Turkish / English), module placement, quit |
| m | Open the module catalog; Enter previews installation, x previews removal |
| y | Confirm the displayed package operation |
| Esc | Dismiss the modal |
| ? | Show keyboard help |
| q / Ctrl+C | Quit; confirm if a package process is active |

In preferences, "Layout" puts each module in the left, middle or right column
(← →). The dashboard needs at least 60 columns by 24 rows; a smaller terminal
shows a size warning instead. Errors and warnings always start with `!`.

## Themes

The dashboard has six fixed, single-hue palettes. Modules do not choose colors;
the active dashboard theme supplies every module panel's foreground and borders.

| Label | ID |
| --- | --- |
| Sarı | `sari` |
| Mavi | `mavi` |
| Kırmızı | `kirmizi` |
| Yeşil | `yesil` |
| Mor | `mor` |
| Gri | `gri` |

Set `theme = "sari"` (or another ID from the table) in
`~/.config/command-center/config.toml`. The default is `sari`. A valid
`state.json` theme selection takes precedence over the config value; unknown
IDs, including former Textual built-in names, silently fall back to `sari`.
Press `t` to cycle through the six presets.

Truecolor terminals use the palette's exact hex colors. Other color modes use
the supplied xterm-256 fallback indices (all in the 16–255 range). Those
fallback backgrounds use neutral near-black grays from the xterm grayscale
ramp; the truecolor backgrounds are similarly very dark and restrained.

Panel borders show the last successful update time. After ten seconds the dashboard flags a slow panel
and continues to accept a late result.

## Optional model provider

Register a callable in a separate installed package:

```toml
[project.entry-points."command_center.llm"]
example = "example_provider:answer"
```

`answer(question: str, context: str) -> str` receives up to 500 question
characters and 4000 characters of loaded panel titles and lines. Return plain
text. The dashboard has no question box; a provider is only discovered, for an
AI module to use. Set `llm = "example"` to select a provider, or use the first installed
ID alphabetically. Run `command-center llm` to inspect the selection.
The distribution ships without a provider.

## Plugin contract

In a separate pip package, register a zero-argument function. The entry point
name is the panel ID. For example, add this to the plugin's `pyproject.toml`:

```toml
[project.entry-points."command_center.panels"]
example = "example_plugin:panel"
```

In the plugin's `example_plugin.py`:

```python
def panel():
    return {"title": "Örnek", "lines": ["Hazır."]}
```

Return a plain dictionary with a non-empty string title and a list of text
lines. An optional `open` argument list enables an explicit terminal action. Plugins can use this contract without importing the core. A load, call,
or validation failure displays a panel error on the first load. Later failures retain the last successful data and mark it stale.

A module may expose a separate list provider under the command_center.lists
entry-point group. Its entry-point name must match the same module's
command_center.panels name:

    [project.entry-points."command_center.lists"]
    example = "example_plugin:items"

    def items():
        return {"rows": [{"text": "Buy milk", "value": "2", "done": False}]}

A list is a dictionary with a rows array. Each row requires non-empty text;
optional value is a short right-hand value and optional done is a boolean
completion marker. Empty lists are valid. Text is cleaned; at most 500 rows are
accepted, with text limited to 300 characters and value to 40. When output is
clipped, the final row is the truncation notice. A malformed row rejects the
whole list. The dashboard shows a module's list in its block instead of the block
lines: one row per line, `[x]`/`[ ]` for `done`, `value` right-aligned. If the
list is empty or cannot be read, the block lines are shown; if those are empty
too, the block says there is nothing to show.

## Configuration

Create `$XDG_CONFIG_HOME/command-center/config.toml` (default
`~/.config/command-center/config.toml`) to select and order panels:

```toml
panels = ["example", "another"]
```

| Optional key | Meaning |
| --- | --- |
| panels | Visible panel IDs in preferred order |
| catalog_refresh | Boolean, defaults to true; false disables catalog requests |
| refresh_seconds | Automatic panel refresh interval. Missing or zero disables it; other integers clamp to 30–3600 seconds. Modals pause refreshes and active loads are skipped. |
| theme | One of `sari`, `mavi`, `kirmizi`, `yesil`, `mor`, or `gri`; defaults to `sari` |
| llm | Preferred installed provider ID |
| command_panel | Array of local command definitions (see below) |

The state file stores `seen` catalog IDs and the dashboard's `order`,
`placements` (column per module), `language` and `theme`. Saved choices override config defaults. Known saved order IDs
come first, followed by other visible panels in configured or alphabetical
order. Writes are atomic. A corrupt state file is treated as missing.

Unknown IDs are silently skipped. An empty list selects no panels. A missing
file, missing key, or malformed configuration makes all installed panels visible. The static view sorts them by ID; the dashboard applies any saved order first.

## Catalog and package management

Run `command-center list` to see installed panels, their packages, and their
visibility. Use `list --plain` for one installed ID per line. With no installed
panels, the dashboard displays the offline catalog.

`command-center catalog` tries one HTTPS request before displaying the catalog.
Use `catalog --offline` for one offline lookup, or set `catalog_refresh = false`
in `config.toml` to disable all catalog requests. Opening the interactive module catalog also requests a refresh unless disabled.
The core ships a snapshot in `data/catalog.toml`. A valid cached download at
`$XDG_CACHE_HOME/command-center/catalog.toml` takes precedence. Entries in
`$XDG_CONFIG_HOME/command-center/catalog.local.toml` override either by ID.
Seen IDs live in `$XDG_STATE_HOME/command-center/state.json`. The XDG roots
default to `~/.cache`, `~/.config`, and `~/.local/state`, respectively.

Authors register their entry point as above and add a matching record to the
shared catalog or a local catalog:

```toml
format = 1

[[module]]
id = "example"
title = "Örnek"
description = "Örnek bir panel gösterir."
kind = "panel"
source = "example-plugin"
ref = "1.0.0"
```

`command-center add <id>` and `command-center remove <id>` show the exact
package-manager command and ask for confirmation. Use `--yes` for unattended
operation. Explicit installations let pip or pipx fetch third-party code and
dependencies. If a Python panel install fails, the output also labels that
environment-appropriate command as a manual retry. Run it in a terminal, then
restart the dashboard to discover the panel. Removal uninstalls the owning
distribution and all of its panels.

## Writing a module

There are two ways to write one. For a new repository, use a manifest.

### With a manifest (recommended)

Put a `command-center.toml` file in the root of your repository. It tells the
dashboard which commands to run:

```toml
manifest_version = 1

[module]
id = "water"
title = "Su Takibi"
version = "0.1.0"

[commands]
panel = ["python", "main.py", "panel"]   # prints the panel as JSON
list = ["python", "main.py", "list"]     # optional: rows for a side column
open = ["python", "main.py"]             # optional: runs when you press Enter
```

`panel` prints `{"title": "Su Takibi", "lines": ["3 / 8"]}` and `list` prints
`{"rows": [{"text": "1", "done": true}]}`. Commands start with `python` or
`node` and run inside the module's folder. Dependencies are not installed.

Before publishing, commit your module and add it to
`~/.config/command-center/catalog.local.toml`, which affects only your computer:

```toml
format = 1

[[module]]
id = "water"
title = "Su Takibi"
description = "Counts today's glasses of water."
kind = "manifest"
source = "git+file:///home/you/water-tracker"
ref = "<output of: git rev-parse HEAD>"
```

Then run `command-center add water` and `command-center check water --isolated`.

To share it, push the repository to GitHub, change `source` to
`git+https://github.com/<owner>/<repository>`, and open a pull request with this
entry on [command-center-catalog](https://github.com/bbnet90/command-center-catalog).
The maintainer reviews the code at that commit and signs the catalog. To update
an installed manifest module after its `ref` changes, run `remove`, then `add`.

All fields, limits and the maintainer steps are in
[docs/module-manifest.md](docs/module-manifest.md).

### As a Python package

Run `command-center new example` to create a standalone package. Use
`--dir PATH` to choose a different destination. Keep the provider **read-only**,
**fast**, and **silent** (never print). Install the package in the same Python
environment as the dashboard with `pip install -e .`. Run `command-center check`
to inspect all installed panels, or `command-center check example --isolated`
to inspect one in a fresh process with an empty home and XDG directories.
Width, captured output, and duplicate entry point names produce warnings.
Provider exceptions, invalid return values, or files left in the temporary
directory fail the check. The filesystem check only sees paths left there at
exit. Databases in a source checkout or selected by module-specific environment
variables outside HOME are outside its scope.

After publishing the package, paste the generated `[[module]]` entry into the
catalog and edit its title, description, and published source. The ID must match
the entry point. See the catalog example above.

**Contract stability.** Changes are additive. The core reads `title`, `lines` and optional `open`
and ignores extra keys. It displays at most 100 lines of 300 characters each,
reserving the final line for a truncation notice whenever content is clipped.
Both block and list outputs may include an integer refresh_seconds hint. The
core clamps valid hints to 5–3600 seconds and ignores values of other types.
This is a non-binding suggestion only; this stage does not connect it to a timer.

**Read-only rule.** Reading a block or list must not create or modify any file,
directory, database or configuration, and must not start background services
or other work. Providers return snapshots of already-existing state.

## Non-Python modules

Command panels are local programs configured by the user. The shell discovers
these alongside Python entry points. Python wins when both use the same ID.
For example, install a version of the Todo CLI supporting `panel --json`,
put its executable on PATH, then add this to command-center's config.toml:

```toml
[[command_panel]]
id = "todo"
title = "Yapılacaklar"
panel = ["todo", "panel", "--json"]
open = ["todo"]
```

The dashboard runs the argument list directly from the home directory, with
stdin closed. Return one UTF-8 JSON document on stdout, for example
`{"title":"Yapılacaklar","lines":["Görev yok."],"open":["todo"]}`.
The stdout limit is 64 KiB. The optional integer `timeout` defaults to 10 seconds and accepts 1–30. An optional `list` argv declares a separate list command; it follows the same validation and executable rule as `panel` and `open`. Format-1 `--describe` output may also include a `list` argv. The list command returns the same rows object. Older descriptors and `modules.d` records without `list` remain valid. Each panel loads
independently. `check` reports errors and `doctor` lists configuration issues.
The optional open command (explicit configuration takes precedence) runs only
on Enter in the focused panel. The dashboard lends it the terminal and
refreshes the panel when it returns. Only configure trusted programs.

## Data and network

Command Center has no accounts, telemetry or analytics. Its own working data
stays on your machine, in a `command-center` folder inside each of these
directories: `~/.config` (configuration and `modules.d` registrations),
`~/.local/state` (`state.json`: seen catalog IDs, panel order, layout, theme),
`~/.cache` (the downloaded catalog) and `~/.local/share` (private module
installations under `packages`). The XDG variables override these defaults.
A module keeps its own data where it chooses; Todo uses your user data directory.

Network requests happen when the catalog is opened, a module is installed, or an update is built/downloaded:

- `command-center catalog` and opening the module catalog (with `m`, or
  automatically when no module is installed) request the catalog and its
  signature from raw.githubusercontent.com. GitHub sees your IP address, as with
  any download. Use `catalog --offline` or set `catalog_refresh = false` to stop this.
- `command-center add <id>` requests the catalog and its signature in the same way
  (unless `catalog_refresh = false`), then downloads the module. Command modules come from
  pinned GitHub release packages and are checked against a SHA-256 digest.
  For Python wheels such as Cleaner, pip also downloads the package's
  dependencies from PyPI; the catalog does not verify those.
  Python modules are fetched by pip or pipx from the catalog source.
  Manifest modules are fetched with git at the pinned commit.
- `command-center update` builds or downloads the pinned revision after
  confirmation. Python wheel builds may fetch build-system requirements;
  command-module updates download a verified release archive.
- Starting the dashboard with at least one module installed, `list`, `remove`
  and `doctor` make no catalog requests.

A command panel is a separate program that runs with your permissions. A Python
panel or an optional question provider is an installed package that runs inside
the Command Center process, and a provider receives panel text (up to 4000
characters). Review what you install.

## Signed catalog

A downloaded catalog is used only if `catalog.toml.sig` next to it carries a
valid Ed25519 signature by one of the public keys compiled into the app
(`TRUSTED_KEYS` in `signing.py`). Write access to the catalog repository alone is
not enough to change what users can install: without the private key, which
stays offline with the maintainer, the app rejects the download and keeps the
last good list. Each signed catalog also carries a `sequence` number and an
`expires` date. A download with a lower sequence than the cached or bundled list
(a replay of an older signed catalog) or past its expiry date is rejected. The cached
catalog is verified again each time it is loaded. The bundled snapshot ships
inside the package and is not signed.

An optional table offers a Command Center release to installed apps. `ref` is the
full commit ID and `size` the download in bytes:

```toml
[app]
version = "0.4.2"
ref = "<full 40-character commit id>"
size = 200000
```

Maintainer workflow, on your own computer (`tools/catalog_sign.py` is not part of the app):

```
python tools/catalog_sign.py keygen ~/catalog-signing.key   # once; run twice for a spare key
# put the printed public keys into TRUSTED_KEYS in src/command_center/signing.py
python tools/catalog_sign.py sign catalog.toml ~/catalog-signing.key --bundle src/command_center/data/catalog.toml
python tools/catalog_sign.py verify catalog.toml
```

`sign` raises the sequence number, sets the expiry date (180 days by default),
signs, and writes `catalog.toml.sig`. Commit `catalog.toml` and `catalog.toml.sig`
together. Sign again before the expiry date: a catalog past its date is no longer
accepted, so the app keeps using its cached or bundled list.

## Trust and troubleshooting

The catalog is the trust root for installation sources, and its signature is what protects it. Review the source,
revision and exact package command before confirming an install. A missing
revision allows upstream changes. Python panels execute in the dashboard
process with your account permissions. Command panels run as your user too.
Timeouts and output limits bound execution and display; providers can still
access local files. Only install packages and configure commands you trust.

Run `command-center doctor` for an offline report of paths, recognized config,
terminal, catalog and installed panel checks. It calls each installed provider.
Use `command-center check <id>` for errors, or `command-center list` to inspect
visibility. For a missing external command, verify PATH in the terminal
launching the dashboard. For development, run `pip install -e '.[dev]'`
and `python -m pytest`.

### Install a catalog command panel

With Node.js 20+ and npm on PATH, select Todo in the module catalog or run
`command-center add todo`. Review the release URL, SHA-256 and private prefix
before confirming. Run `command-center check todo --isolated`, then open the
dashboard and press Enter on the panel. Manual panel definitions take priority.

Command modules use pinned GitHub release packages. Installation checks the digest,
installs the package, then executes the installed program once to read its
format-1 descriptor. Only install code you trust. There are two package types:

- **npm tarball** (Todo): npm runs offline with lifecycle scripts disabled.
- **Python wheel** (Cleaner, `command-center add cleaner`): the wheel gets its own
  virtual environment and needs no Node.js. Dependencies come from PyPI as
  prebuilt wheels and are not verified by the catalog. Linux and macOS only.
  `update` does not cover this type yet: to move to a new version, run `remove`,
  then `add`. Your own Cleaner settings are kept.

Registrations live under the config directory in `modules.d`. The data directory
holds private installations under `packages`. Todo v1.1.0 uses the same task
list as standalone Todo in your user data directory. Removing and reinstalling
the panel preserves that list.
