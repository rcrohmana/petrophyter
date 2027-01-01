# Petrophyter Design System

This document is the binding contract for all UI work in Petrophyter.
**`themes/tokens.py` is the source of truth. The tables here are documentation.**
If this file and the code disagree, the code wins and this file needs a fix.

Rules are enforced by `tests/test_design_compliance.py` (plus the token tests in
`tests/test_design_tokens.py`). Never widen a whitelist without amending this document.

## 1. Principles

1. Neutral first, accent is scarce.
2. Hierarchy comes from spacing and type, not borders.
3. Data outranks chrome.
4. One radius, one border weight.
5. Nothing is modal unless it blocks.

Aesthetic: industrial scientific (cool grays, one technical accent, thin monochrome
stroke icons). Light theme is primary; dark has the identical key set.

## 2. Tokens

All values live in `themes/tokens.py`: `COLORS`, `TYPOGRAPHY`, `SPACING`, `METRICS`,
`PLOT_COLORS`, `PLOT_CHROME`, `PLOT_COLOR_OVERRIDES`. UI code reads colors through
`themes.colors.get_color` / `get_plot_color` / `get_plot_chrome`, or through the
rendered QSS. `light` and `dark` must have identical keys (`test_theme_key_parity`).

### 2.1 Colors

| Token | Light | Dark | Use |
|---|---|---|---|
| `bg_base` | `#F0F2F4` | `#17191D` | Window, menu bar, toolbar, Data Browser, table headers |
| `bg_surface` | `#FFFFFF` | `#1F2227` | Content area, inputs, tables, plot figure/axes |
| `bg_sunken` | `#E8EAED` | `#131518` | Disabled fills, progress track |
| `bg_hover` | `#E9EBEE` | `#262A30` | Hover |
| `bg_pressed` | `#DFE2E6` | `#2C3138` | Pressed |
| `border` | `#D5D9DE` | `#2E3238` | Hairlines, grid |
| `border_strong` | `#B8BEC5` | `#3D434B` | Header underline, spines, scrollbar handles |
| `text_primary` | `#1F2328` | `#D5D9DE` | Body text |
| `text_secondary` | `#57606A` | `#9AA1A9` | Labels, icons, plot text |
| `text_muted` | `#798089` | `#6E757D` | Captions, placeholders |
| `text_disabled` | `#A5ABB3` | `#4E545B` | Disabled text |
| `text_on_accent` | `#FFFFFF` | `#FFFFFF` | Text on accent fills |
| `accent` | `#3D6E96` | `#5B8DB8` | See accent rule below |
| `accent_hover` | `#356185` | `#6C9CC4` | Primary button hover |
| `accent_pressed` | `#2E5677` | `#4A7CA6` | Primary button pressed |
| `accent_subtle` | `#E4EDF4` | `#243240` | Selection background, info banner |
| `accent_muted` | `#9EB6CA` | `#3D5F7F` | Disabled slider fill |
| `focus_ring` | `#8FB0CC` | `#7DA5C9` | Slider handle focus border |
| `success` | `#2E7D46` | `#57A773` | OK status |
| `success_subtle` | `#E6F2EA` | `#1E2C23` | Success banner |
| `warning` | `#B26A00` | `#C98A2E` | Warning status |
| `warning_subtle` | `#F7EEDF` | `#2E271B` | Warning banner |
| `error` | `#B3382E` | `#C75E55` | Error status |
| `error_subtle` | `#F6E7E5` | `#2E1F1E` | Error tint |
| `tooltip_bg` | `#2B2F34` | `#33383F` | Tooltip |
| `tooltip_text` | `#F0F2F4` | `#E4E7EA` | Tooltip |

**Accent rule.** Accent is allowed only on: the Run Analysis button, the active-tab
underline, selection, focus, ghost links, and the info banner.

### 2.2 Typography

- Family: `Segoe UI`; numeric data: `Consolas`. Set once in `main.py`:
  `app.setFont(QFont("Segoe UI", 9))`.
- Scale (pt): `font_caption` 8, `font_body` 9, `font_subheading` 10, `font_max` 11.
  Nothing larger than 11pt anywhere.
- Weights: 400 and 600 only.
- Section titles: 8pt, 600, capitals, 1 px letter spacing, `text_muted`. They are made in
  one place, `ui/widgets/section.py`: `section_label(text)` (`QLabel#SectionLabel`, over a
  form) and `SectionBox(title)` (a flat `QGroupBox` that owns its body); both are drawn the
  same. Write the title in sentence case; the capitals are added there (QSS has no
  `text-transform`). A name from the data in a title (a well, a zone, a count) is passed
  as the `detail` of `SectionBox.setTitle(title, detail)` and keeps its case.
  Sub-section titles and lines that name what a panel shows: `subsection_label(text)`,
  8pt 600 `text_secondary`, mixed case (`QLabel#SubsectionLabel`).
- Units have one spelling: `ohm.m`, `g/cc`, `µs/ft`, `°F`, `mD`, `v/v`, `psi`, `dyne/cm`,
  `ft`. The method reference texts (`modules/lrlc/methods.py`) are ASCII by their own test
  and write `us/ft` there.
- Numeric table cells: Consolas 9pt right-aligned, applied by the shared
  `PandasTableModel` (`ui/widgets/table_model.py`).

### 2.3 Spacing and metrics

| Token | Value |
|---|---|
| `SPACING` xxs / xs / sm / md / lg / xl / xxl | 2 / 4 / 8 / 12 / 16 / 24 / 32 px |
| `table_row_height` | 26 px |
| `window_min_width` x `window_min_height` | 1100 x 700 px |
| `radius` | 3 px (the only radius) |
| `control_height` | 26 px |
| `toolbar_height` | 34 px |
| `panel_min_width` / `default` / `max` | 220 / 300 / 480 px (Data Browser) |
| `params_window_width` x `height` | 640 x 680 (min 560 x 420) |
| `params_page_list_width` | 180 px |
| `splitter_handle` | 4 px |
| `scrollbar_width` | 10 px |

No shadows, no gradients, one 1px border weight.

### 2.4 Plot tokens

- `PLOT_COLORS`: curve colors (GR green, RHOB red, NPHI blue, ...). Industry convention,
  theme independent, **never change a value**. Named entries replace former inline
  colors: `GR_FILL`, `FORMATION_TOP`, `SW_DEFAULT`, `DEFAULT_HISTOGRAM`, `RES_FILL`.
- `PLOT_CHROME[theme]`: `figure`, `axes` = `bg_surface`; `grid` = `border`;
  `spine` = `border_strong`; `text` = `text_secondary`; `crosshair` = `text_muted`;
  `selection` = `accent`.
- `PLOT_COLOR_OVERRIDES["dark"]["RT"]` = `text_primary` (black RT is unreadable on dark).
- `BAD_HOLE_FLAG` is a neutral slate: the Flags track already uses green, red and blue for what is
  good or screened, and bad hole is a remark about the reading, not a verdict on the rock.
- Log templates: `CALI`, `BIT_SIZE`, `RM`, `RXO` and `NPHI_TRACK` (NPHI, lighter on the dark theme)
  for curves; `GAS_CROSSOVER`, `SHALE_FILL` and `WASHOUT_FILL` for fills between curves, which are
  translucent; `BV_HYDROCARBON`, `BV_FREE_WATER`, `BV_BOUND_WATER`, `BV_MATRIX` and `BV_CLAY` for the
  opaque layers of the Bulk Volume track. A layer can be absent and bring any two others side by
  side, so every pair was checked for colour blindness in both themes. A template names a colour by
  its key, never by value.
- Rock types are ordered (rock type 1 is the lowest flow zone indicator), so they share one ordinal ramp,
  `ROCK_TYPE_RAMP`: ten perceptually uniform steps from dark to light that read on both themes and do not
  change with the theme. With n types, the ramp is sampled at n evenly spaced steps through
  `themes.colors.get_rock_type_color(rock_type, n_types)`; the Rock Type log track and the Rock Typing tab
  both use it, so a rock type has one colour everywhere. `ROCK_TYPE_NONE` (in `PLOT_COLORS`) is the neutral
  grey of unassigned samples (`ROCK_TYPE` 0). Weak assignments (log-derived, or close to a boundary) are
  faded and hatched, never given a different hue.
- Matplotlib annotations, edges and bboxes take colors from `get_plot_chrome()` or
  `get_plot_color()`, never from literals.

## 3. Theming architecture

- `themes/template.py`: one QSS template (`string.Template`, `$token` placeholders).
- `themes/renderer.py`: `render_qss(theme, qss_icon_dir)`; raises on an unresolved token.
- `themes/theme_manager.py`: `set_theme` clears the icon cache, applies the rendered
  QSS and a QPalette built from tokens, then runs callbacks.
- Dynamic styling in `ui/` uses Qt properties only: `themes.helpers.set_status(widget,
  "success" | "warning" | "error" | "muted" | "accent" | None)` and the `variant`
  property (`"primary"`, `"ghost"`, `"link"`) on buttons. Look is defined in the
  template via attribute selectors. Object names used by the template:
  `SectionLabel`, `SubsectionLabel`, `PlaceholderLabel`, `AboutTitle`, `QcChip`,
  `InfoStrip*`, `NotificationBanner`, `WellIndicator`.
- Icons are cached per theme, and a stored `QIcon` never recolors itself. Any widget that
  calls `setIcon(get_icon(...))` once must re-set it in a `refresh_theme()` that
  `MainWindow._handle_theme_change` calls (done for the Parameters window, Load Summary dialog,
  banner, Data Browser, tabs and interactive log).
- **No `setStyleSheet` anywhere in `ui/`.**

## 4. Components

### 4.1 Buttons: three variants

| Variant | Look | Rule |
|---|---|---|
| Primary (`variant="primary"`) | `accent` fill, `text_on_accent`, weight 600 | Run Analysis only |
| Standard (default) | `bg_surface`, 1px `border`, `text_primary` | Everything else (Merge, Calculate, Apply, Download, dialogs) |
| Ghost (`variant="ghost"`) | transparent, `text_secondary`, hover `bg_hover` | Toolbar icon buttons, banner close, inline link-style actions |

All: 26px, 3px radius, 12px horizontal padding. A `link` variant exists in the
template for text-only actions.

### 4.2 Inputs

`bg_surface`, 1px `border`, 26px, 3px radius. Focus: 1px `accent` border. Disabled:
`bg_sunken` + `text_disabled`. Checkbox and radio indicators are 14px with a 1px
`border_strong` outline on `bg_surface`. A checked checkbox fills with `accent` and shows the
Lucide `check` tick (2px corner radius). A radio is a circle (the one round shape, exempt from
the 3px radius) whose checked state is a thick `accent` ring with a `bg_surface` center. Combo and spin arrows are Lucide chevrons injected through
the QSS `image:` URLs (`$qss_icons`, written by `ensure_qss_icons`). Combo popup:
`bg_surface`, selection `accent_subtle`.

### 4.3 Tables

Header `bg_base`, 8pt 600 `text_secondary`, bottom border `border_strong`. Rows
`bg_surface` with hairline separators, no zebra, no grid lines. Selection
`accent_subtle` + `text_primary`. Numeric cells Consolas 9pt right-aligned. Score
columns may color by threshold (>=90 success, 70-89 warning, <70 error): the only color
inside tables.

Every table is passed to `style_table(table)` (`ui/widgets/tables.py`) where it is made:
one row height (`table_row_height`), no alternating colours, and no column of row numbers
except for a preview of data rows (`row_numbers=True`: Export and Petrophysics). Row names that
must stay in view while a wide table scrolls are row headers (`row_names=True`: Zones).

### 4.4 Section headers

`QGroupBox` borders are styled away globally (`border: none`, 8pt muted title), so
group boxes act as flat headed sections. Use `SectionBox`, never `QGroupBox` itself, and
do not add bordered boxes. The template keeps `QFrame#SectionHeader` rules, but no code
uses them.

Two ways to fold, by what is folded:

- **Settings that are seldom changed**: `FoldSection` (`ui/widgets/fold_section.py`), folded
  at first. Its header counts the values that differ from the defaults, and the owner opens
  it when the count is not zero or when it needs attention, so no setting is hidden
  (LRLC Screening: Indicators, Curves; LRLC Rt deconvolution and elastic flag: Advanced
  settings; Rock Typing: Settings; Machine Learning: Advanced).
- **Sections of a report**: `SectionBox.set_foldable(key)`. A click on the title folds the
  section to its title line (mark before the title: right when folded, down when open);
  the state is kept in the settings under `ui/folded/<key>`. A folded section keeps its
  widgets, so code that fills them is not affected, but hides them, so that none takes the
  focus or a key; they keep their room, so the section keeps its width, and they come back
  when it opens, except those their owner hid (every section of Data QC, Petrophysics and
  Summary, and Crossplots in Log Display, which is open at first and is not redrawn while
  folded).
- **Subjects of a report, one page each**: where the sections of a report are read one
  at a time and each has a verdict, they are the tabs of one `QTabWidget` in the order of
  the work, not a long page. Diagnostics is the model (`PAGES` in
  `ui/tabs/diagnostics_tab.py`): Issues, Shale, Porosity, Saturation, Permeability, Net
  pay, Core; short titles, so that all of them fit the minimum window. Each tab has a status dot taken from the verdict line of
  its page (`success`, `warning`, `error`, `off` when there is none); Issues also counts
  its rows. A page that has nothing to show yet stays, and says what fills it with
  a link (Core: **Open Core Data…**). The sections of such a page do not fold.

**The primary action is in view.** At the minimum size of its window
(`Tool.min_size`), the primary action of a tool is seen without scrolling: the action
comes before the settings it depends on least (Saturation-Height: the step **Fit curves**
has only the four fit settings above **Fit**), or stays below a scrolling column (Machine Learning: the checks and Train), and
the actions are laid two to a row instead of scrolling sideways (Export).

### 4.5 Info strip (`ui/widgets/info_strip.py`)

Replaces `MetricCard`. A row of label/value blocks separated by hairline rules,
transparent, no boxes. Label 8pt uppercase `text_muted`; value 10pt 600
`text_primary`. API: `add_block(key, label)`, `set_value(key, text)`,
`set_status(key, status)`, `value_label(key)`. Used by QC, Petrophysics, Diagnostics and
Summary tabs.

### 4.6 NotificationBanner (`ui/widgets/notification_banner.py`)

Variant icon (16px), 9pt message, ghost close button (`x`). Kinds: `success`, `warning`,
`info` (subtle backgrounds with matching border). Failures are not banners: `show_message`
rejects other kinds. Non-modal. Two shapes of the one widget:

- **Card** (`card=True`): the notes of the main window, shown through
  `MainWindow.show_banner(kind, message)`. A small pop-up over the bottom of the Data
  Browser, as wide as that panel less `sm` on each side (with the panel hidden, the same
  corner of the window at the panel's default width). It is a child of the central widget
  and in no layout, so nothing moves when it comes or goes; `MainWindow._place_banner`
  puts it there on `shown`, on a resize, when the divider moves and when the panel is
  shown or hidden. A text taller than 132 px scrolls inside the card. The buttons
  (**Earlier (n)**, the action) are on a second row, shown only when there is one, and go
  one under the other when the card is too narrow for both. A
  success card with no action, or whose action is only a shortcut to a tool
  (`leaves=True`: Open Log Display after a run), leaves after 10 s, not while the pointer is on it; a
  warning or info card stays until it is closed or replaced. No shadow: the 1px border of
  its kind is what lifts it from the list.
- **Strip** (default): one slot in a layout, above the content it is about. Used at the top
  of the Parameters window for notes about an action of that window. It never leaves by
  itself.

### 4.7 Status indicators

- `StatusDot` / `dot_pixmap(status, size=8)` in `ui/widgets/status_dot.py`: filled 8px
  circle painted with `QPainter`. **Not a Lucide icon**: Lucide `circle` is an outline
  ring. `dot_pixmap` statuses: `success`, `warning`, `error`, `off`. The `StatusDot`
  label widget takes kinds `ok`, `warn`, `off` instead.
- QC chip in the status bar: `QC 80/100`, 8pt 600, status by threshold (>=90, 70-89, <70).
- Stale-results label: `MainWindow.stale_label` (objectName `StaleLabel`), a permanent
  status-bar label reading `Out of date: run the analysis (F5)`. It takes the
  `warning` status via `set_status`, appears when parameters change after a successful
  analysis, and is cleared on analysis start and on New Project.

### 4.8 Empty states and progress

Placeholders: centered, `text_muted`, `QLabel#PlaceholderLabel`, plain instruction
text (for example `Run analysis to view diagnostics`). Progress: status-bar
`QProgressBar`, 6px tall, `accent` chunk on `bg_sunken`, visible only while working.

### 4.9 Scrollbars and splitter

Scrollbars 10px, flat, no arrow buttons, handle `border_strong` (hover `text_muted`).
Splitter handle 4px, `bg_base`, `border_strong` on hover. The main splitter (Data Browser |
workspace, `QSplitter#MainSplitter`) is 5px with a 1px `border_strong` line in the middle,
`accent` under the pointer and while dragged.

The Interactive log has a depth scroll bar of its own (`InteractiveLogPlot.depth_bar`). The wheel moves
the log along the well and `Ctrl`+wheel zooms; with the whole well in view the wheel scrolls the page.
The mouse never changes a horizontal scale, and the view stops at the ends of the well. What stands
under the log (`ReadoutLabel`) has a fixed height, so the pointer never resizes the log.

### 4.10 Plot chrome

Figure/axes `bg_surface`, grid `border`, spines `border_strong`, text `text_secondary`.
Curve colors are untouched. The matplotlib toolbar icons come from `get_icon` and are
re-applied in `PlotWidget.update_theme_colors()` so they recolor on theme change.

**Interactive log** (`ui/widgets/interactive_log.py`, `ui/widgets/track_header.py`):

- Nothing is drawn over the curves but formation and zone names, core plugs and the crosshair. What
  a track holds stands in its `TrackHeader`, an item of the same layout column, so header and track
  always have the same width. All headers have the height of the fullest one; more than eight rows
  are counted in a last line and listed in the tooltip.
- Depth values are on `depth_track` only. It owns the depth axis: the curve tracks are linked to it,
  and it is never hidden. All plot areas start and end level.
- A header row takes its colour, dash and width from the curve, and its values from what the track
  shows now. A row on the scale of the row above does not repeat the values.
- Core plugs use `CORE_POR` and `CORE_PERM` with an outline in the plot text colour, and are never
  thinned out. One beyond the scale is hollow, at the edge.
- The tracks come from a `TrackTemplate` (`ui/widgets/track_templates.py`): a track lists its curves and
  fills, or names a *content* that is made from the results (`porosity`, `bulk_volume`). Code asks
  `template.index_of(content)` for a track, never a fixed number. Standard Evaluation must stay as it
  is: `tests/golden/standard_evaluation.json` records it.
- Fills and layers are `BandItem`s (`ui/widgets/log_fills.py`) under the curves, on the same samples as the
  curves. They are not smoothed, leave a gap at missing samples, and end where two curves cross.
- A template that cannot be read or drawn gives Standard Evaluation and a warning banner, never an
  empty log or an exception.
- Hidden tracks and curves are kept per template and are a matter of the view: they are counted on the Tracks & Curves button
  and never reach the results. Its menus are `CheckMenu`s, which stay open while items are ticked.

**Classic log.** Standard Evaluation is drawn by `CompositeLogPlot.plot_petrophysics_summary`, any other
template by `ui/widgets/classic_template.py`, from the curve configuration of the Interactive engine
(`template_curve_config`), so a curve has one scale and colour in both.

**Track Editor** (`ui/widgets/track_editor.py`): a window that does not block the log and edits the
template the log shows. Changes are written by themselves (section 5.1: a setting, so no Apply); an
invalid one waits with its reason in a `ReasonLine`. What cannot be changed (built in, or from a session)
is shown disabled with a link to copy it. Colours are chosen from the named lists `CURVE_COLORS` and
`FILL_COLORS`, which are keys of `PLOT_COLORS`, so both themes have them.

### 4.11 About dialog

App name uses `QLabel#AboutTitle` (11pt 600), version line `SubsectionLabel`, sections
separated by plain hairline rules. License-table HTML takes its border color from
`get_color("border")`. Version comes from `version.py` (`APP_VERSION`,
`APP_VERSION_DISPLAY`).

### 4.12 Data tree (Data Browser, `ui/data_browser.py`)

- Read-only `QTreeView` on `bg_base`; shows data and status, never an input control.
  Enforced by `test_data_browser_is_read_only`.
- Two columns: Name (9pt, group nodes 600) and Info (8pt, `text_muted`, right-aligned).
  Curve role tags (`GR`, `RHOB`, `NPHI`, `DT`, `RT`) are 8pt 600 `text_secondary`.
- Icons 16px (`file-text` LAS, `activity` curves, `layers` tops, `database` core, `sigma`
  results). Status is an 8px dot from `dot_pixmap`, never colored row text.
- One root per well of the project, in load order. The root shows the well name, its
  depth range and a status dot (`off` loaded, `success` analysed, `warning` out of date,
  `error` failed). The active well's root is bold with the `crosshair` icon and starts
  expanded; other wells use `cylinder` and start collapsed. Clicking any item makes its
  well active (`well_selected(str)`); the root menu adds Set as Active Well and Remove
  Well (`remove_well_requested(str)`, confirmed by the main window).
- Width 220 to 480px (default 300), set by dragging the main splitter; neither side collapses. Empty state: `No data loaded` with an
  `Open LAS File(s)...` link.
- Selection `accent_subtle`; hover `bg_hover`; unloaded and merged-away sources are muted.
- Context menus reuse the main window's `QAction` objects (passed in via `set_actions`),
  chosen per node kind: Open LAS on well and LAS nodes, Curve Mapping on
  curve nodes, Open Tops and Analysis Scope on tops, Open Core and Core Matching on core,
  Run Analysis on results. Double-clicking a "Not loaded" tops or core node, or a curve
  node, emits `action_requested(str)` (`open_tops`, `open_core`, `page_curves`); the
  Results group or a result opens the log (`tool_log`), loaded core its Diagnostics page
  (`diag_core`), Pc data step 1 of Saturation-Height (`shf_data`). Pc data and a deviation
  survey have a row only in a well that has them. A double click that opens a tool does not fold the group. On a well that is
  not active, Open Tops and Open Core make it the active well first.
- A formation with zone parameters (project · zone or this well's well · zone) carries a
  marker and a tooltip listing them. Double-clicking a formation without them emits
  `show_zone:<ZONE>` (Log Display at its depths); with them it emits
  `action_requested("edit_zone:<ZONE>")`; the main window sets the Well scope with that
  zone and opens the Zones page.

### 4.13 Parameters window (`ui/parameters_window.py`)

- A `QDockWidget` of `MainWindow` (v2.3.3; a modeless dialog before), created once, shown and
  hidden. Docked at the right by default (left is allowed), so what a value changes stays in
  view; floating, it is a window of its own for a second screen. Switched by its title bar or
  **View > Dock Parameters Window** (`panel-right`, checkable). Title `Parameters`, floating
  `Parameters — Petrophyter`.
- Docked it is 400 px wide, minimum 380: with the narrowest Data Browser and the widest tool
  minimum that still fits `window_min_width`, so opening it never widens the main window.
  Floating it starts at 640x680. The settings keep docked or floating, the docked width (only a
  drag of the edge changes it) and the floating geometry. It starts closed.
- Under 560 px (`params_window_min_width`) it is compact: a box above the page
  (`ParamsPageCombo`) replaces the page list and the footer line stands above its buttons. This
  follows the width, not the dock state. A page, Uncertainty and Zones (tables) apart, needs no
  sideways scroll at 380 px.
- It opens on its first page
  (`scope`) every time it is opened from **Parameters Window**; a page's own menu action
  opens that page. A page is shown from its top. While the window is open, **Parameters
  Window** only raises it and focuses its page list. `Esc` closes it only while it floats.
- Left (from 560 px): 180px page list under non-selectable group labels ANALYSIS / PARAMETERS / UNCERTAINTY / SCOPES;
  selected row `accent_subtle` with a 2px `accent` left bar. Right: stacked
  pages in a scroll area. Footer: what changed since the last run, Revert to last run, Run
  Analysis (`play`) and Close, all Standard; no Primary button. Run Analysis follows the menu
  action (state, and the reason as its tooltip) and is never the default button.
- Pages (key: title): `scope` Analysis Scope, `curves` Curve Mapping, `vshale` VShale,
  `rock` Rock Properties, `porosity` Porosity Method, `sat` Saturation Models, `perm`
  Permeability, `core` Core Matching, `cutoffs` Cutoffs, `uncertainty` Uncertainty: the order of
  the calculation. Gas correction is a section
  of `porosity` (it corrects PHIE), not a page. The `PAGES` tuple is the source of truth; each page is reachable from one menu action
  (`test_parameter_menus_cover_pages`, in `tests/test_main_window_chrome.py`).
  `EXTRA_PAGES` adds `zones` Zones under a SCOPES group label (no menu action).
- Scope bar (`ui/widgets/scope_bar.py`) above the pages: checkable `Project` /
  `Well: <name>` buttons (the checked one Primary), a `Zone:` combo (`All zones` plus the
  zones in scope) and a `text_muted` caption ("Values for every well", "UPPER in
  BKS-01"). In the compact (docked) window the zone is on a second row (`set_compact`); the
  well button shortens a long name (`ElidingButton`, the whole name in its tooltip). It drives `AppModel.set_edit_scope` and follows `scope_changed` back. At the
  flat project scope the pages look exactly as before.
- At any other scope each scoped field gets a `FieldModeControl`: a 22px tool button
  whose menu holds Auto (`refresh-cw`, only where the parameter supports it) / Manual
  (`sliders-horizontal`) / Inherit (`layers`), then Copy to… (`copy`) and Set as project
  default (`house`). Inherited values use the muted input state with a tooltip naming
  the source; out-of-range values use the warning input state. Fields that cannot be set
  at the edited scope are disabled with a tooltip.
- Zones page (`ui/widgets/zone_grid.py`): a `QTableWidget`, one row per zone, columns
  Zone, a, m, n, Rw, Rsh, ρ matrix, the three cutoffs, and a read-only GR clean–shale.
  Muted cells inherit; typing sets, clearing inherits, `auto` sets Rw / Rsh to Auto.
- Temperature section (`TemperatureGroup`) on the Saturation Models page: Correct
  resistivities for formation temperature, Surface temp, Gradient with an Auto checkbox,
  Datum depth, Rw ref. temp, Rsh ref. temp (`not set` at its minimum), Waxman-Smits B from
  temperature, a `muted` note `Rw is corrected, Rsh is not` (shown only with the correction
  on, a manual Rsh and no Rsh ref. temp) and a `muted` live readout of the temperature at
  the log ends and the header gradient. Well-scoped (the Rsh reference temperature is also
  zone-capable, like Rsh).
- Zone diagnostics reuse two states, never a dialog. In the Summary Zones table a zone row
  is colored `warning` (no net reservoir) or `text_muted` (info: no data, no gross, no net
  pay), with the reason as a tooltip on the zone, top and bottom cells. In the Zones grid the
  limiting cutoff cell of the active well, at Well scope and only while its run is fresh,
  takes the same two colors and tooltip. A zone with `ok` status shows nothing.
- Apply-to-shale buttons act only at the flat project scope.
- Live apply: no OK/Cancel/Apply. Edits emit `parameters_updated`. Calculate buttons
  use the `calculator` icon, "Apply Calculated" buttons the `check` icon. Calculate
  results show as status text under the button, never in a popup.
- Run Analysis of the toolbar stays the only accent control; F5 works while this window has focus.

### 4.14 Load Summary dialog (`ui/widgets/load_summary_dialog.py`)

Modal task dialog shown when two or more LAS files are opened (File > Open LAS File(s)). Files are parsed on a worker thread first. Contents: a note line
("Files in the same group are merged into one well. Files from different wells are never
merged."), a file table (File, Well, Key, Depth range, Step, Curves, Notes, Group combo),
Step (ft) and Gap limit spin boxes (enabled only when a group holds more than one file),
`Load N wells` (Standard) and `Cancel`. Files that failed to parse are shown disabled with
their error. The OK button is disabled, with a tooltip naming the files, when a group mixes
wells whose identities differ. A single file loads directly without the dialog.

### 4.15 Multi-well import dialog (`ui/widgets/well_import_dialog.py`)

Modal task dialog (1180x680) that assigns a tops or core file with a well column to the loaded
wells. Opened by File > Open Formation Tops... / Open Core Data... / Open Pc Data... and the
same entries elsewhere when the file has a well column; each kind of data has one entry. The file is parsed before
the dialog opens; a file without a well column or one that cannot be parsed never reaches it
(banner or `QMessageBox.warning`). The dialog only edits an `ImportPlan` (`modules/well_import.py`)
and never touches the model; the main window applies `dialog.plan` after OK. Title
`Assign formation tops` or `Assign core data`.

Layout, top to bottom, 16px margins and 12px spacing:

- A file line (name, delimiter or sheet, encoding, `decimal comma`) and a `PlaceholderLabel`
  note ("Each well in the file is assigned to a loaded well. Nothing changes until you confirm;
  existing data is kept unless you choose Replace.").
- A row of column combos, one per role (tops: Well, Formation, Top, Bottom; core: Well,
  Depth, Porosity, Permeability, Grain density), each listing the file's headers and `none`.
  A change re-parses the file and keeps the user's manual matches and actions.
- An options row: Depth unit combo (Auto, M, FT) with a `PlaceholderLabel` result
  (`detected: metres`, `detected: feet`, `not detected; choose M or FT`); checkbox
  `Blank well cells continue the well above`; for tops a combo `Last formation: extend to log
  bottom` / `stop at its top`; a Sheet combo (only for a workbook with several sheets); for core
  a checkbox `Core depths are TVD; use them as measured depth` (only when the depth column is
  TVD).
- A message label: the plan notes in `warning` when there are any, otherwise `muted`; a
  parse error after a change of option replaces it with `error` text.
- A preview table (at most 5 rows, 170px) of the selected file well, each column headed by its
  mapped role.
- The well table, one row per file well (spellings grouped): File well, Rows, Depth range (ft),
  Match combo (loaded wells and `Skip`, or `Choose` while an ambiguous match is open), How
  (`UWI`, `API`, `name`, `manual`), Existing, Action combo, Porosity combo (core only:
  Percent, Fraction) and Notes (first note, 60 characters, `(+N)` for more, all in the tooltip).
  The tables have no cell editing; only the combos change.
- A `PlaceholderLabel` `Loaded wells not in this file: ...` when some wells receive nothing.
- A standard button box: `Assign to N wells` (`check` icon) and `Cancel`.

States and rules:

- Action: `Assign` (disabled) when the well has no data of this kind; `Keep existing` or
  `Replace` otherwise. Default: Replace when the existing data came from this same file, else
  Keep existing. Without a match the action is `Skip` and disabled.
- The OK button is disabled, with the reasons joined by line in its tooltip, while the depth
  unit is undecided, an ambiguous file well has no match, two file wells target one loaded
  well, TVD core depths are not confirmed, or no well would receive data.
- Cancel and closing the dialog change nothing.
- No modal popups inside the dialog: every warning is a note, a tooltip or the message label.
  After OK the result is one NotificationBanner (`success`, or `warning` when it lists any note).

The toolbar `WellSelector` combo (`ui/widgets/well_selector.py`) mirrors the project's
wells and is shown when there are two or more; it emits `well_selected(str)` only on a
user choice.

### 4.16 Menu bar and the LRLC Workbench

- Menu bar order, left to right, follows the work: File, Parameters, Run, Interpretation,
  View, Window, Help (`test_menu_order`). One menu holds one kind of entry.
- File: data, session (save, save as, load), Export and Save Merged LAS, Exit.
- Parameters: Parameters Window (`Ctrl+P`), then every page of the window, separated by the
  page's group in `PAGES`.
- Run: Run Analysis, Run All Wells, Stop analysis, a separator, Run Uncertainty, Stop Monte
  Carlo. Commands only.
- Interpretation: the tools of the registry (`ui/workspace.py`) in three groups split by
  separators (Data, Results, Specialized), each with the icon and shortcut of the registry
  (`Ctrl+1` to `Ctrl+9`, `Ctrl+0`). Export (`Ctrl+E`) is a tool of the registry but sits in
  File. An entry that opens a tool belongs here and appears once.
- LRLC Panels (`activity`), a submenu right under LRLC Workbench, holds what opens the
  workbench on a panel or section: LRLC Screening... (`Ctrl+L`), Rt Cutoff Overlay...
  (`scissors`), Variable m/n..., a separator, Laminated Sand Rt (Hagiwara)..., Pyrite
  Correction..., Radial Invasion Correction..., Rt Deconvolution... (v1.14.0, opens the
  Remediation page `decon`), a separator and the checkable Shoulder-bed Guard. Menus list only
  entries that exist; there are no disabled placeholders.
- View: Data Browser, Dock Parameters Window, the Rendering submenu (`monitor`: Automatic `wand-sparkles`, GPU `zap`,
  Software `cpu`, exclusive), Theme.
- Window: Tabbed View (`panel-top`) and Sub-window View (`app-window`), exclusive; the Layouts
  submenu (`layout-grid`, the `PRESETS` of `ui/workspace.py`); Tile
  (`layout-grid`) and Cascade (`copy`), enabled in sub-window view; Close (`x`, `Ctrl+W`) and
  Close All (`circle-x`); then the open tools, the open one ticked, filled when the menu opens.
  While the start page is shown, every entry is disabled. Help holds Scientific
  References... (`book-open`), which opens a read-only dialog with Export BibTeX....
- Every iconed menu action is in `_action_icons`, so icons follow the theme.
- The LRLC Workbench tab (`ui/tabs/lrlc_tab.py`) follows the Saturation-Height tab: one content
  page of five panels (Screening, Diagnosis, Remediation, Validation, Methods; the screening is
  always on, so there is no enable page and no switch), scrolling pages, a controls column
  of 320 to 380 px, `SectionLabel` headings and a status line. The zone selector of the tab
  header drives every panel; no panel has its own. It writes only through `LrlcService` and
  never runs the analysis (it emits `stale_requested`).
- Remediation (`ui/widgets/lrlc_remediation.py`) is master-detail, one level deep: a list of
  about 260 px on the left (styled like the Methods list, non-selectable headings "Rt
  corrections" and "Saturation", each row with its state for the zone in `muted` text) and a
  `QStackedWidget` of pages on the right, each page in its own scroll area so the header row
  and the list stay put. No tabs inside the panel and no nested group boxes: pages use
  `SectionLabel` / `SubsectionLabel` headings over forms. The header row is only Apply to
  and the line that says where changes go and what was written. One save rule (5.1): every
  control of every page, the Rt step switches and the chain options included, is written a
  moment after it changes, at the scope of Apply to; there is no Apply or Discard button.
  A change still waiting is written first whenever the well, the zone or Apply to changes.
  "Apply fit", "Apply proposal", "Apply core CEC" and "Apply header Rmf" fill the form, which
  writes them the same way.
  Each page puts the inputs most zones need first and the tuning values under an "Advanced"
  `SectionLabel`. On the Rt deconvolution page and in the Screening elastic section (v1.14.0)
  the tuning values are a collapsed "Advanced settings" section that opens by itself when a
  value differs from its default. Notes stay only when they are actionable, in one line;
  a missing curve role is one warning line with a link button to Screening > Curves.
- The Rt deconvolution page (`ui/widgets/lrlc_decon_page.py`, `DeconMixin`, mixed into the
  Remediation form; plot in `lrlc_decon_plot.py`) sits in the list directly after Overview. It
  holds the step switch, the reference curve and tool presets (with the generic badge), the
  response width, Propose, the response-width sensitivity line, the boundary editor (add,
  remove, delete or restore a boundary, Reset edits, Apply proposal), the window table and the
  counts. Propose runs in a `QRunnable` (`DeconWorker` in `services/lrlc_service.py`) on a
  snapshot of the well taken on the GUI thread; it writes nothing, and only Apply stores the
  settings and the boundary edits. The step switch is disabled, with the reason, when the
  guard blocks the step because RT is marked shoulder-bed corrected.
- Screening gains an Elastic flag section (`ui/widgets/lrlc_elastic_section.py`) below the Rt
  cutoff overlay: the switch (written at once, like the other Screening switches), the
  curves it reads with a link to Curves when DTS is missing, a zone table, two crossplots of
  the relative AI and Vp/Vs against porosity, and the thresholds under Advanced settings with
  Set here / Inherit per value. The Method & Reference strips of Screening are one line
  (`compact=True`), like those of the Remediation pages; Diagnosis keeps the equations.
- The Pickett plot (`ui/widgets/lrlc_pickett.py`) draws the iso-Sw lines with the variable m
  model for a single zone in Curve mode, with a note under the plot, and keeps the constant
  m otherwise.
- Each tool carries a Method & Reference strip (`ui/widgets/method_box.py`): title, typeset
  equations, short citations with a "(to verify)" mark on unconfirmed ones, and a link that
  opens the Methods panel at that method. On the Screening and Remediation pages the strip is one line
  (`compact=True`: title, citations, link; no equations). Opened from a strip, the Methods
  panel shows a "Back to ..." link to the panel and page the strip is on. The Data Browser zone node has the context action Analyze as LRLC candidate
  (`activity`); the browser stays read-only.
- Plot colours for the new curves (`RT_SW`, `RT_CUT`, `BVW`, `LRLC_FLAG`,
  `WATER_FREE_FLAG`, and from v1.14.0 `RT_DECON` and `ELASTIC_FLAG`) are plot tokens with
  dark overrides, like the other curve colours. `RT_DECON` is drawn dotted on the resistivity
  track and `ELASTIC_FLAG` is shaded on the flags track in both log displays; `AI` and `VPVS`
  appear in the cursor readout only.
- The LRLC report (`modules/lrlc/report.py`, pandas only) builds three frames (zones, Rt
  correction chain, references) from the run summaries; `services/export_service.py` writes
  them as the `LRLC` sheet (three stacked tables) and, for a CSV export, as the sidecars
  `<name>.lrlc_zones.csv`, `.lrlc_steps.csv` and `.lrlc_refs.csv`, only when a well has an
  LRLC run. Session format 2.8 is written only when the elastic flag, the `decon` step or a
  `dec_*` / `el_*` setting is used.

### 4.17 Machine Learning tab (`ui/tabs/ml_tab.py`)

- Sits between **LRLC Workbench** and **Summary**; also **Interpretation → Machine Learning**. Without scikit-learn the tab shows one placeholder line.
- Four steps (4.20): `1  Data and features` (task, target, wells; features), `2  Train and validate` (model, how to test, Advanced; the gate text, **Train** and **Cancel** stay in view under them; the model card), `3  Register and apply` (the model list with a status: Trained, Not registered, Out of date: retrain, Out of date, Display only; its actions; the model card) and `4  Use in analysis` (the switch of the model selected in step 3).
- A disabled **Train** always says why, in the label and the tooltip. Failures and cancels are inline messages; only **Discard** asks for confirmation and lists the settings it resets.
- Nothing is kept or written implicitly: **Register model** keeps a trained model, **Apply to wells…** writes a prediction, and the choice to use an output in the analysis is a separate control.
- A modelled curve never looks like a measurement: dashed and labelled *(ML)* in the log views, `SYNTHETIC` in exports. Warning banners on the card (one training well, two folds, weaker than the baseline) use the standard status styles, not colour alone.
- Training and the analysis do not run at the same time: each disables the other's actions with a tooltip.

### 4.18 Workspace (`ui/workspace.py`)

- The tools (Data QC to Export) are listed in one registry: id, title, icon, shortcut, menu
  group, and whether the tool is redrawn lazily. A new tool is added there.
- `Workspace` is the only object that knows how the tools are shown. Other code opens a tool
  with `workspace.open(tool_id)` and reports changed data with `workspace.mark_dirty(tool_id)`;
  it never touches a tab bar or a sub-window.
- The tools are sub-windows of a `QMdiArea` in tabbed view, frameless, so the workspace looks
  like the tab widget: tabs keep their own width, the selected tab has the 2 px `accent`
  underline, and a 1 px `border` line runs under the tab bar (`QMdiArea QTabBar`).
- Each tab carries the icon of its tool from the registry, the same icon as its menu
  entry, in both presentations; `Workspace.refresh_theme` sets them again on a theme change.
- A lazy tool is redrawn when it is dirty and visible. Visible means: its sub-window is shown,
  not minimised and, in tabbed view, it is the open tool.
- Choosing a tab does not move the keyboard focus into the tool.
- **The main window** is at least `window_min_width` x `window_min_height` (1100 x 700), so
  it fits a 1366 x 768 screen; a tool that needs more than its share scrolls or folds
  (section 4.4). LAS files dropped anywhere on the window are opened as File > Open LAS
  File(s) opens them (`MainWindow.dropEvent`). Without a `.las` file, one `.json` is loaded as a
  session and one table (`.csv`, `.tsv`, `.txt`, `.xlsx`) shows a menu of what it can be opened
  as; its kind is not guessed. Anything else, and a drag made while Open is disabled or a task
  runs, is refused.
- **Status bar.** The QC score, the out-of-date label and the number of errors and warnings of the last run
  are `StatusChip`s: labels with a hand pointer that open Data QC, run the analysis and open
  Diagnostics > Issues. The Open LAS File(s) button of the toolbar has a menu (`MenuButtonPopup`)
  with the other data entries of File.
- **View and layouts on the toolbar** (v2.3.3), right of the well selector: the two view actions
  as icon buttons (`ViewButton`, the one in use on `bg_pressed`, not the accent) and **Layouts**
  (`InstantPopup`, chevron from the stylesheet), icon only under a window width of 1360 px. The
  well indicator comes last, so it is the first to go where the toolbar is too narrow. Under
  1360 px with several wells, Save and Stop are icons too, and the reason beside Run
  (`ElidingLabel`) is shortened, so the view buttons and Layouts stay.
- **Nothing open**: the empty area says `No tool is open.` (`PlaceholderLabel`) above an
  `Open a Tool` button with the menu of the **+** button, in both views.
- **Presets.** `apply_preset` opens the tools of a `Preset` in sub-window view, Log Display on the
  left with 58 % of the width (within the minimum sizes), the others in a column at the right; a
  second tool of the column needs the height for both minimums. The other tools are closed as by
  `close_tool`. Where the pair fits only without the Data Browser, `MainWindow` hides it and says
  so in the status bar; where it does not fit at all, the windows are tiled.
- **An arrangement follows the workspace.** After Tile or a preset, the windows are arranged again
  when the workspace changes size, as long as each is where the arrangement put it. The first
  window the user moves, opens or closes ends that.
- **Only what the user opens is open.** A new workspace opens `DEFAULT_OPEN` (Data QC); a
  tool that is not open has no tab and no window. This keeps the sub-window view free of
  windows below the fold that the user never asked for. A saved layout brings back the
  tools that were open.
- A tool is closed by the x of its tab, the x of its title bar, Window > Close or Close All.
  Closing removes that one sub-window; the others are not built again.
- **A tool that is asked for is seen.** In sub-window view, `Workspace.open` moves a window
  whose remembered place is not fully inside the visible part of the workspace to a free
  cascade place inside it, and puts a tool opened into an empty workspace at the top left
  corner. A window that is in view is never moved by opening it again.
- **Open a tool** (`plus`): a ghost button at the right end of the tab bar, in tabbed view only,
  lists the tools by group with the open ones marked. The `QMdiArea` has no corner widget, so the
  workspace places the button and keeps the tab bar shorter by its width.
- The former `QTabWidget` presentation has no menu entry. The environment variable
  `PETROPHYTER_WORKSPACE=tabs` still selects it, as a support fallback and for the tests.
- **Layout as data.** `layout_state()` gives the view, the open tools, the open tool, the
  maximised tool and each window's geometry; `apply_layout()` reads it back and refuses or
  skips what it does not understand (unknown tools, geometry that is not four sane integers,
  sizes under the tool's minimum are raised to it). It is stored in the settings
  (`ui/workspaceLayout`) on exit and in the session file under `workspace_layout`. The key
  does not raise the session version.
- **Windows keep their place** when a tool is closed or reopened and when the view changes;
  they are tiled only the first time the sub-window view is used.
- **Rendering** (`ui/rendering.py`). One probe per session creates an OpenGL context off
  screen and classifies what answers: a GPU, an OpenGL that runs on the processor (by its
  renderer name, or a version under 2.0), or none; a failure of the probe is "none". The
  Interactive log view gets an OpenGL viewport only when `rendering().use_gpu()`; it follows
  `changed` at run time. A curve that raises in pyqtgraph's OpenGL paint calls
  `fall_back`, which makes the session software and shows one warning banner. On the GPU
  curves keep their specified width and are antialiased; in software they are 1 px and not
  antialiased. The tests draw in software (`PETROPHYTER_RENDERING=software` in conftest).
- **Fewer points** (`ui/widgets/lod.py`). pyqtgraph's own clip-to-view and downsampling work
  along x and assume sorted x, so they do not fit a depth-vertical track. The log view keeps
  the full curves, draws the samples of the visible span plus one span each side, and
  reduces them to the lowest and highest value per pixel row. An item without content tells
  auto-range how far the full curves reach. Flag shading and the rock-type bands are not
  reduced.
- **Start page** (`ui/start_page.py`): shown in place of the tools while the project has no
  well. A centred column, 320 to 560 px: heading, one muted sentence, the default buttons
  Open LAS File(s)... (`folder-open`) and Load Session... (`folder-input`), the recent files
  as ghost buttons (file name, folder; path in the tooltip; missing files disabled), a
  `link` button to clear them, and the next steps as muted text. No primary button: that
  stays Run Analysis. Tools under the start page are not redrawn.
- **Sub-window view.** The sub-windows have their frame and title bar, drawn flat by
  `_FlatWindowStyle`: a 28 px `bg_sunken` bar with the tool icon and title at the left, plain
  line glyphs for minimise, maximise and close (`bg_hover` under the pointer), a 1 px
  `border_strong` outline round the whole window, title bar included, and the 2 px `accent`
  line on the active window. No gradient, no
  raised buttons. Each has the minimum
  size of its tool from the registry (`min_size`, 560 x 400 to 760 x 520) and cannot be made
  smaller. The tool sits in a frameless `QScrollArea`, so a tool that needs more room than its
  window scrolls and no control is clipped; a tool must not rely on a fixed width.
- **Tile** packs the open windows into rows by their minimum widths, about as many rows as
  columns, and stretches each row to the workspace width. Rows that do not fit scroll down;
  the workspace never scrolls sideways after a tile.
- **Closing.** A closed tool has no tab and no window; its widget and state are kept, and
  `workspace.open` brings it back in registry order. Closing the open tool opens the next one.
- Several visible tools are redrawn one per turn of the event loop, the open tool first.

- Cutoffs page (`ui/widgets/cutoff_page.py`): one block per cutoff, in the order they
  are applied. A block is: title and number box (the scope control goes right of the box),
  the distribution of the curve (`CutoffHistogram`, 46 px, painted: passing samples
  `accent`, the rest `border`, a 1px `text_primary` line at the cutoff), the slider, and
  under it the ends of the range with what the cutoff decides between them. Box and slider
  hold one value. A page with room to spare shows what its values do, from results that
  exist; it does not grow its controls. The preview (`modules.pipeline.cutoff_preview`,
  the rule of the run) never runs or writes, says so, and follows the edited zone.

### 4.19 Reasons and links (`ui/widgets/reason_line.py`)

- A primary action that is disabled says why in a visible line beside or below it; a
  tooltip alone is not enough. Use `ReasonLine.set_reason(text, link_text, target)`; an
  empty text hides the line. While work is running, the progress or status line is the
  reason and the reason line stays hidden.
- A message that says something must be loaded or set first carries a link to that place
  when the place is not the same panel. The link is a `link` variant button named after
  the place it opens (`Open Cutoffs`, `Open Core Data…`), never "click here".
- A tool does not open another tool or a dialog itself: it emits
  `navigate_requested(target)` and `MainWindow._on_goto_target` opens it. Targets:
  `tool.<id>` (workspace tool), `params.<page>[.<field>]` (Parameters window page),
  `action.<key>` (a menu action; ignored while it is disabled), `lrlc.<panel>.<section>`,
  `ml.<task>`.
- Run issues: `services.issues.link_target(issue)` gives the place of the **Go to**
  button. The target stored with the run is not changed, so results stored by earlier
  versions get the same links.
- Exception: "Run analysis to …" placeholders have no link; Run Analysis is always on
  the toolbar, with its own reason beside it.

### 4.20 Work in steps (`ui/tabs/shf_tab.py`)

A tool whose work has an order shows the order. Saturation-Height is the model; Rock Typing and
Machine Learning (v2.3.3) use the same parts, `StepTabs` and the mixin `GuidedSteps` of
`ui/widgets/step_tabs.py`: the tool gives `STEP_TITLES`, `step_states()` and `next_step()`. The LRLC
Workbench follows the pattern with its four panels (Screening, Diagnosis, Remediation, Validation;
Methods is the reference and has no number, `STEP_PANELS` in `ui/tabs/lrlc_tab.py`):

- The steps are the tabs of one `QTabWidget`, titled with their number (`1  Data and
  fluids`). Each page holds what is set in that step on the left (320 to 380 px) and what
  it gives on the right: the plot and the table of a step are on its page, not in a
  separate row of plot tabs.
- A status dot (`dot_pixmap`) on each tab: `success` done, `warning` needs attention (a
  proposal that is not applied, results that are out of date), `off` to do. The tooltip
  says it in words.
- One guide line above the steps (`ReasonLine`, label `GuideLine`, weight 600) says what to
  do next, as `Step n: …`, with the link `Go to step n` (or the action that loads what is
  missing). On the step it names, the line has no link. When every step is done it says so
  in the success colour.
- The order is shown, not forced: every step can be opened at any time. The tool opens on
  the step where the work continues the first time it is shown and after New Project or a
  loaded session (`restart_steps`);
  afterwards the user's choice is kept. A step never changes page by itself after an
  action; the status text of the action names the next step instead.
- The switch of a step is on the page of that step. (The cause table of the LRLC
  Diagnosis is switched on by **Diagnose the cause of each zone on Run** on the Diagnosis
  panel; it used to be a box on a Remediation page.) What to do comes before why: the
  remedy of a diagnosed zone is above its evidence.
- A step must not need the result of a later step. (The free water level estimate reads a
  run of the well, with or without saturation height, so it can be made in step 3.)
- An empty plot says what fills it (`ShfTab._plot_note`).
- What two steps both need is one widget that moves to the step that is open, not two copies: the
  plots of Rock Typing (Fit, Review and apply) and the model card of Machine Learning (Train and
  validate, Register and apply).
- The result of a step comes first and at full width, the settings that tune it under it
  (LRLC Screening: the candidates table, then the settings column beside the overlays).
- A before/after comparison against depth (`ui/widgets/lrlc_validation.py`) is not two
  dashed and solid curves of one hue: before is `text_secondary`, after the curve's own
  colour and thicker, the gap is filled (`success` lower, `warning` higher, alpha 0.30),
  and a second narrow track draws the change by itself. It opens on the interval that
  changed and says so; a depth track is at least 620 px tall.

### 4.21 Conditioning (`ui/tabs/conditioning_tab.py`)

- Three subjects, as tabs with a status dot: Bad hole, Despike, Core shift. They are not steps:
  each can be used without the others. `show_page(key)` and the target `tool.cond.<key>` open one.
- Each page has the controls at the left (320 to 380 px, scrolling) and the plot at the right. The
  result in words, the reason and the action stay in view under the controls.
- Settings are written as they are edited. A core shift moves data that other tools read, so it is
  typed or dragged first and written by **Apply shift**; until then the tab dot is amber.
- The tool shows a preview of what it would do before it does it, counts it in samples, and says
  what it does not change. A despiked curve is a new curve; the measured one is never replaced.
- The tool emits `recipe_changed(part)`; `MainWindow._on_conditioning_changed` tells the curve lists,
  the log, Diagnostics and Rock Typing. The plots (`ui/widgets/conditioning_plots.py`) keep the depth
  view while the settings change.

## 5. Notification policy

| Event | Surface |
|---|---|
| Success, completion (analysis, save/load session, export, merge) | NotificationBanner (success) and/or status-bar message. Never modal. |
| Non-blocking warnings (depth-unit ambiguity) | NotificationBanner (warning) |
| Load notes (files, session restore, tops/core well matching, depth coverage, excluded rows) | One NotificationBanner per load listing every note |
| Some wells failed in a multi-well run | One NotificationBanner (warning) naming each failed well; a single failed well with no other result still uses the error dialog |
| Precondition warnings (no data loaded, a run is needed first) | Prevented by action enablement with a visible reason (4.19); otherwise NotificationBanner (warning), with an action button to the fix where there is one. From the Parameters window: that window's own banner (`MainWindow._params_note`). Never modal. |
| Failures (parse, merge, analysis, save/load) | `QMessageBox.critical` / `.warning` |
| Destructive confirmation (New Project with data, deleting a log template) | `QMessageBox.question` |

`QMessageBox.information` must not appear anywhere. `QMessageBox.warning` is for a failed
read or parse only. The banner keeps its last ten messages (**Earlier (n)**), so a message
replaced by the next one can be read again.

A file read or write on the GUI thread is wrapped in `_wait_cursor()` (`ui/main_window.py`);
a dialog is never opened inside it.

### 5.1 Wording

| Meaning | Word | Examples | Not |
|---|---|---|---|
| Write a computed result (fit, proposal, contact, model output) to the project or a well | **Apply** + what or where | `Apply fit`, `Apply contacts`, `Apply to project`, `Apply proposal`, `Apply to well`, `Apply to wells...` | Use, Accept, Write, Prepare, Store |
| Results that no longer match the current settings or data | **Out of date**, then a colon and the way to fix it | `Out of date: run the analysis`, `Out of date: retrain`, `Out of date: … Fit again.` | Stale, Needs retraining, refit, Run to update, refresh |
| A setting changed by the user | written at once, no button | Parameters window, LRLC Screening and Remediation | Apply / Discard for plain settings |

Exceptions, because the meaning differs: **Register model** (adds a trained model to the
project), **Set here** / **Inherit** (choose the scope a value lives at), **Keep typical values**
(fluid defaults: states that typical values are right, writes no result), **Apply to**
(the scope selector of Remediation). "Stale" stays an internal name in code.

## 6. Iconography

Lucide (ISC license, text in `NOTICE`): monochrome stroke SVGs in `icons/lucide/`,
`stroke="currentColor"`, stroke width 1.75. `themes.icon_loader.get_icon(name,
color_token="text_secondary")` recolors per theme, renders 16/18/24px at DPR 1 and 2,
and caches by `(name, theme, color_token)`. `clear_icon_cache()` runs on every theme
change. `app_icon.png` / `.ico` are the application logo and are outside this set.

| Icon | Use |
|---|---|
| `folder-open` | Open LAS, Data Browser empty-state link |
| `file-plus` | New Project |
| `plus` | Open a tool, at the right end of the tab bar |
| `folder-input` | Load Session |
| `save` | Save Session; matplotlib toolbar save |
| `play` | Run Analysis (toolbar, menu, Parameters window) |
| `download` | Save merged LAS, CSV and Excel export |
| `layers` | Formation tops |
| `database` | Core data |
| `file-text` | LAS file nodes |
| `activity` | Curve nodes; Interpretation > LRLC Workbench, LRLC Panels and LRLC Screening; Data Browser "Analyze as LRLC candidate" |
| `scissors` | Interpretation > LRLC Panels > Rt Cutoff Overlay |
| `droplets` | Interpretation > Saturation-Height |
| `sigma` | Results node, computed curves |
| `bot` | Interpretation > Machine Learning; Train ML model from this well |
| `circle-check`, `calculator`, `spline`, `crosshair`, `mountain`, `file-text`, `percent`, `download` | Interpretation > Data QC, Petrophysics, Log Display, Diagnostics, Rock Typing, Summary, Uncertainty; File > Export |
| `sun`, `moon` | Theme menu items |
| `palette` | View > Theme |
| `panel-top`, `app-window`, `layout-grid` | Window > Tabbed View, Sub-window View, Layouts and Tile; the first two and Layouts also on the toolbar; `app-window` undocks the Parameters window |
| `circle-stop` | Stop analysis; Stop Monte Carlo |
| `log-out` | File > Exit |
| `cylinder` | Data Browser well that is not the active one; Parameters page Core Matching |
| `hexagon` | Pyrite Correction; Parameters page Rock Properties |
| `audio-waveform` | Interpretation > Conditioning |
| `waves-horizontal` | Parameters page Permeability |
| `monitor`, `wand-sparkles`, `zap`, `cpu` | View > Rendering and its three choices |
| `panel-left`, `panel-right` | View > Data Browser, Dock Parameters Window |
| `sliders-horizontal` | Parameters toolbar button; Track Editor, beside the Template list of Log Display; matplotlib "tune" |
| `book-open` | User Guide; Help > Scientific References |
| `info` | About, info banner |
| `circle-check` | Success banner |
| `triangle-alert` | Warning banner |
| `circle-x` | Error variant |
| `x` | Banner close |
| `chevron-down`, `chevron-up`, `chevron-right` | Combo, spin and tree arrows (QSS) |
| `check` | "Apply Calculated" buttons; OK in the multi-well import dialog; checkbox tick (QSS) |
| `calculator` | "Calculate" buttons |
| `refresh-cw` | Reset View (interactive log) |
| `copy` | Copy Citation |
| `house`, `arrow-left`, `arrow-right`, `move`, `zoom-in`, `settings-2` | matplotlib toolbar (home, back, forward, pan, zoom, subplots) |

That is 57 files. **Status dots are not Lucide icons**: they are painted by
`dot_pixmap` (see 4.7).

**Adding an icon:** add the name to `ICONS` in `scripts/fetch_lucide_icons.py`, run the
script (it downloads from Lucide and normalizes the stroke), add a row to this table,
then reference it with `get_icon("name")`. `test_icon_references_are_bundled` fails if a
referenced icon is missing.

## 7. Prohibitions

| Prohibition | Enforced by |
|---|---|
| No emoji in user-facing strings (includes the checkmark, warning, arrow and triangle glyph ranges in the test regex) | `test_no_emoji` |
| No hex colors outside `themes/tokens.py` (scans `ui/`, `main.py`, `services/`) | `test_no_hex_colors_outside_tokens` |
| No named CSS colors (`color: green`, ...) in `ui/` | `test_no_named_css_colors` |
| No `setStyleSheet` in `ui/` (whitelist is empty) | `test_no_inline_stylesheets` |
| No inline `font-size` in `ui/` | `test_no_inline_font_sizes_in_ui` |
| No `QMessageBox.information` anywhere scanned | `test_no_information_messagebox` |
| Icon names must exist in `icons/lucide/` | `test_icon_references_are_bundled` |
| Data Browser has no input widgets and no `parameter_groups` import | `test_data_browser_is_read_only` |
| Light and dark token keys are identical | `test_theme_key_parity` (`tests/test_design_tokens.py`) |
| QSS renders with no unresolved `$token` | `test_qss_renders_without_residue` (`tests/test_design_tokens.py`) |
| No font above 11pt via `QFont` / `setPointSize` | Review only; the scan covers inline `font-size`, not `QFont` sizes |
| No radius other than 3px, no shadows, no gradients | Review only; keep them in the template |
| Accent only where section 2.1 allows | Review only |
| No new bordered group boxes; no `QGroupBox` or hand-made `SectionLabel` outside `ui/widgets/section.py` | `test_section_titles_are_made_in_one_place` (`tests/test_dense_forms.py`) |
| No number other than 0 in `setContentsMargins`, `setSpacing`, `setHorizontalSpacing`, `setVerticalSpacing`, `addSpacing` in `ui/`: use `SPACING` (`from themes.tokens import SPACING as SP`) | `test_margins_and_spacing_come_from_the_tokens` |
| No other spelling of a unit in `ui/` | `test_one_spelling_of_each_unit` |
| No table without `style_table` | `test_every_table_gets_the_one_style` |
| The primary action of a tool is seen at the minimum size of its window | `test_primary_action_is_seen_at_the_minimum_size` |

## 8. Contribution checklist

1. Need a new color, size or metric? Add it to `themes/tokens.py` first (both themes).
2. Add or change the QSS rule in `themes/template.py` using `$tokens`, never literals.
3. In `ui/`, style through object names, the `variant` property and `set_status`; never
   `setStyleSheet`, hex colors, named colors, `font-size` or emoji.
4. Use `get_icon("name")` for icons; add new icons per section 6.
5. Check the result in both themes and take a screenshot of each
   (`python scripts/capture_ui.py --out <dir> --theme both`).
6. A disabled primary action has a visible reason, and a "needs X first" message a link
   (section 4.19).
7. Run `pytest tests/test_design_compliance.py`, then the full suite.
