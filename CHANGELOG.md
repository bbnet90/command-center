# Changelog

## Unreleased

## 0.4.3

- `+` moves the focused module one place down in its column; from the bottom it goes to the top. It replaces `[` and `]`, which are hard to type on many keyboards and phones.

## 0.4.2

- The module list (`m`) has a line between modules, like a table.

- Now Playing on Android also recognises Huawei Music, Musify and YouTube, and names the app when a player's notification has no song title. The message about Termux:API now also says that its app must be installed.

- The module list (`m`) starts with Command Center itself: the installed version, whether it is current, the new version and its size. Enter or `u` updates it. The offered version comes from the optional `[app]` table of the signed catalog.

- The terminal screen is cleared after the dashboard closes. After a crash it is not, so the error stays readable.

- Now Playing works on Android (Termux) through Termux:API: it shows the title, artist and app from the music app's notification. The block says what is missing when Termux:API or its notification access is not there.

- The Now Playing block is only as tall as its text plus one empty line above and below, and leaves out the progress bar when the player does not report a length.

- The assistant block is hidden until it is switched on in the preferences (`o`) and a model is connected.

- A catalog entry can name systems a module does not run on (`unsupported = ["android"]`). There, the catalog shows a warning and the module cannot be installed.

- The catalog shows the download size next to a module's description (`| 7.3 MB`), and again before installing, when the catalog entry has the new optional `size` field (bytes).

- Add `command-center uninstall`: after a confirmation it removes the program, its modules, settings and cache. Data that modules keep (budget, items, tasks) stays. If the program cannot be removed, nothing is deleted.

- A module in the left or right column whose list is empty now shows its block lines (for example how to start) instead of "Nothing to show". That message only appears when the block lines are empty too.

## 0.4.1

- `command-center add <id>` downloads the current signed catalog first, as `catalog` and `update` already do. Before, a new installation could get an older version of a module from the list shipped with the app. Without internet, or with `catalog_refresh = false`, the saved or shipped list is still used.

- The catalog shipped with the app now matches the signed catalog (sequence 10): Budget installs on Android (Termux) without pydantic.

## 0.4.0

- Fix updates of modules installed from a release file (Todo): the version in the download address was mistaken for a changed source, so `command-center update` never offered them, and the update itself stopped with an error. The repository must still be the same.

- Install command modules shipped as a Python wheel (`installer = "pip-wheel"`), so `command-center add cleaner` works on Linux and macOS. The wheel is checked against its SHA-256 digest and installed in its own virtual environment.

- The catalog shipped with the app now matches the signed catalog (sequence 9), so Cleaner and Water can be added without opening the catalog first.

## 0.3.0

- Fix arrow key navigation: ↑/↓ scroll inside the focused block and move to the neighboring block at its edge, ←/→ return to the block last used in a column, skip empty columns and reach the optional 4th column. Every focused block now shows the `❯` marker. Focus is kept after modules are installed or moved.

- Add manifest modules: a repository with a `command-center.toml` file can be listed in the catalog with `kind = "manifest"` and a pinned commit. See `docs/module-manifest.md`.

- Fix a blank box in the left and right columns when a module's list is empty; it now says there is nothing to show.

- Remove unused code: the synchronous now-playing functions, the queued-save helpers in `state.py` and two unused imports.

- Fix a D-Bus connection leak in Now Playing: one session-bus connection is now reused between refreshes and closed when the block is removed, and `dbus-send` is no longer started on every refresh. `dbus_next` is pinned to 0.2.3.

- The dashboard now shows a module's list (`command_center.lists` provider or command `list`) in its block: one row per line, `[x]`/`[ ]` for done, value right-aligned. If the list cannot be read, the block lines are shown instead; an empty list says there is nothing to show.

- Add module placement in preferences (`o` → Layout): put each module in the left, middle or right column. Pinned panels share the column height and resize with `w/a/s/d`; `[` `]` reorder within a column.

- Add a centered preferences window (`o`): theme, language (Turkish/English for fixed texts) and quit. Arrow keys stay inside the window while it is open.

- Dashboard panel states and errors: every error starts with `!`, empty panels say so, app-level errors open in a centered popup (Enter/Esc), overflowing panels show a scroll hint, the catalog offline note is marked, and the too-small warning is available in Turkish and English (`language` preference).

- Verify downloaded catalogs with an Ed25519 signature, a sequence number (no rollback) and an expiry date. Add `tools/catalog_sign.py` for the maintainer and a `cryptography` dependency.

- Add six fixed dashboard color themes with WCAG-checked truecolor and xterm-256 palettes.

- Add an optional read-only list output contract for Python and command modules, plus non-binding refresh hints.

- Update the bundled Todo panel to v1.1.0 and share its task list with standalone Todo.

## 0.2.1

- Fix async runner for npm-tarball module installs from CLI (non-dashboard)
- Add 4th column toggle in Preferences (`o`)
- Now Playing panel with ASCII progress bar (MPRIS + pactl fallback)
- Update key hints (remove `[ ]`, add arrow navigation)
- Version bump to 0.2.1

## 0.2.0

- Display Python and command panels together. Explicit panel actions hand the terminal to a local program.
- Retain the last successful snapshot after a failed refresh. Show local update times, responsive help and optional automatic refresh.
- Exit the dashboard with blocked workers and confirm quitting during package operations.
- Add offline diagnostics, Turkish command help, version reporting and installed-wheel CI checks.