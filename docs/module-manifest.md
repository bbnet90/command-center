# Module manifest (`command-center.toml`)

How a new repository plugs into Command Center. Existing modules (todo, cleaner,
inventory, budget) keep their current connection and need no change.

There are two files with two jobs:

| File | Where | Answers |
| --- | --- | --- |
| `command-center.toml` | Root of the module's repository | How is this module run? |
| `catalog.toml` | The catalog repository | Where is the module, and which version was approved? |

## 1. The manifest

```toml
manifest_version = 1

[module]
id = "water"
title = "Su Takibi"
version = "0.1.0"

[commands]
panel = ["python", "main.py", "panel"]
list = ["python", "main.py", "list"]
open = ["python", "main.py"]
timeout = 5
```

| Field | Required | Rule |
| --- | --- | --- |
| `manifest_version` | yes | `1` |
| `module.id` | yes | Lowercase letters, digits, `-`, `_`; at most 32 characters. Same as the catalog `id`. |
| `module.title` | yes | 1–60 characters |
| `module.version` | yes | Text, 1–40 characters |
| `commands.panel` | yes | Prints the panel (section 2) |
| `commands.list` | no | Prints rows, shown when the module is in a side column |
| `commands.open` | no | Runs in the terminal when Enter is pressed |
| `commands.timeout` | no | Seconds for `panel` and for `list`, 1–30, default 10 |

- A command is a list: the program, then its arguments. It does not go through a shell.
- The program is `python` (the Python that runs Command Center, 3.11 or newer) or `node` (from `PATH`).
- Commands run inside the module's installed folder, so `main.py` means the file in the repository root.
- Unknown fields are an error, so a typo is reported instead of ignored.

**Version 1 installs no dependencies.** Use only the Python or Node standard
library, or commit what you need to the repository. Submodules are not fetched.

## 2. What the commands print

`panel` prints one JSON object:

```json
{"title": "Su Takibi", "lines": ["Bugün: 3 / 8 bardak"]}
```

`title` is optional and falls back to the manifest title.

`list` prints one JSON object. `value` and `done` are optional:

```json
{"rows": [{"text": "1. bardak", "value": "250 ml", "done": true}]}
```

Rules for both:

- Print only JSON (UTF-8) to standard output, at most 64 KiB. Messages go to standard error.
- Exit with code 0 and finish within `timeout`.
- Only read. Do not create or change files; the dashboard runs these at start, on refresh and after `open` closes.
- At most 100 lines of 300 characters, or 500 rows. Longer output is cut.

Save data in the user's data folder (for example `~/.local/share/<module>`),
never in the module's own folder: that folder is deleted when the module is removed.

If `panel` fails, the dashboard says the module cannot be reached, or keeps the
last good data and marks it old. If only `list` fails or
has no rows, the panel lines are shown instead.

## 3. Try your module before publishing

Commit it, then describe it in `~/.config/command-center/catalog.local.toml`.
This file needs no signature and affects only your computer:

```toml
format = 1

[[module]]
id = "water"
title = "Su Takibi"
description = "Bugün içilen suyu sayar."
kind = "manifest"
source = "git+file:///home/you/water-tracker"
ref = "<output of: git rev-parse HEAD>"
```

```
command-center add water
command-center check water --isolated
```

`git+file://` sources work only in the local catalog. Uncommitted changes are not installed.

## 4. Put a module in the shared catalog

The entry is the same, with a public address:

```toml
[[module]]
id = "water"
title = "Su Takibi"
description = "Bugün içilen suyu sayar."
kind = "manifest"
source = "git+https://github.com/<owner>/water-tracker"
ref = "<full 40-character commit id>"
size = 3100
```

`size` is optional: the download size in bytes, shown next to the description
(`| 3.1 KB`). Include what the module downloads on its first start.

`unsupported = ["android"]` is optional too: on Android the catalog then shows a
warning and refuses to install the module. Other systems do not see it.

**Author:** push the module to a public repository and open a pull request on
`command-center-catalog` that adds this entry.

**Maintainer:**

1. Read the module's code at exactly that commit. It runs with the user's full permissions.
2. Take the entry into a branch and sign it on your own computer with `tools/catalog_sign.py sign` (see "Signed catalog" in the README).
3. Merge `catalog.toml` and `catalog.toml.sig` to `main` together. An unsigned change on `main` makes the app reject the download and keep its last good list.

Release a Command Center version that knows `kind = "manifest"` before the first
such entry is published. Older versions skip the entry and show the rest of the catalog.

## 5. What happens on `add`

1. The source and commit are shown, and the user confirms.
2. Exactly the pinned commit is downloaded with git.
3. The manifest is checked, then `panel` and `list` are run once.
4. Only if all of that works is the module registered in `~/.config/command-center/modules.d/<id>.toml`.

Later pushes to the module's repository change nothing for users until the
catalog's `ref` is changed.

## 6. Not supported yet

- Updating in place. After a `ref` change, run `remove` and then `add`; data in the user's data folder is kept.
- Installing dependencies, and programs other than Python and Node.
- Installing directly from a link, without a catalog entry.
