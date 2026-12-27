# Layout Contract — Stage 1

This document defines the dashboard layout, sizing, persistence, and reserved-key contract for Command Center. It is based on `docs/arayuz-tasarim-belgesi.md`. It specifies expected behavior only; it does not define an implementation or UI toolkit.

## 1. Terms

| Term | Definition |
| --- | --- |
| **Top bar** | The fixed horizontal area at the top of the dashboard. It remains visible and contains the preferences entry point and spacing area. |
| **Column** | A vertical region in the main area. The dashboard has three required columns and may have one optional extra column. |
| **Side column** | Either the left or right column. It can contain one or more pinned modules; an empty side column shows the placeholder "Henüz modül tutturulmadı. Katalog için m." instead of the catalog. |
| **Middle column** | The required center column. It displays modules as an ordered vertical list. Its entries are not individually resized. |
| **Extra column** | The optional fourth column. When enabled, it is placed at the far left, before the left, middle, and right columns. It behaves like a side column. |
| **Module** | A dashboard feature or panel identified by a module ID and displayed in the layout. |
| **Pinned module** | A module assigned to a side or extra column rather than shown as an entry in the middle-column list. |
| **Block** | The bounded display area occupied by a pinned module in a side or extra column. A block can be selected and resized. |
| **Height ratio** | The share of a side or extra column's available height assigned to one pinned module. The ratios within an occupied column sum to 1.0. |
| **Minimum column width** | The minimum width required for each column, calculated from the main area's total width and the active column count. |
| **Minimum height** | The minimum terminal height of 24 rows required for the dashboard to function. |
| **Too-small state** | The restricted dashboard state entered when the available window width or height is below the minimum required for the active layout. Only the localized size warning is displayed. |

## 2. Layout model

### 2.1 Fixed regions and column order

The dashboard consists of two fixed regions: the top bar and the main area. The top bar remains present above the main area.

The main area uses these column orders, from left to right:

- **Three columns:** left, middle, right.
- **Four columns:** extra, left, middle, right.

The extra column is optional and is always the leftmost column when enabled. The middle column remains the center column in both layouts.

### 2.2 Middle column

The middle column is a vertical module list:

- Modules are ordered from top to bottom.
- Modules can be moved up or down in the list only.
- A middle-list module keeps its fixed size; it does not receive a height ratio and is not resized with the side-column block controls.
- The middle column's available width changes as the side and extra columns grow or shrink. Its width is the remainder after the adjustable side/extra column widths are applied.

### 2.3 Side and extra columns

The left and right columns, plus the optional extra column, are side-column regions. Each can contain one or more pinned modules.

Pinned modules are stacked vertically. Each pinned module has a height ratio, and the height ratios for all pinned modules in one occupied column must sum to **1.0**. The ratios describe the allocation of that column's available height, not the module's content length.

An empty side or extra column shows the placeholder "Henüz modül tutturulmadı. Katalog için m." instead of the module catalog. Enabling the extra column adds it at the far left; disabling it removes that column from the active layout.

Pinned modules can be moved between the left, right, and extra columns. The extra column is a valid destination only while it is enabled. The middle column remains the separate ordered-list area described above.

### 2.4 Layout state as data

The layout is represented by two entities: columns and placements. This section defines their fields, not a serialized file format.

**Columns**

| Field | Meaning |
| --- | --- |
| `id` | Stable identifier for the column, such as `left`, `middle`, `right`, or `extra`. |
| `kind` | Column role: `side` for left/right, `middle` for the center list, or `extra` for the optional far-left column. |
| `width_ratio` | The column's share of the main area's width. Side and extra column ratios are adjustable. The middle column's ratio is derived from the remaining width and is not independently adjusted. |

The active columns' width ratios describe the full main-area width. The middle-column ratio is the remainder after the active side and extra column ratios are accounted for.

**Placements**

| Field | Meaning |
| --- | --- |
| `module_id` | Stable identifier of the module being placed. |
| `column_id` | Identifier of the column that contains the module. |
| `order` | Position within that column. In side/extra columns, this determines the top-to-bottom stacking order; in the middle column, it determines list order. |
| `height_ratio` | The module's share of its side/extra column's available height. It is used for pinned modules only. It does not apply to middle-column list entries. |

## 3. Sizing rules

### 3.1 Column widths

Side and extra column width ratios are adjustable. The middle column takes the remaining width:

`middle width = main area width − total active side/extra column widths`

Equivalently, when width ratios are expressed as shares of the main area, the middle ratio is the remainder to 1.0.

The minimum width of each column depends on the number of active columns. Let `W` be the main area's total width:

| Active layout | Minimum width per column | Example when `W = 100` |
| --- | --- | --- |
| Three columns | `W / 5` | `100 / 5 = 20` columns |
| Four columns | `W / 6` | `100 / 6 ≈ 16.7` columns |

Column and block ratios are preserved proportionally when the window is resized. Resizing the window does not reset the saved proportions.

### 3.2 Keyboard resizing

The resize keys operate on the selected resizable block:

| Key | Effect |
| --- | --- |
| `w` | Increase the selected block's height. |
| `s` | Decrease the selected block's height. |
| `d` | Increase the selected block's width to the right. |
| `a` | Decrease the selected block's width to the left. |

These key meanings are reserved at all times. Middle-column list entries retain their fixed size and are not resized; the resize behavior applies to selected blocks in side/extra columns.

### 3.3 Mouse resizing

The user can resize the layout by dragging:

- Column dividers to adjust column widths.
- Borders between pinned blocks to adjust their relative heights.

## 4. Too-small state

The dashboard enters the too-small state when the available window width or height is below the minimum required for the current column count. The width minimum is governed by the formulas in Section 3. The height minimum is 24 terminal rows.

While in this state:

- All dashboard functions stop.
- No dashboard content or controls remain active.
- Only the localized warning message is displayed.

The exact messages are:

| Language | Message |
| --- | --- |
| Turkish (`tr`) | `!! Pencere Boyutu Çok Küçük !!` |
| English (`en`) | `!! Window Size Too Small !!` |

When the window becomes large enough again, the dashboard resumes with all prior layout state and ratios preserved. Entering the too-small state must not clear, reorder, or reset columns, placements, or their ratios.

## 5. Settings file

The settings file is stored in the user's configuration directory:

- `$XDG_CONFIG_HOME/command-center/` when `XDG_CONFIG_HOME` is set.
- Otherwise, `~/.config/command-center/`.

The settings file contains the following fields:

| Field | Type / allowed values | Meaning |
| --- | --- | --- |
| `schema_version` | Version identifier | Identifies the settings schema so incompatible formats can be recognized. |
| `language` | `tr` or `en` | Selects the dashboard language and too-small message. |
| `theme` | One fixed palette ID: `sari`, `mavi`, `kirmizi`, `yesil`, `mor`, or `gri` | Selects one of the predefined dashboard palettes. Arbitrary theme IDs are not part of this contract. |
| `extra_column_enabled` | Boolean | Controls whether the optional extra column is present. |
| `layout` | Layout model from Section 2.4 | Stores columns and module placements, including their order and applicable ratios. |

A missing, malformed, or invalid settings file must not crash the dashboard. It is treated as unavailable and the dashboard starts with the first-launch default layout.

### 5.1 First-launch default layout

The default layout has three columns; the extra column is absent.

| Column | Default contents |
| --- | --- |
| Left | `todo-cli` pinned as the column's module. |
| Middle | The module list, ordered from top to bottom. |
| Right | `now-playing` above `AI overview`, both pinned in this column. |
| Extra | Absent; `extra_column_enabled = false`. |

The right-column placements must have height ratios that sum to 1.0. The precise split between `now-playing` and `AI overview`, and the initial column width proportions, are not specified by this first-launch definition.

## 6. Keys reserved by this contract

| Key | Reserved action |
| --- | --- |
| `o` | Open preferences. |
| `m` | Open the catalog full screen. |
| `Enter` on a selected block | Open that block's module. |
| `w` | Grow the selected block upward (increase height). |
| `s` | Shrink the selected block downward (decrease height). |
| `d` | Grow the selected block to the right (increase width). |
| `a` | Shrink the selected block to the left (decrease width). |
| `Esc` | Go back or close the current view. |

The resize-key meanings apply independently of the current dashboard view. Middle-column list entries remain fixed-size as defined in Section 2.2. The arrow keys move focus: ←/→ change column and return to the block last used there, ↑/↓ scroll inside the block and move to the neighboring block at its edge. Nothing wraps around, and columns without blocks are skipped.

## 7. Open decisions

The following decisions remain open and are not resolved by this contract:

1. **When to save the layout:** save after every change, or save only when the application quits.
2. **Side-column module movement keys:** which keys move pinned modules between the left, right, and extra columns. No Shift+arrow binding is assumed.
3. **Mouse resize resolution:** whether dragging uses terminal-cell resolution or pixel resolution.
4. **Arrow-key behavior:** decided; see Section 6.

## 8. Acceptance for this stage

- This document must be reviewed by Claude before any implementation stage begins.
- Stage 1 is documentation-only. No implementation code or UI code is included in this stage.
- The intended change is limited to `docs/layout-contract.md`; a README link is added only when the README already has a documentation section.
