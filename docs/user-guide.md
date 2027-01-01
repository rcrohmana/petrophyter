[Back to README](../README.md)

# User Guide

This guide walks through a complete Petrophyter session: loading data, setting parameters, running the analysis, reviewing results, and saving your work.

**Contents**

1. [Getting started](#getting-started)
2. [Loading data](#loading-data)
3. [Setting parameters](#setting-parameters)
4. [Running the analysis](#running-the-analysis)
5. [Reviewing results](#reviewing-results)
6. [Sessions](#sessions)
7. [Appearance](#appearance)
8. [Keyboard shortcuts](#keyboard-shortcuts)
9. [Troubleshooting](#troubleshooting)

## Getting started

### Launching the application

- **From source, double-click launcher:** run `run_petrophyter.bat` in the repository root. It uses the `mldl` conda environment, which includes pyqtgraph. If that environment is missing, it falls back to a Conda base environment that has the required packages; without pyqtgraph there, the Interactive log engine is unavailable. Run `run_petrophyter.bat debug` to keep a console window open for error messages.
- **From source, command line:** activate the `mldl` conda environment and run `python main.py` from the repository root. See [Installation](installation.md) for dependencies.
- **From the installed app:** start Petrophyter from the Windows Start menu.

### Window tour

The main window has five areas:

- **Menu bar.** From left to right, in the order of the work: **File** (open data, save and load a session, export), **Parameters** (the Parameters window and its pages), **Run** (run and stop the analysis and the Monte Carlo), **Interpretation** (the tools, see [The Interpretation menu](#the-interpretation-menu)), **View**, **Window** (how the tools are laid out, see [The Window menu](#the-window-menu)), and **Help**. **Help → Scientific References…** lists the literature behind the methods.
- **Main toolbar.** Four controls on the left: **Open LAS File(s)…**, **Save Session…**, **Parameters Window**, and **Run Analysis**, plus **Run All Wells** once two or more wells are loaded. On the right, a well selector appears once two or more wells are loaded, then two buttons that show the tools as tabs or as windows, the **Layouts** button (see [The Window menu](#the-window-menu)), and a well indicator that shows a status dot and a summary of the active well such as `Well name · 12,345 rows · 18 curves`, or `No data loaded`.
- **Data Browser.** A read-only tree on the left that summarizes the loaded well. See [What the Data Browser shows](#what-the-data-browser-shows).
- **Workspace.** The central area shows the tools you have opened: **Data QC**, **Conditioning**, **Petrophysics**, **Log Display**, **Diagnostics**, **Rock Typing**, **Saturation-Height**, **LRLC Workbench**, **Machine Learning**, **Summary**, **Uncertainty**, and **Export**. Open a tool from the **Interpretation** menu (Export from **File**) or by its shortcut; the open tools are shown one at a time in tabs, or side by side as windows (see [The Window menu](#the-window-menu)). The **+** button at the right end of the tabs lists every tool, with the open ones marked. A note appears as a small card at the bottom of the Data Browser when there is something to report. The divider between the Data Browser and the workspace can be dragged.
- **Status bar.** The left side shows the latest message. The right side holds the out-of-date label, a progress bar, and the QC chip. See [Running the analysis](#running-the-analysis).

Parameters have their own [Parameters window](#the-parameters-window), which opens beside the workspace or as a separate window.

The main window can be made as small as 1100 x 700, so it fits a 1366 x 768 screen. Below the size a tool needs, the tool scrolls.

![The main window with six tools open in the sub-window view](images/petrophyter-main-window.png)

### The Interpretation menu

The menu lists the tools in three groups, each with a shortcut. **Export** is a tool as well; as the last step of the work it is in the **File** menu.

| Group | Tool | Shortcut |
|---|---|---|
| Data | Data QC | `Ctrl+1` |
| | Conditioning | `Ctrl+D` |
| Results | Petrophysics | `Ctrl+2` |
| | Log Display | `Ctrl+3` |
| | Diagnostics | `Ctrl+4` |
| | Summary | `Ctrl+9` |
| Specialized | Rock Typing | `Ctrl+5` |
| | Saturation-Height | `Ctrl+6` |
| | LRLC Workbench | `Ctrl+7` |
| | Machine Learning | `Ctrl+8` |
| | Uncertainty | `Ctrl+0` |
| (File menu) | Export | `Ctrl+E` |

Under **LRLC Workbench**, the submenu **LRLC Panels** opens the workbench on one of its panels: **LRLC Screening…** (`Ctrl+L`), **Rt Cutoff Overlay…**, **Variable m/n…**, the four Rt corrections, and the **Shoulder-bed Guard (laminated zones)** switch.

The digits follow the order of the tools; **Conditioning** and **Export** have a letter instead. Choosing a tool shows it in the workspace; the tool keeps what it showed before.

### The Window menu

Only the tools you open are open. A new workspace starts with **Data QC**; open the others from the **Interpretation** menu (or **File → Export**), by their shortcuts, or through a link that leads to them. In **Data QC**, **Petrophysics** and **Summary**, and for the crossplots of **Log Display**, a click on the title of a section folds it to one line, and a second click opens it; the application remembers which sections you folded. In sub-window view a tool that you open is always placed where you see it: at the top left corner when the workspace is empty, and otherwise inside the visible part of the workspace if its last place lies outside it.

The workspace shows the open tools in one of two views:

- **Tabbed View** (the default): one tool at a time, chosen by its tab.
- **Sub-window View**: every open tool is a window inside the workspace, with its own title bar. Several tools are visible at once, for example Petrophysics beside Log Display. Drag a window by its title bar and resize it by its edges; a window cannot be made smaller than the minimum size of its tool, and a tool that needs more room than its window scrolls.

In Sub-window View, **Tile** lays the open windows out in rows that fill the workspace, and **Cascade** stacks them with their title bars showing. When the open windows do not fit at their minimum sizes, the tiled rows are taller than the workspace and the workspace scrolls; close the tools you do not need and tile again.

**Layouts** (also the button on the toolbar) opens the tools of a kind of work side by side in Sub-window View and closes the others:

| Layout | Left | Right |
|---|---|---|
| **QC and Prep** | Data QC, over the whole workspace | |
| **Standard Evaluation** | Log Display | Summary, with Petrophysics under it when the workspace is tall enough |
| **Calibration and Diagnostics** | Log Display | Diagnostics |
| **Specialized Study** | Log Display | The specialized tool you used last (Rock Typing, Saturation-Height, LRLC Workbench, Machine Learning or Uncertainty) |

When two tools fit side by side only without the Data Browser, the layout hides it and the status bar says so; `Ctrl+B` shows it again. In a window too narrow even for that, the tools are tiled under each other. Windows placed by a layout or by **Tile** follow the size of the workspace, for example when the Parameters window opens beside it, until you move, resize, open or close one.

**Close** (`Ctrl+W`) closes the open tool and **Close All** closes every tool. A tool is also closed with the **×** on its tab (Tabbed View) or on its title bar (Sub-window View). A closed tool keeps what it showed: open it again from the **Interpretation** menu (or **File → Export**), by its shortcut, or by any link that leads to it, and it returns to its place. With every tool closed, **Open a Tool** in the middle of the workspace lists them all. The end of the menu lists the open tools; the ticked one is the open tool.

One well is active for all tools, whichever view is used.

![Sub-window View: Petrophysics above Log Display, tiled, with three wells in the Data Browser](images/petrophyter-tool-windows.png)

**The layout is remembered.** The view, the tools that are open, the open tool and the position and size of each window are kept when Petrophyter closes and come back at the next start. They are also saved in the session file, so a project reopens with its windows; a session saved by an earlier version has no layout and leaves the windows as they are.

### The start page

While no well is loaded, the workspace shows the start page instead of the tools: **Open LAS File(s)…**, **Load Session…**, the files used recently, and the steps that follow. A recent entry shows the file name and its folder (the full path is in the tooltip); an entry whose file is no longer there is greyed and marked *not found*. **Clear recent files** empties the list. When the first well is loaded, the start page gives way to **Data QC**. Opening a tool from the menu also leaves the start page, and **File → New Project** returns to it.

### When an action is unavailable

A button that cannot be used yet says why in a line beside or below it, without hovering: for example **Fit needs capillary pressure (Pc) data.** under **Fit** on Saturation-height, or **Enable a distribution on Parameters → Uncertainty** under **Run Monte Carlo**. When the missing thing is loaded or set somewhere else, the line ends in a link that opens that place: **Open Pc Data…**, **Open Core Data…**, **Open Uncertainty**, **Open Curve Mapping**, **Open Cutoffs**, **Open Rock Typing**. The line disappears when the action becomes available.

### Typical workflow

1. Open a LAS file with **File → Open LAS File(s)…**.
2. Optionally load formation tops and core data from the **File** menu.
3. Review or adjust parameters in the Parameters window (**Parameters → Parameters Window**).
4. Run the analysis with **Run → Run Analysis**, or every well at once with **Run → Run All Wells**.
5. Optionally, with core porosity and permeability loaded, fit rock types in the **Rock Typing** tab and run again (see [Rock Typing](#rock-typing)).
6. Review the result tabs.
7. Optionally, give parameters distributions on **Parameters → Uncertainty** and run **Run → Run Uncertainty…** to get P90/P50/P10 (see [Uncertainty (Monte Carlo)](#uncertainty-monte-carlo)).
8. Optionally, with capillary pressure data loaded, fit and apply saturation-height curves, set a free water level and compute `SW_SHF` (see [Saturation-height](#saturation-height)).
9. Save the results from the **Export** tab, and save the project with **File → Save Session…**.

## Loading data

### Opening LAS files

Use **File → Open LAS File(s)…** (or the **Open LAS File(s)…** toolbar button) and select one or more `.las` files, or drag the files from the file manager and drop them on the Petrophyter window. Dropped files are opened in the same way; files of another type in the same drag are left out, and nothing is accepted while an analysis is running. The arrow of the toolbar button lists the other kinds of data: tops, core, Pc and deviation survey.

You can also drop one other file. A session (`.json`) is loaded as **File → Load Session…** does. For a table (`.csv`, `.tsv`, `.txt` or `.xlsx`) a small menu asks whether it holds **Formation Tops**, **Core Data**, **Pc Data** or a **Deviation Survey**.

- **One file** loads directly as one well. Curves are detected and mapped automatically, common NULL values such as `-999.25` and `-9999` are replaced with NaN, and the depth unit (feet or meters) is detected. If the depth unit is ambiguous, or a curve unit was converted or could not be recognized, a warning banner lists it.
- **Two or more files** are read in the background and then open the [Load Summary](#load-summary-several-files-several-wells), where you decide which files belong to the same well.

Loading a LAS file runs the data quality check for that well, enables **Run → Run Analysis**, updates the well indicator and window title, and fills the Data Browser and the **Data QC** tab. All notes from a load (depth-unit and curve-unit warnings from every file, merge warnings, and reloaded wells) are collected in one banner. **File → New Project** (`Ctrl+N`) removes all wells and resets the window after a confirmation.

### Load Summary: several files, several wells

When you select two or more files, the **Load LAS Files** dialog lists one row per file: file name, the well name from the header, the well key, depth range, depth step, number of curves, and notes (the number of unit or depth warnings, or the reason a file could not be read; hover for details). Files that could not be read are shown greyed out and are skipped.

The **Group** column proposes a grouping. Files whose header identifies the same well (same UWI, or same API number, or the same well name after ignoring case, spaces, hyphens, and underscores) share a group such as **Well 1: BKS-01**. A file with no usable well identifier gets a group of its own. Change a file's group in the combo box, or choose **Separate well**.

- Files in the same group are merged into one well. Files from different wells are never merged: if you put files with clearly different identities in one group, the load button is disabled and its tooltip names the conflicting files.
- **Merge step (ft)** (0.1 to 1.0, default 0.5) and **Merge gap limit** (1.0 to 50.0, default 5.0) are enabled only while some group has more than one file. They are the depth step the files are resampled to and the largest gap that is filled by interpolation.
- The button reads **Load N wells**. Each group becomes one well, and the last well loaded becomes the active well.

Merging selects the best curve for each type using quality scoring and interpolates short gaps. After a merge:

- The Data QC tab shows a **LAS Merge Report** that identifies the source file, coverage, QC score, and gaps filled for each curve. Under it, **Splices** lists the depth interval that each file supplied for a curve made from more than one file, and **Overlaps** compares the other files with the one used where both have the curve: the median difference and its typical size, as a ratio for resistivity (`x 1.25` reads 25 % higher), or **units differ** when the files do not agree on the unit. It is a report: the merge itself is the same. A large difference means that one of the tools needs a correction before the curve is used across the splice.
- **File → Save Merged LAS…** is available while the active well is a merged well, so you can write its data to a new `.las` file.
- To merge files, open them together with **File → Open LAS File(s)…**; merging happens per group in the Load Summary.

### Working with several wells

A project can hold any number of wells. Exactly one is the **active well**, and everything else in the window (the Parameters window curve mapping, analysis scope, the result tabs, the QC chip, the well indicator, and the window title) shows that well. The window title reads `Well name · 3 wells — Petrophyter` when more than one well is loaded.

- **Switch wells** by clicking a well (or anything under it) in the Data Browser, or by choosing it in the well selector in the toolbar.
- **Formation tops and core data belong to a well.** A file without a well column is attached to the active well; a file with a well column is shared out to the loaded wells it names through the [multi-well import dialog](#assigning-tops-and-core-data-to-several-wells). A newly loaded well never inherits another well's tops, core data, or formation selection. Switching back to a well restores its own.
- **Reloading a well** replaces it. A file whose well key matches a loaded well (for example `WELL:BKS-01`) replaces that well's data and results, keeps its tops, core data, and scope, and the banner reads **Reloaded BKS-01**.
- **Results and the out-of-date flag are per well.** If you switch wells while an analysis is running, the results are stored in the well that started the run. Changing a parameter marks out of date exactly the wells whose effective parameters changed: a project value affects every well that inherits it, a well value only that well. See [Out-of-date results](#out-of-date-results).
- **Summary and Export cover all wells.** With two or more wells the **Summary** tab adds a **Wells** table with a field total, and the **Export** tab can export **All wells**. See [Summary](#summary) and [Export](#export).
- **Remove a well** from the Data Browser context menu; Petrophyter asks for confirmation first.

### Opening formation tops

Use **File → Open Formation Tops…** and select a `.txt`, `.csv`, `.tsv`, or `.xlsx` file. Load a LAS file first. Without a well column the tops are attached to the active well. A file with a well column opens the [multi-well import dialog](#assigning-tops-and-core-data-to-several-wells) instead, so you decide which loaded well gets which rows.

- Depths are converted to feet when the file is in meters. If the file does not say which unit it uses, the depths are left as written and a warning banner suggests checking the unit; the same check applies to core data.
- If a formation has no bottom depth in the file, it runs to the next top. The last formation then runs to the bottom of the log.
- Rows that cannot be used (a missing or non-numeric depth, a blank formation name) are left out and counted in the load banner, with the first file line numbers and the reason.
- If the tops do not overlap the log depth range at all, a warning banner suggests checking the depth unit.

Each formation is also a **zone** that can carry its own parameters (see [Parameter scopes and zones](#parameter-scopes-and-zones)). The formations appear in the Data Browser and in the **Analysis Scope** page of the Parameters window, where you can restrict the analysis to selected formations. On the **Log Display** tab, **Show Formation Tops** overlays them on the log.

### Opening core data

Use **File → Open Core Data…** and select a `.txt`, `.csv`, `.tsv`, or `.xlsx` file containing depth and at least porosity or permeability. Load a LAS file first. Core data go to the active well; a file with a well column opens the multi-well import dialog. Core porosity given in percent is converted to a fraction, and core depths are matched to log depths. Loading core data enables the **Core Matching** page in the Parameters window, and core validation results appear in the **Diagnostics** tab. Excluded rows and warnings (for example, a TVD depth column) appear in the load banner. The **Rock Typing** tab needs porosity and permeability in the same row of the core file; core that has only one of them still feeds the core comparison but not rock typing.

See [Supported Data Formats](data-formats.md) for the complete column names, aliases, and unit rules for LAS, tops, and core files.

### Opening capillary pressure data

Use **File → Open Pc Data…** to load laboratory capillary pressure (Pc) curves (mercury injection, porous plate or centrifuge) for the active well. One file can hold the samples of several wells: with a well column it opens the multi-well import dialog. Load a LAS file first. The file has one row per Pc point; the rows of one sample form one curve. Column names, units and the rows that are left out are in [Supported Data Formats](data-formats.md#capillary-pressure-data).

- **Pc unit.** The unit comes from the column header. When the header names none, Petrophyter asks for it; in the multi-well dialog the import stays disabled until you choose.
- **Fluid system.** A file without a system column asks for the system of the measurement (air-brine, mercury-air or oil-brine). The system sets the interfacial tension and contact angle used for the J-function.
- **Porosity and permeability.** Every sample needs both. When the file has none, or a cell is blank, the value is taken from the well's core data at the nearest core depth within 0.5 ft, so load core data first if the Pc file lacks them. A sample that still has neither is left out and counted in the load banner.
- **Several wells.** A file with a well column opens the same assignment dialog as tops and core data (see [Assigning tops and core data to several wells](#assigning-tops-and-core-data-to-several-wells)), with the Pc unit and system choices added.

Loading Pc data changes no log result and does not mark a well as out of date. The number of curves and points appears in the status bar.

### Opening a deviation survey

A deviated well needs true vertical depth (TVD) for its formation temperature and its heights above the free water level. When the LAS file has no TVD curve, load the survey with **File → Open Deviation Survey…**. Column names and units are in [Supported Data Formats](data-formats.md#deviation-survey).

1. Check the **Loaded well** of each survey. Names in a well column are matched to the loaded wells; a file without one goes to the active well. **Do not import** leaves a survey out.
2. Enter a **Tie-in** (a measured depth and its TVD, in feet) when the survey does not start at the surface. Left empty, a survey that starts deeper than 100 ft is taken as vertical above its first station, with a warning.
3. Leave **Use the computed TVD in the analysis** on, and press **OK**. Wells that have been run show as out of date; run them again.

The stations are listed with their TVD under the table, and the notes name what looks unusual. A mapped TVD curve always comes before the survey.

**File → Deviation Survey of Active Well…**, or a double-click on **Deviation survey** in the Data Browser, opens the survey again to change the tie-in, switch the TVD off or on, or remove the survey. After a run, the results hold `TVD_CALC`; the Classic log shows it in brackets under each depth, and the Interactive log in the readout at the pointer.

### Assigning tops and core data to several wells

One tops or core file can hold the data of many wells. Load the LAS files of those wells first, then open the file from any of these places:

- **File → Open Formation Tops…** or **Open Core Data…**, or the same entries under the arrow of the **Open LAS File(s)…** button; or
- the same two entries in the right-click menu of a well in the Data Browser.

A file with a well column opens the import dialog. The dialog is titled **Assign formation tops** or **Assign core data**. Nothing changes until you press OK, and Cancel changes nothing.

1. **Check how the file was read.** The line under the title shows the file name, the delimiter or sheet, the encoding, and **decimal comma** when one was found. The column combos (Well, Formation, Top, Bottom for tops; Well, Depth, Porosity, Permeability, Grain density for core) show the columns that were detected. Choose another column, or **none**, and the file is read again.
2. **Set the depth unit** (**Auto**, **M**, or **FT**). With **Auto**, the label beside it reads **detected: metres** or **detected: feet**, or **not detected; choose M or FT** when the file does not say.
3. **Set the file options.** **Blank well cells continue the well above** is for tables exported from merged cells; it is switched on by itself when the blank cells look like merged cells. For tops, **Last formation: extend to log bottom** (the default) or **stop at its top** applies to a last formation without a bottom depth. For a workbook with several sheets, a **Sheet** combo appears. For core data whose depth column is TVD, check **Core depths are TVD; use them as measured depth** to accept them.
4. **Look at the preview.** The first five rows of the selected file well are shown, with the role of each mapped column above its header. Click a row of the well table to change the preview.
5. **Assign each file well.** The table has one row per well in the file (spellings such as `BKS-01`, `bks 01`, and `BKS_01` are one well). Its columns are the file well, row count, depth range in feet, the loaded well it **Match**es and **How** (UWI, API, name, or manual), what that well **Existing**ly holds, the **Action**, the **Porosity** scale (core only), and **Notes**. Change **Match** to pick another loaded well or **Skip**. A file well that fits several loaded wells starts as **Choose** and must be resolved.
6. **Choose the action.** A well with no data of this kind is simply assigned. A well that already has data offers **Keep existing** or **Replace**. The default is **Replace** when the existing data came from this same file (a reload), and **Keep existing** otherwise, so data is never overwritten unless you choose it. For core data, **Porosity** shows how the values of each well are read (**Percent** or **Fraction**); it is decided from the median of the well, and you can override it.
7. **Press the OK button**, which reads **Assign to N wells**. It stays disabled, and its tooltip lists the reasons, while the depth unit is undecided, a file well still needs a match, two file wells are assigned to one loaded well, TVD core depths are not accepted, or no well would receive data.

Warnings stay in the dialog instead of popping up: the notes under the options (rows without a well, reversed top and bottom, porosity warnings), the **Notes** cell of each row (hover for all of them: excluded rows with line numbers, a depth range that misses the log, a depth unit that fits the logs better, zone parameters that will no longer apply), and **Loaded wells not in this file**.

After OK, the chosen wells receive their data in one step; if any part cannot be built, nothing changes. Analysis-scope formations that the new tops lack are removed from the well's scope, and zone parameters whose zone no longer exists are kept and listed in the banner. Wells whose results depend on the new data are marked out of date. One banner reports how many wells received data, how many kept their existing data or were skipped, and every note.

### What the Data Browser shows

The Data Browser is a read-only tree. You cannot edit values in it; use the menus and the Parameters window for that. It shows:

| Node | Contents |
|---|---|
| Well name | Depth range of the loaded data; with several wells, one such node per well, and clicking a well makes it the active well |
| **LAS files** | File count and row count per file; marked **merged** when the well was merged from several files |
| **Curves** | Every curve with its unit; curves mapped to GR, RHOB, NPHI, DT, or RT carry that role tag |
| **Formation tops** | Formation names with top and bottom depth, or **Not loaded**; a zone with its own parameters is marked, and its tooltip lists them |
| **Core data** | Sample count and depth unit, or **Not loaded** |
| **Pc data** | Number of capillary pressure curves and points; only for a well that has them. A double-click opens them in Saturation-Height |
| **Results** | Calculated curves after a run; reads **out of date** when parameters changed since the last run, or a count such as **2 warnings** with a warning dot when the last run had warnings (hover to read the first five) |

Right-click a formation for **Analyze as LRLC candidate**, which opens the [LRLC Workbench](#lrlc-workbench) on its Diagnosis panel for that zone; it changes nothing by itself. Right-click a row for a context menu of related actions, such as **Open LAS File(s)…**, **Open Formation Tops…**, **Open Core Data…**, **Run Analysis**, and the matching Parameters pages. Double-click **Not loaded** on Formation tops or Core data to open the corresponding file dialog, double-click a curve to open the **Curve Mapping** page, **Results** or a result curve to open **Log Display**, or loaded core data to open the **Core** page of Diagnostics. A double-click on a formation shows its depths in Log Display; a formation that has zone parameters (marked with an icon) opens them for editing instead (the **Zones** page at **Well** scope with the zone selected). With the list in focus, type the first letters of a name to go to it. A file without a well column that you open from the right-click menu of a well is attached to that well. Before any data is loaded, the browser shows **No data loaded** with an **Open LAS File(s)…** link.

## Setting parameters

### The Parameters window

Open the Parameters window with **Parameters → Parameters Window** (`Ctrl+P`) or the **Parameters Window** toolbar button. You can also jump straight to a page from the **Parameters** menu, which lists the pages in the groups of the table below.

The window opens at the right side of the main window, beside the workspace: you can change a parameter, press `F5` to run, and watch the log or a plot follow without closing it. Drag its left edge to make it wider or narrower. To have it as a window of its own, for example on a second screen, drag it out by its title bar, press the window button in its title bar, or clear **View → Dock Parameters Window**; tick that entry again, or double-click the title bar, to put it back. Use the **Close** button to hide it; while it floats, `Esc` does the same. Petrophyter remembers whether it was docked, its width, and the place and size of the floating window. The window opens on its first page, **Analysis Scope**, every time; a page chosen from the **Parameters** menu opens on that page, at its top. While the window is open, `Ctrl+P` only brings it to the front and puts the keyboard in its list of pages.

On a small screen, hide the Data Browser (`Ctrl+B`) to give the workspace more room beside the window.

A page list on the left groups the pages under four headings, in the order of the calculation. Where the window is narrow, as when it is docked, a list box above the page takes its place:

| Menu | Page | What it controls |
|---|---|---|
| **Analysis** | **Analysis Scope** | Whole Well or Per-Formation analysis, and which formations to include |
| **Analysis** | **Curve Mapping** | Which curve is used as GR, RHOB, NPHI, DT, and RT, and optionally TVD (used for formation temperature). The **Mapped curves** table below the choices shows each curve's unit from the file, its coverage (share of the well's samples with a value, in warning colour below 50 %), its range, and **Auto** (the curve detected from the curve names) or **Manual** (chosen by you; the tooltip names the curve detection would pick). **Bit size** is for the washout fill of the log only: a bit-size curve is used when the well has one, else the value you enter, else the one in the LAS header. It changes no result unless the caliper rule for bad hole is on (see [Conditioning](#conditioning)). A despiked curve is in these lists under its own name, such as `RHOB_DSP`, and the analysis uses it only when you choose it here |
| **Parameters** | **VShale** | GR baseline (statistical or custom GRmin and GRmax), the Vshale methods (Linear, Larionov Tertiary, Larionov Older) and the **Primary Vsh** |
| **Parameters** | **Rock Properties** | Matrix and fluid densities and sonic transit times, and shale parameters, including statistical estimation |
| **Parameters** | **Porosity Method** | Primary PHIE method used downstream for Sw, permeability, and HCPV, and the **D-N combination** (Average or RMS) for PHIT and PHIE_DN |
| **Parameters** | **Saturation Models** | Archie constants and lithology presets, the Sw methods to calculate and the primary Sw, and the Rw and Rsh values with a data-driven estimate |
| **Parameters** | **Permeability** | Wyllie-Rose coefficients C, P, and Q, with a calculate option, the Swirr estimation method, the **Primary permeability**, and the **Log permeability for rock types** |
| **Parameters** | **Core Matching** | Core depth unit (Auto, M, FT) and the maximum distance for matching core samples to log depths; enabled after core data is loaded |
| **Parameters** | **Cutoffs** | Net-pay cutoffs for Vsh, PHIE, and Sw, each with a number box, a slider and the distribution of the active well (see [Cutoffs](#cutoffs)) |
| **Uncertainty** | **Uncertainty** | The Monte Carlo setup: a distribution for each of a, m, n, Rw, Rsh, the three cutoffs, the porosity points, the GR baselines and the temperature gradient, the number of realisations, the seed, the sampling, the m–n correlation and the draws between wells. Nothing is varied until you enable a distribution; see [Uncertainty (Monte Carlo)](#uncertainty-monte-carlo) |
| **Scopes** | **Zones** | One row per zone and one column per zone parameter (a, m, n, Rw, Rsh, ρ matrix, and the three cutoffs) for the edited scope |

On the **Saturation Models** page, each of Rw and Rsh has an **Auto** checkbox. When it is checked, the value is estimated from the loaded data on every run and the field is disabled; clear it to enter a value yourself. Rw starts in manual mode and Rsh in auto mode. **Apply Calculated Values** fills both fields and switches both to manual.

The **Saturation Models** page also has a **Temperature** section; see [Formation temperature](#formation-temperature).

**D-N combination** sets how density and neutron porosity combine into PHIT and PHIE_DN: **Average** (the default, for liquid-filled rock) or **RMS** (the form of earlier versions). Gas-flagged samples always use RMS. With gas correction on, a sample is flagged as gas when PHID − PHIN is at least **Crossover min** (0.02 v/v by default) and Vsh is at most **Gas Vsh max** (0.40). Both can be set per well and per zone. **Primary Vsh** chooses which selected Vshale method gives the `VSH` curve used by every later step; **First selected** (the default) takes the first checked method. It is a project setting. See [Calculation Methods](calculation-methods.md) for the rules.

The **Rock Properties**, **Saturation Models**, and **Permeability** pages are divided into labeled sections. The shale, Rw/Rsh, and permeability sections have **Calculate** and **Apply** buttons that estimate values from the loaded data and let you accept them. The permeability estimate needs a completed analysis, and it uses core data when available. See [Calculation Methods](calculation-methods.md) for the equations, presets, and valid ranges.

**Calculate** for Rw and Rsh also says how many samples the estimate rests on, for example `42 water-leg samples for Rw; 15 shale samples for Rsh (Rw quality: water_leg)`, and shows the estimate's warnings (no water leg, no water/hydrocarbon contrast, a value at its limit) on the page. On the **Permeability** page the result line names its source, for example `Calculated: C=5000, P=4.00, Q=2.00 (core calibration in UPPER, 6 pairs)` or `(estimated from porosity, mean 0.165)`. Notes appear under it without removing the result or **Apply**: why a core calibration failed, how many plugs have a Buckles Swirr at its limit, and a warning when the current Swirr method or Buckles k differs from the one the fit used (the fitted permeability would then not reproduce the core). Q is held at the entered value during the fit.

**Primary permeability** chooses the permeability that feeds `FLOW_UNIT` and the permeability quality flags: **Timur** (the default), **Wyllie-Rose**, or **Rock type**. **Log permeability for rock types** (Timur or Wyllie-Rose) is the permeability that rock typing uses to place log samples. Both are project or well settings, not zone settings. **Rock type** is disabled, with the tooltip **Turn on rock typing in the Rock Typing tab to use this.**, until rock typing is on; if it is chosen and no definitions are applied, the run uses Timur for that well and warns. See [Permeability](calculation-methods.md#permeability).

### Cutoffs

The **Cutoffs** page has one block for each cutoff, in the order they are applied: **Shale volume (Vsh)** (gross sand is Vsh below the cutoff), **Effective porosity (PHIE)** (net reservoir is gross sand with PHIE above the cutoff) and **Water saturation (Sw)** (net pay is net reservoir with Sw below the cutoff). Type the value in the number box or drag the slider; the two always hold the same value, in steps of 0.01.

After a run, each block draws the distribution of that curve in the active well, with the samples that pass in the accent colour and a line at the cutoff, and says how many percent pass. **With these cutoffs** gives the gross sand, net reservoir and net pay thickness the cutoffs on screen would give. With a zone chosen in the scope bar, the distribution and the thicknesses are those of that zone. This is a preview from the curves of the last run: nothing is run or written by it, and the results change when you run the analysis. Before the first run the page says so.

The gas correction is on the **Porosity Method** page, under **Gas correction**: it enables the correction and sets the NPHI and RHOB factors and the gas flag thresholds **Crossover min** and **Gas Vsh max**.

### Parameter scopes and zones

Petrophysical parameters can differ between wells and between formations, so most of them can be set at four levels. The **scope bar** at the top of the Parameters window chooses which level you are editing:

- **Project** or **Well: <name>** (the active well), and
- **Zone:** **All zones** or one zone (formation) name.

The caption under the bar says what an edit affects, for example **Values for every well**, **UPPER in every well**, or **UPPER in BKS-01**. When a well is analysed, each value is taken from the most specific level that sets it:

**well · zone** › **project · zone** › **well** › **project**

So a zone value entered at project scope applies to that formation in every well, unless a well sets its own value for that formation. Samples outside every zone use the well and project values.

| Can be set per well and per zone | Per well only | Project only |
|---|---|---|
| a, m, n, lithology preset; matrix and shale ρ, Δt, NPHI; gas correction and its crossover and Vsh thresholds; D-N combination; GR clean/shale baseline; Rw and Rsh (and the Rsh reference temperature); Waxman-Smits and Dual-Water constants; permeability C, P, Q and Buckles k; Vsh, PHIE, and Sw cutoffs | fluid ρ and Δt; the temperature correction settings (including the datum depth and Waxman-Smits B from temperature); curve mapping and analysis scope (whole well or selected formations) | methods (VShale, primary Vsh, porosity, Sw methods, primary Sw), merge settings |

At any scope other than flat **Project**, each field has a small mode button beside it:

- **Auto** estimates the value from the data in that scope (available for Rw, Rsh, the GR baseline, the shale point (ρ, Δt, and NPHI shale), and the temperature gradient). A value set to Auto for a zone is estimated from that zone's samples only; when a zone has too few samples it falls back to the project-zone or well value, and the source says so. The shale point uses the shale selection settings of the **Rock Properties** page.
- **Manual** uses the value you type.
- **Inherit** removes the entry so the value comes from the next level down; inherited values are shown muted with a tooltip naming where they come from.
- **Copy to…** copies the entry to other wells or zones, and **Set as project default** moves it to the project.

**Calculate** for Rw and Rsh and for the shale point uses the edited scope: at **Well** scope with a zone selected, only that zone's samples are used. **Apply** writes the calculated values to the edited scope. The permeability **Calculate** also follows the edited scope: at **Well** scope with a zone selected it fits Wyllie-Rose C, P, and Q to that zone's core samples only (see [Permeability](calculation-methods.md#permeability)). A zone with fewer than five core pairs gives no result; the status text under the button reads, for example, `3 core pairs in UPPER (need 5). Switch the scope to Well: BKS-01 to calibrate on the whole well.` Petrophyter does not widen the fit by itself. Without core data, the coefficients are estimated from the mean PHIE of that zone.

A named **lithology preset** at a well or zone scope supplies a, m, and n at that scope. The values are not copied: a, m, and n show the source **<scope> (lithology preset)**, and changing the preset later changes them. An explicit a, m, or n at the same or a more specific scope still wins. Typing a value into a, m, or n while a preset is active switches the preset to **Custom** and keeps the three values as explicit entries. At flat **Project** scope the preset fills the a, m, and n fields as before.

The **Zones** page shows every zone of the active well (Well scope) or of all wells (Project scope) in one grid. Type a value to override, clear a cell to inherit again, or type `auto` in an Rw or Rsh cell. Values outside the valid range are flagged in the cell. After a run, the **Summary** tab lists the parameters each zone actually used and their source.

### Formation temperature

Resistivities are usually measured at a reference temperature, while formation temperature rises with depth. In the **Temperature** section of the **Saturation Models** page, check **Correct resistivities for formation temperature** to scale Rw to formation temperature with Arps' equation at every sample. The same correction applies to an auto Rsh, a manual Rsh that has a reference temperature, and the Dual-Water Rwb. The settings are per well:

- **Surface temp** and **Gradient.** With **Auto** checked (at **Well** scope), the gradient is computed from the LAS header (bottom-hole temperature and total depth) when available, and otherwise falls back to the entered value.
- **Datum depth.** The depth, on the log's depth axis, at which the surface temperature applies. Leave it at 0 for logs measured from ground level; use the KB height, or the water depth plus air gap offshore. The header gradient uses the same datum.
- **Rw ref. temp.** The temperature at which the entered Rw was measured.
- **Rsh ref. temp.** The temperature at which a manual Rsh was read. When it is **not set**, a manual Rsh is used as entered at every depth, and the note **Rw is corrected, Rsh is not** appears under the fields. An auto Rsh needs no entry: it is estimated from the shale resistivity brought to the Rw reference temperature. **Apply** on a calculated Rsh stores the Rw reference temperature with it when the correction is on, so the applied value stays corrected. Rsh ref. temp can also be set per zone, like Rsh.
- **Waxman-Smits B from temperature.** Calculates B from formation temperature and Rw at that temperature (Juhasz, 1981) instead of using the entered B. If the resistivity correction is off, Rw is used as entered and a warning says so.

**Which depth is used.** Temperature follows true vertical depth (TVD). Petrophyter uses, in this order: a TVD curve mapped on the **Curve Mapping** page (the **TVD** row; mnemonics `TVD`, `TVDKB`, `TVDRKB`, `TVDRT`, and `TVDBRT` are mapped automatically, and a curve in metres is converted to feet); the depth index itself when the LAS header says the log is on TVD; the [deviation survey](#opening-a-deviation-survey) of the well when its computed TVD is switched on; and otherwise measured depth, assuming a vertical well. If no TVD curve is mapped and the well looks deviated, a warning says that a vertical well was assumed. The well looks deviated when the LAS header holds a maximum deviation or inclination entry (`MDEV`, `MAXDEV`, `HDEV`, `DEVI`, `DEV`, `INCL`, or `MHD` with a degree unit) of 5 degrees or more, or when a data curve named `DEVI`, `DEV`, `INCL`, `HDEV`, `DEVIATION` or `INCLINATION` reaches 5 degrees (values above 90 are ignored). A TVD-like curve that is not mapped gives the same warning. A well with none of these keeps the info line that heights are computed on measured depth. A mapped curve that is not non-decreasing with depth, or that exceeds measured depth by more than 1 ft, is rejected with a note, and the next of these depths is used.

Below the fields, a live readout shows the temperature at the top and bottom of the log with the depth source used, and the gradient implied by the header, for example `T at log top / bottom: 85 / 176 °F (MD (assumed vertical))`. The correction is off by default.

### Out-of-date results

A well's results are out of date when its current effective parameters (including its formation tops) differ from the ones used for its last run. For the active well:

- the status bar shows **Out of date: run the analysis (F5)**; and
- the **Results** row in the Data Browser reads **out of date**, and the well's dot turns to the warning colour;
- the Summary and Diagnostics tabs still show the parameters used in the last run, with the hint **Out of date: run the analysis**; and
- the Export tab's status line counts the well as out of date, and exporting it asks first (see [Export](#export)).

The existing result tabs keep showing the previous run until you run the analysis again. Changing a value back to what was used clears the flag, and so does running the analysis or loading new data.

**What changed, and Revert.** At the bottom of the Parameters window, a line lists what changed since the active well's last run, for example **2 changes since the last run: m: 2 → 2.25; UPPER SAND · rw: 0.05 → 0.06**; hover it for the full list (the out-of-date label in the status bar has the same list in its tooltip). A zone is listed only where it does not simply follow the well. **Run Analysis**, beside it, runs the active well like the toolbar button and `F5`. **Revert to last run** puts back the parameters that run used, after a confirmation: project values, project zone values, the well's own and zone values, curve mapping, and analysis scope. Project values are shared, so other wells get the restored project values too; the confirmation says so. Formation tops are data, not parameters: a tops change is listed but not reverted. The bad-hole rule and the despiked curves of Conditioning are not reverted either; the bit size is, when the last run used it. After loading a session there is no last run yet (results are not saved), so the line appears after the first run.

## Running the analysis

Choose **Run → Run Analysis** (`F5`) or click **Run Analysis** on the toolbar to analyse the active well; it always runs, even when the results are up to date. The action is disabled until a LAS file is loaded and while the active well is running; the reason is written beside the Run buttons on the toolbar for as long as it applies. Because the `F5` shortcut is application-wide, it also works while the Parameters window has focus.

**Run → Run All Wells** (`Ctrl+Shift+R`, also on the toolbar) analyses every loaded well that has no results or whose results are out of date, in the background (up to four at a time), each with its own effective parameters. Wells that are up to date are skipped. You can keep working, switch wells, or edit parameters meanwhile; results always go to the well they were computed for.

While the analysis runs:

- a progress bar appears in the status bar, and the status message shows the current step. For one well this is the stage, such as `Calculating water saturation...`. For several wells the bar shows the combined progress, and the message names the well and its stage, for example `Analysing 2 of 4 wells · BKS-01: Calculating Swirr...`;
- result tabs refresh when the run completes; and
- a success banner reports the net pay, gross sand, and net-to-gross ratio, for example `Analysis complete — Net Pay 42.5 ft · Gross Sand 120.0 ft · N/G 35.4%`. When the run had warnings (for example, Rw could not be estimated automatically, or part of the interval has no porosity), the banner is a warning, such as `Analysis complete with 2 warnings — …`, with a **Review** button that opens **Diagnostics → Run issues** for that well. Only warnings and errors count: notes (information), such as how many samples Swirr limited, keep the banner a success.

**Run → Stop analysis**, the **Stop analysis** toolbar button next to Run, or `Esc` while a run is active stops the run. Wells that finished keep their new results, wells that were not run keep their earlier state, and an info banner reports, for example, `Analysis stopped — 3 wells finished, 2 not run`. The action is disabled when nothing is running.

**Run → Run Uncertainty…** starts the Monte Carlo analysis and **Run → Stop Monte Carlo** stops it; both are described under [Uncertainty (Monte Carlo)](#uncertainty-monte-carlo). Neither has a keyboard shortcut.

If the analysis fails, an **Analysis Error** dialog opens and the status bar shows **Analysis failed**. When several wells run and only some fail, the others keep their results and one warning banner names each failed well and the reason; a failed well's dot in the Data Browser turns to the error colour. After a multi-well run the banner reads, for example, **Analysis complete for 4 wells (2 unchanged)**, and **· 1 with warnings · Review** when any well had warnings.

### While files are loading

While LAS files are read or merged, these actions are unavailable (greyed out; the status tip says "Unavailable while files are loading"):

- **New Project**, **Open LAS File(s)…**, **Open Formation Tops…**, **Open Core Data…**, **Open Pc Data…** and the deviation survey
- **Load Session…**
- **Run Analysis** and **Run All Wells**

Save Session, export, the **View** and **Help** menus, the Parameters window, and theme switching stay available.

An analysis run does not lock the window. **Run Analysis** is disabled only while the active well is running, so you can switch to another well and run it. **New Project** and **Load Session…** cancel a run in progress; its results are discarded.

Closing the window while an analysis runs asks **Analysis is still running. Quit anyway?** (or **Files are still loading. Quit anyway?**, or **A session is still loading. Quit anyway?**). Choosing **Yes** quits without waiting for the result.

### QC chip

After a LAS file is loaded or merged, the status bar shows a QC chip with the overall data quality score, for example **QC 87/100**. It is hidden when no data is loaded. Click it to open **Data QC**. The other labels there can be clicked too: **Out of date: run the analysis (F5)** runs the active well, and the number of errors and warnings of its last run opens **Diagnostics** on its **Issues** page.

| Score | State |
|---|---|
| 90 and above | Success |
| 70 to 89 | Warning |
| Below 70 | Error |

The same score appears as **Quality Score** on the **Data QC** tab.

### Notification banners

Non-blocking messages appear in a small card at the bottom of the Data Browser, over the list (with the Data Browser hidden, in the same corner of the window). Nothing in the workspace moves when a card comes or goes. A card has one of three kinds: success, warning, or info. Click the close button on the card to dismiss it; a success card that asks nothing of you leaves by itself after ten seconds (not while the pointer is on it), and so does the note of a run without warnings, which offers **Open Log Display** while you are on Data QC. A warning stays until it is closed or replaced. A long message scrolls inside the card. The rest of this guide calls the card the banner. A new message replaces the one shown; **Earlier (n)** on the banner lists the last messages it replaced (up to ten), and choosing one shows it again. Notes about an action of the Parameters window (a **Calculate** button that found no usable data, or that needs a run first) appear in a banner at the top of that window. Typical banners are:

- a warning when a LAS, tops, or core file has an ambiguous depth unit;
- a success message when an analysis completes, or a warning with **Review** when it completed with warnings;
- a warning naming the failed wells after **Run All Wells**, with **Review**;
- an info message when you stop an analysis;
- one banner with the notes from loading a session or a tops or core file (unmatched well names, missing files, depth coverage);
- a warning when an action needs something first (no LAS file loaded, the active well is not a merged well), with a button that opens the place to fix it where there is one; and
- a success message with the file path after a CSV or Excel export.

The banner is cleared when a new analysis starts. A single failed run opens a dialog that you must dismiss; failed wells in a multi-well run, and runs with warnings, are shown in a warning banner with **Review**.

## Reviewing results

Before the first run, the tabs show a placeholder such as **Run analysis to view summary**. The **Data QC** tab fills in as soon as a LAS file is loaded.

### Data QC

Data quality for the loaded well: well name, depth range, total points, and quality score; available and missing required curves; per-curve statistics (valid percentage, minimum, maximum, mean, standard deviation, score); the formation tops table when tops are loaded; the declared NULL value; the **LAS Merge Report** after a merge; and a triple-combo preview of the logs.

### Conditioning

Quality steps between loading and the analysis, for the active well *(v2.4.1)*. Nothing is set when you open the tool, and a well without any of these steps gives the same results as before. The measured curves and the core file are never changed: the well keeps the settings, and everything is calculated from them again. The tool has three pages; a dot on each tab is green when that step is in use and amber when something in it needs a look.

**Bad hole** marks the samples that were read where the hole is enlarged or rough, in a result curve `BAD_HOLE_FLAG` (0 or 1). A sample is flagged when one of the rules that are switched on says so:

| Rule | Flags a sample when | Needs |
|---|---|---|
| Caliper | the caliper exceeds the bit size by more than the limit (1.5 in to start with) | a caliper curve, and a bit size from a curve, from **Curve Mapping** or from the LAS header |
| Density correction | the size of `DRHO`, positive or negative, is more than the limit (0.15 g/cc to start with) | a density-correction curve; **Correction curve** chooses another one |

A rule that lacks its curve or bit size says so and is not applied; no bit size is guessed. A missing value never flags a sample. When the well has tops, **Limits by zone** takes other limits for a zone, and an empty cell follows the well. The plot shows the curves, the limits and the flagged intervals, and the line under the controls counts them. The changes are kept as you make them, and the run is then out of date.

**Leave bad hole out of the statistics** is off to start with. Switched on, the next run leaves the flagged samples out of the shale point, the automatic Rw and the Swirr estimates, and the permeability estimate from PHIE and the comparison with core leave them out as well. The flagged samples stay in the results with their own porosity, Sw and pay; these move only as far as an estimate the run uses, such as the automatic Rw, has moved. The GR baseline and Rsh use every sample: washouts sit in shale, and a shale line needs its shale. **Diagnostics → Issues** says how many samples each estimate left out, and warns when too few were left and the fallback value was used. The training of a machine-learning model and the LRLC tools do not leave bad hole out. **Diagnostics → Core** draws the plugs that were left out as hollow marks.

**Despike** makes a copy of a curve without its spikes, named after it: `RHOB_DSP`. A sample is a spike when it lies further from the median of the window around it than **Threshold** robust standard deviations, over no more depth than **Widest spike**; a wider departure is a bed and is kept. Resistivity is judged in log10. A spike is replaced by the local median, or left blank. A spike right at a bed boundary can stay, because the values around it already differ much; a lower **Threshold** tends to remove good samples before it reaches such a spike, so look at the plot. Samples near the ends of a curve, or of a gap in it, are not judged, and no value is written into a gap. Before **Add RHOB_DSP** the plot is a preview; afterwards the curve follows its settings at once. **The analysis does not use the new curve until you choose it** on **Parameters → Curve Mapping**. **Remove RHOB_DSP** takes it away again and maps the measured curve where it was used.

**Core shift** moves the core to the depths of the log. Type **Whole core** (positive is deeper), or drag a plug on the plot. An interval with its own shift takes the plugs between its **Top** and **Bottom**, which are depths of the core file; intervals must not overlap, and the plugs must keep their order. The line under the controls compares the core with PHIE of the last run, at the depths of the file and with the shift on the screen, by rank correlation. The shift is never found automatically. Nothing moves until **Apply shift**; then Log Display, Diagnostics, Rock Typing and the machine-learning tools use the shifted plugs, and Rock Typing asks for a new fit when its definitions were made from the core of this well. **Remove shift** goes back to the depths of the file. Loading another core file for the well drops the shift, with a note.

### Petrophysics

Data-driven parameters used in the run (GR min, GR max, Rw, Rsh), a **Calculated Results Preview** table that you can restrict with **Zone**, or with **Top MD** and **Bottom MD** and **Update View**, and histograms of the main properties: Vshale, PHIE, Sw, and permeability. The Sw histogram shows the primary Sw (titled, for example, **Sw — Simandoux (primary)**); the selector above it lists every other Sw method present in the run. The permeability histogram has a selector over the permeability curves present (Timur, Wyllie-Rose). The results table shows Sw, every Sw method present, PHIT, and permeability; a curve the run did not produce is not shown.

### Log Display

A six-track composite log with a shared depth axis, a seventh **Rock Type** track once the results hold rock types, and a **Sw − Sw SHF** residual track once the results hold saturation-height Sw. Controls above the log:

- **Plot Engine** (under **Advanced** at the right of the controls; its tooltip names the engine in use): **Interactive (pyqtgraph)** or **Classic (matplotlib)**. When pyqtgraph is not installed, the first item reads **Interactive (requires pyqtgraph)**, cannot be selected, and **Classic (matplotlib)** is used.
- **Top Depth** and **Bottom Depth:** the visible depth range.
- **Template:** which tracks the log shows; see **Templates** below. The button beside the list opens the **Track Editor**, for templates of your own.
- **Zone:** goes to the depths of a formation, or back to **All depths**. It reads **Custom** when you have moved the log.
- **Vertical scale:** **Fit well**, **1:200**, **1:500** or **1:1000**, from the depth at the top of the log. The scale on the screen is approximate: it relies on the size the screen reports.
- **Show Formation Tops:** toggles the formation overlay in either engine; it is disabled, with a tooltip, when the well has no tops.
- **Zone shading:** shades each zone in the log tracks.
- **Core Points:** draws the core plugs of the well on the log, in both engines (see below). It is disabled, with a tooltip, when no core porosity or permeability is loaded.
- **Tracks & Curves:** a menu with every track of the log and the curves on it. Clear a tick to hide a track or a curve; the menu stays open for the next one, and the other tracks take the room of a hidden track. **Show All** brings everything back. The button says how many are hidden. The choice is kept while the application is open, also for other wells, and each template has its own; it changes the picture only, never the results or the exports. Interactive engine only.
- **HCPV Show** and the HCPV mode: **Net Pay**, **Net Reservoir**, **Gross**, or **Fraction Only**. Both engines draw the track you choose. With **Show** off, the other tracks get its room. The controls are disabled, with a tooltip saying why, before the results hold HCPV curves, and the mode is disabled while **Show** is off.

The two engines differ as follows:

| Engine | Description |
|---|---|
| **Interactive (pyqtgraph)** | Drawn with the GPU where one is available, in software otherwise (see **Rendering** below); the default when pyqtgraph is installed. Move along the well with the scroll bar, the mouse wheel or a drag, zoom the depth with `Ctrl`+wheel, read depth and values at the crosshair cursor, and drag the edges of the depth interval on the depth track to select an interval. |
| **Classic (matplotlib)** | Static, export-quality plots with a navigation toolbar for pan, zoom, and save. |

Both engines draw the same tracks on the same ranges: GR (0–150 API) with Vsh (0–1) on a second axis, porosity from 0.5 to 0 v/v, Sw from 0 to 1 with the primary Sw solid (**Sw — <model> (primary)**) and the other Sw methods dashed, resistivity on a log axis (0.2–2000 ohm.m), and permeability on a log axis (0.01–10 000 mD). A Wyllie-Rose-only run shows the Wyllie-Rose permeability.

**Templates.** The **Template** list chooses the tracks of the log, in both plot engines. The depths on the screen stay when you change it.

| Template | Tracks |
|---|---|
| **Standard Evaluation** | The tracks described above. It needs a run. |
| **Raw Triple-Combo** | The loaded curves, also before a run. **Lithology**: GR 0–150 API, with caliper and bit size 6–16 in. **Resistivity**: Rt, medium, shallow and flushed zone, 0.2–2000 ohm.m on a log scale. **Neutron-Density**: RHOB 1.95–2.95 g/cc and NPHI 0.45 to −0.15 v/v. |
| **CPI Interpretation Summary** | GR/Vsh, RT/Perm, porosity, Sw, **Bulk Volume**, flags, and the Rock Type track when there is one. It needs a run. |

Before a run, the line above an empty log says so and opens the Raw Triple-Combo with one click. GR, RT, NPHI and RHOB are the curves of **Curve Mapping**; caliper (`CALI`, `CAL`, `CALIPER`, `HCAL`), bit size (`BS`, `BIT`, `BITSIZE`, `BSIZE`) and the other resistivities are found by their names, and a caliper in millimetres is drawn in inches. The fills of the Raw Triple-Combo are:

- **Washout**: where the caliper is wider than the bit. Without a bit size there is no washout fill. Enter it on **Parameters → Curve Mapping** when the LAS file has none.
- **Crossover**: where the density curve runs to the left of the neutron curve. Gas does this, but so do a light matrix or a neutron log on another matrix scale, so the fill names what the curves do and not the fluid.
- **Shale**: where the neutron curve runs to the left of the density curve. On these scales a clean water-filled limestone plots close to zero separation, and a dolomite also separates this way.

The **Bulk Volume** track divides the rock, from 0 at the left to 1 at the right, into hydrocarbon (PHIE × (1 − Sw)), free water, bound water, matrix, and shale/clay (Vsh). Bound water is PHIE × SWIRR, never more than PHIE × Sw, and the free water is the rest of PHIE × Sw; where SWIRR is missing all water counts as free. The right edge of the three fluids is PHIE. Where Vsh and PHIE add up to more than 1, the matrix is 0 and Vsh is cut to fit: this is done for the picture only, the results stay as calculated, and the header gives the number of samples. Depths without PHIE, Sw or Vsh stay empty.

**Track Editor.** The button beside the **Template** list opens the editor in a window of its own, so you can work on the log at the same time. It edits the template the log shows. The three built-in templates cannot be changed: **Duplicate** makes a copy that can. There is nothing to save: a change shows in the log a moment later and is kept on this computer. A value that cannot be used yet, such as an empty scale value, is explained in a line, and the log waits for it. **Revert Changes** goes back to the template as it was when you chose it in the editor.

| Part | What you can do |
|---|---|
| **Tracks** | **Add Track** (a track of curves, or one made from the results, such as **Bulk Volume**), **Remove**, **Move Up**, **Move Down**. A template has 1 to 12 tracks. |
| **Track** | The title, and the width beside the other tracks (1 is the usual width). |
| **Curves** | The curve, from the list or typed; the values at the left and right edge (a larger value at the left reverses the scale); the unit; **Linear** or **Log**; the colour and the line. A curve chosen from the list comes with its usual scale, or one that fits it in this well. |
| **Fills between two curves** | The track is shaded where the first curve is to the left of the second. |

A track made from the results has fixed curves and scales. Tracks with two scales write the second above the track; the values of a third are in the header (in Classic: in the legend). **Export…** writes the template to a JSON file and **Import…** reads one; a file that cannot be used is refused with the reason. A session keeps the template it was saved with, so a colleague sees the same log: it is listed as **(from the session)**, and **Keep on This Computer** makes it yours. It goes away with **New Project** or with the next session.

**Rock Type track.** When rock typing is on and applied, both engines add a seventh track of stepped bands, one colour per rock type. The colours come from one ordered ramp, dark for rock type 1 (lowest flow zone indicator) to light for the highest, and unassigned depths are grey. A band is faded and hatched where the rock type comes from the log rather than from core, or where the sample lies close to a boundary between two rock types (a margin below 0.05 in log10 FZI), so a solid band is a rock type measured on core. In the Interactive engine the readout under the log gives the rock type, the FZI and the source at the cursor depth. The track is absent when the run has no rock types.

**LRLC.** When the results hold `RT_SW`, `RT_CUT`, `RT_SAND`, `RT_PYR` or `LRLC_FLAG`, the Classic engine adds a **Resistivity** track after the Sw track (the later tracks move one place to the right). It draws the measured Rt, `RT_SW` solid, `RT_SAND` solid, `RT_PYR` dashed and `RT_CUT` dashed on the 0.2–2000 ohm.m log axis. The Interactive engine already has the resistivity track and adds those curves to it when they exist. The laminar shale volume `VLAM` is drawn dotted on the Vsh axis of the gamma ray track, and the baseline `SW_BASE` as a thin dashed line in the Sw track, so the Sw before and after the corrections can be compared at a glance; it is not counted as an Sw method. The invasion step adds `RT_INV` (solid) and `RXO_INV` (dotted) to the same track in both engines. `VPYR`, `QV_EST`, `M_VAR`, `N_VAR` and `DI_INV` are not drawn: the Interactive engine shows them in the readout under the log. In both engines the Pay Flags track shades the intervals flagged `LRLC_FLAG` (**LRLC**) and `WATER_FREE_FLAG` (**Water-free**). Without those columns the log is unchanged.

**Saturation-height Sw.** When the results hold `SW_SHF`, both engines draw it on the Sw track as a dashed line labelled **Sw SHF**; with SHF Sw used for pay, **Sw SHF (pay)** is drawn dotted. The **Sw − Sw SHF** track, last in the log, shows `SW − SW_SHF` between −0.5 and 0.5: positive where the resistivity Sw is higher than the capillary model. In the Interactive engine the readout under the log also gives the height above the free water level (`HAFWL`, ft) at the cursor depth. Without saturation-height results the tracks are as before.

**Rendering.** **View → Rendering** sets how the Interactive engine draws: **Automatic** (the default) uses the GPU through OpenGL when a graphics card answers and software drawing otherwise, for example on a basic display driver or in some remote sessions; **GPU** and **Software** force one of the two (with **GPU**, an OpenGL that cannot be used, OpenGL ES or older than 2.0, still draws in software, and the status bar says so). The status bar names what is in use after a choice, and **Help → About Petrophyter** shows it under **Rendering**. In software, curves are drawn one pixel wide and not smoothed, which keeps zooming and panning fluid. If OpenGL fails while the log is drawn, Petrophyter switches to software for the rest of the session and says so once on the banner; choose **Automatic** again to retry the GPU. The Classic engine and all other plots are always drawn on the processor. The choice is remembered; the environment variable `PETROPHYTER_RENDERING` (`auto`, `gpu` or `software`) overrules it: while it is set, a choice in the menu is not kept and the status bar says that the variable sets the rendering. For a support question, `Petrophyter.exe --rendering-probe --probe-log <file>` writes one line that names the OpenGL found on the PC, without opening the application.

A long well is drawn with only as many points as the track has pixel rows (the lowest and highest value of the samples that share a row), and only near the visible depths, so a well of 100 000 samples moves as easily as a short one. Zoomed in, every sample is drawn. The readout under the pointer always reads the full curve.

**Track headers and depth track.** In the Interactive engine the depth values are written once, on the depth track at the left; the shaded interval on it is that of the crossplots: drag its top or bottom edge to change it. The log itself does not move. Above each track, a header names its curves with their units and shows the line each is drawn with, between the values at the left and right edge of the track (**log** marks a logarithmic scale). Curves that follow one another on the same scale show the values once. The mouse never changes a horizontal scale. To change one, right-click the track and use **X axis**; the header then gives the values at the edges of what you see, and **Reset View** brings the scale back. In a narrow track a name is shortened and not every value under the track is labelled; point at the header for the full list.

**Moving along the well.** In the Interactive engine, the scroll bar at the right of the log shows which part of the well you see, and moves it. When the whole well is in view there is nowhere to go: the bar is disabled, and the wheel scrolls the page.

| Action | What it does |
|---|---|
| Mouse wheel | Moves up or down the well at the same scale |
| `Ctrl` + wheel | Zooms the depth in or out at the pointer |
| Drag with the left button, also on the depth track | Moves the log |
| `Up`, `Down` | A small step (click the log first) |
| `Page Up`, `Page Down` | Almost a full screen |
| `Home`, `End` | To the top or the bottom of the well |

The view stops at the ends of the well. A vertical scale such as **1:200** stays as chosen while you move, also when the window changes size; a zoom ends it. The log takes the height of the tab, so the values under it are in view, and the page scrolls down to the crossplots.

**Core plugs.** With **Core Points** on, core porosity is drawn as diamonds on the porosity track and core permeability on the permeability scale of the **RT/Perm** track, at any zoom. A hollow diamond at the edge of a track is a plug beyond its scale. The Classic engine draws them the same way, labelled **Core**. In the Interactive engine, with the pointer near a plug, the readout gives its depth and values, the difference between core porosity and PHIE, and core permeability divided by the log permeability. The log is matched to the plug as on the **Core** page of Diagnostics, within the distance set under **Core Matching**. The plugs are drawn at the depths of the file; nothing is shifted.

In the Interactive engine, the readout under the log lists every curve at the cursor depth with its unit, except hidden curves and those of a hidden track, and wraps instead of cutting off. Its height is set for the well, so the log keeps its size while the pointer moves. **Reset View** returns every track to its automatic range after you have zoomed or panned.

Below the log, the **Crossplots** section shows a neutron-density crossplot and a porosity-permeability crossplot. It is open from the start; a click on its title folds it, and the choice is remembered. Use its depth filter and **Update Crossplots**, or leave **Sync with Log Depth** checked to follow the log's depth range: zooming or panning either engine moves the crossplots to the same interval a moment after the last change. Dragging an edge of the interval on the depth track, or typing in the depth filter, turns the sync off, so the interval stays while you move the log; tick it to follow the log again.

See [Visualization and Export](visualization-and-export.md) for more about plots and output formats.

### Diagnostics

The Diagnostics tool has one page for each subject, as tabs in the order of the work: **Issues**, **Shale**, **Porosity**, **Saturation**, **Permeability**, **Net pay** and **Core**. A dot on each tab gives the verdict of its page: green when nothing needs a look, amber for a warning, red for an error, grey when there is no verdict for this well. Before the well has run, the tool says **Run analysis to view diagnostics** instead.

**Issues** comes first, with the **Run issues** of the active well's last run: its errors, warnings, and notes, warnings first; the tab counts them. Each row shows the severity, the zone when there is one, and a **Go to** button that opens the place the issue is about: the related Parameters page (Rw and Rsh, porosity, Swirr, permeability, curve mapping, or the analysis scope), selecting the Rw or Rsh field when the issue is about one of them; the Rock Typing or Saturation-height tool; the section of the LRLC Workbench; or the Diagnostics page concerned. A warning means something was substituted or fell back (an automatic Rw that could not be estimated, missing porosity, a Swirr method with no value), or that a count passed its limit; counts below their limit are notes (**Info**). It reads **No issues in the last run.** when the list is empty.

The next pages cross-validate the results: **Shale** (**Shale Parameters Cross-Validation**: current versus statistical values and deviation), **Porosity** (**Porosity (PHIE) Cross-Validation** with a selectable method), **Saturation**, **Permeability** (**Permeability (k) Validation**) and **Net pay** (**Net Pay Validation**). The shale parameters are the ones **used in the last run**; when the current settings differ, a hint says **Out of date: run the analysis**. A line under each section says whether the values look suspicious.

**Core** compares the log results with core, under **Core Data Validation**: core porosity against the log porosity and core permeability against the log permeability, each as a crossplot with its statistics, and both on a depth track with the core points. It needs core data for the active well (**File → Open Core Data…**) and a run; without core the page says so, with the link **Open Core Data…**. Core samples beside a gap in the log are left out of the comparison and counted (`3 core samples beside a log gap excluded`). How a core sample is matched to the log is set on the **Core Matching** page of the Parameters window.

The **Saturation** page has **Water Saturation (Sw) Cross-Validation** and, under it, **Sw Solver and Porosity Checks**, which lists, for each Sw model and zone (or **Whole well**), the samples with no porosity (Sw set to 1), **Sw > 1.05** (Sw above 1.05 before the limit; a water leg's scatter just above 1 is not counted), at the lower bound, **BVH capped** (the total-porosity hydrocarbon volume of Waxman-Smits or Dual-Water limited to PHIE), **PHIE > PHIT**, and the Waxman-Smits and Dual-Water solver's no-root and failed counts. Columns fit their contents; scroll the table sideways when they do not fit. A cell above its limit (10 % of the zone's samples above 1.05, 5 % BVH capped or PHIE > PHIT, any solver failure) is in the warning colour, with a tooltip. Below the table, **Swirr method used** names the series that fed permeability and how many samples were raised to the 0.05 floor, limited to Sw, limited to 0.60, or taken from Buckles; a zone whose automatic GR baseline found no shale is listed with **zone has no shale; GRmax from the well**. Use the core-calibrated permeability coefficients from the **Permeability** page when the core comparison supports them.

### Rock Typing

The **Rock Typing** tab turns core porosity and permeability into rock types, which the analysis then carries to every well through the logs. It is optional: until you turn it on, no rock-type column or summary is added and the results are unchanged. The equations and their limits are in [Calculation Methods](calculation-methods.md#rock-typing-v180).

The tab shows the work as four numbered steps: **1 Core and setup**, **2 Fit**, **3 Review and apply** and **4 Pay by rock type**. A dot on each step says whether it is done (green), needs attention (amber) or is still to do (grey), and the line above the steps says what to do next, with a link to that step. Every step can be opened at any time.

**Workflow**

1. **1 Core and setup.** Load core data with porosity and permeability in the same row (**File → Open Core Data…**). Without it the tab shows **No core data loaded. Rock typing needs core with porosity and permeability in the same row. Load core data to begin.**
2. **2 Fit.** Choose the **Method** (**FZI clustering**, or **Winland R35** with fixed port-size classes), the **Fit scope**, and the number of **Rock types**. **Suggested: n** next to the count is the count with the best silhouette; the count you set is the one that is used. **Winland R35** always gives five types.
3. Press **Fit**. The fit runs in the background with a progress bar and **Cancel**; nothing is changed until you apply. A fit that cannot be made says why in the status text (too few usable core rows, or a rock type with fewer than 5 samples), without a dialog.
4. Look at the plots, which are on step 2 and again on step 3: the **FZI** plot (histogram of log10 FZI with the boundaries, and a normal-probability plot), **Phi-K** (core porosity against permeability, coloured by rock type, with a dashed curve of constant FZI for each type), **RQI-phiz** (core points with a dashed unit-slope line at each type's FZI, and a solid free-slope fit per type whose slope and R² are listed below the plot; a slope near 1 and a high R² mean one hydraulic unit, and the fit is a diagnostic only, the representative FZI is unchanged), **R35** (with the 0.1, 0.5, 2 and 10 µm lines), and **Lorenz** (the Lorenz curve, the stratigraphic modified Lorenz plot, and a table of its flow-unit segments). On **3 Review and apply**, **Rock type definitions** above the plots lists each type's samples, centre, FZI, boundaries, **k RMSE (log10)** and colour. **Core exclusions** on step 1 counts every core row left out, by reason and well.
5. Press **Apply to project**. This is the only step that writes the definitions to the project; the status text reads **Applied to the project.** and says how to use the rock types.
6. **4 Pay by rock type.** Check **Enable rock typing in the analysis**. Without applied definitions it warns **No definitions applied yet: fit and apply rock types first.** Turning it on does not compute anything by itself.
7. Run the analysis (**Run → Run Analysis**, or **Run All Wells**). Applying or enabling changes the parameters of every well, so wells already run are marked out of date (see [Out-of-date results](#out-of-date-results)). Until the active well has been run, the line under the checkbox reads **Rock typing is on. Run the analysis (or Run All Wells) to compute rock types.** and a **Run All Wells** button sits below it. After the run it reads **Rock types are in the results: Summary → Rock types, Log Display → Rock Type track, and the exports.** If you turn rock typing off while the results still have rock types, it reads **Rock types are in the current results. The next run drops them.**

**Settings** on step 1, folded at first: **Reservoir only (gross sand)** (default on), **Use core labels in the log** (default on), **Lorenz coefficient and SMLP**, **Add R35 column**, **Min PHIE** (0.02), and the **Overburden phi factor** and **Overburden k factor** (both 1.0). Core is used as loaded: overburden and Klinkenberg corrections are not applied unless you enter the factors, which multiply core porosity and permeability before the fit and apply from the next Fit.

**Fit scope.** **Project pooled** fits one set on the core of all wells, so a rock type number means the same rock in every well. **Per well** and **Per zone** also fit a set for each well or zone with at least 20 usable samples; the others use the pooled set, and the status text lists them. A **Set** selector then switches the plots and tables between the sets, and a note says that rock type numbers are not comparable between wells. The scope is a project setting; one scope is active at a time.

**Editing the definitions.** In the definitions table, the **FZI** and the lower and upper boundaries can be edited. Boundaries must increase from rock type 1 upward and FZI must be positive. Counts and **k RMSE** are recomputed from the core at once, and the table shows **edited manually**. Edits never refit. On definitions that are already applied, an edit takes effect in the project immediately and marks the wells out of date; on a proposal that is not applied yet, it changes the proposal.

**Banners.** **Out of date: the core data changed since this fit. Fit again.** appears when the core of any well differs from the core the definitions were fitted on, and **Out of date: the fit settings changed since this fit. Fit again.** when the overburden factors differ. Petrophyter never refits by itself. The other settings (reservoir only, core labels, Lorenz, R35 column, Min PHIE) change the applied definitions at once and need no refit.

**Results for the active well.** After a run, **Pay per rock type (active well)** lists samples, gross sand, net reservoir, net pay, N/G pay, average PHIE and Sw, HCPV, geometric-mean permeability, FZI and the share of core-labelled samples per rock type, with an **unassigned** row; below it, the counts of samples by source (`core`, `log`, `x_vsh`, `x_phie`, `x_perm`, `x_nan`), near-boundary and outside-range samples, and the core-versus-log agreement. A well without core shows a warning that its rock types are log-derived with the project definitions: treat those as a surrogate, because they inherit the shape of the Timur or Wyllie-Rose permeability (see the caveat in [Calculation Methods](calculation-methods.md#rock-typing-v180)).

### Saturation-height

The **Saturation-Height** tab (after Rock Typing; **Interpretation → Saturation-Height**, `Ctrl+6`) turns capillary pressure data into a second water saturation, `SW_SHF`, from the height of each sample above the free water level. It is optional: until you turn on **Compute saturation-height Sw on Run**, no column is added and results, exports and saved sessions are the same as in version 1.9.0. `SW` stays the resistivity result. The equations and their limits are in [Calculation Methods](calculation-methods.md#saturation-height-modelling-v1100).

**Workflow**

The tab shows the work as four numbered steps, one page each: **1 Data and fluids**, **2 Fit curves**, **3 Contacts** and **4 Run and check**. A dot on each step says where it stands: green when it is done, amber when it needs attention (a proposed fit that is not applied, results that are out of date), grey while it is still to do. The line above the steps says what to do next and has a link to that step (**Go to step 2**, or **Open Pc Data…** while no Pc data is loaded). Any step can be opened at any time; the order is shown, not forced. The first time the tab is shown it opens on the step where the work continues.

*Step 1, Data and fluids*

1. Load Pc data (**File → Open Pc Data…**, see [Opening capillary pressure data](#opening-capillary-pressure-data)). **Capillary pressure data** lists, per well and laboratory system, the samples and points the fit will use. Without Pc data **Fit** is disabled and a line says so, with the link **Open Pc Data…**.
2. Check the **Fluids** and the **Interfacial tension**: the water, oil and gas densities (g/cc) and the interfacial tension times cosine of the contact angle (dyne/cm) of each laboratory and reservoir system. The values are typical defaults, marked **Typical values: edit them or confirm them** until you edit one or press **Keep typical values** (the confirmation is saved in the session); check them for your field. While the fluids in use are still the built-in values, a note on the Diagnostics page says so, as a warning when the saturation-height Sw is used for pay. The water must be denser than the hydrocarbon.

*Step 2, Fit curves*

3. Under **Fit settings**, choose the **Model** (**Power law** or **Brooks-Corey**), the **Weighting** (each sample or each point equally), the **Minimum Pc (psi)** at or below which points are left out as closure, and the **Rock type source**.
4. Press **Fit**. It fits one curve per rock type to the core Pc data of all wells, in the background with **Cancel**; nothing is changed until you apply. The J-Sw plot and the **Fits per rock type** table (parameters with standard errors, samples, points, RMSE, basis and status) show the proposal. A fit with too little data says so in the status column. With rock typing on, one fit is made per rock type. With rock typing off, or when the rock types are fitted per zone, there is one fit for every sample, shown as **All**, and a note says so.
5. Press **Apply fit**. This is the only step that writes the fits to the project; wells already run are marked out of date.

*Step 3, Contacts*

6. Set the **Contacts** of the active well (its name is in the title). The table has a **Default** row and one row per zone; a zone without its own value uses the default, and a sample with no contact gets no `SW_SHF`. For each row give the **FWL (ft)**, the **Fluid** (oil or gas) and optionally the **Water density (g/cc)** (blank = the project value). Enter the free water level, not the oil-water contact: the contact sits higher by the entry height of the rock, and using it as the FWL makes Sw too high in the transition zone. The **Datum** is **TVD** (on the log's TVD axis) or **TVDSS**; a TVDSS contact needs the **KB (ft)** typed in. The LAS header values appear only as a hint under the fields and are never filled in. A TVDSS contact with no KB is not used (the status reads **KB required for TVDSS**). Heights follow the mapped TVD curve, else a TVD depth index, else measured depth assumed vertical, as for [formation temperature](#formation-temperature).
7. Optionally select a row and press **Estimate FWL**. It scans candidate contacts for the one where `SW_SHF` best matches the log `SW`, writes it in the row and draws the misfit of each candidate in the **FWL profile** plot, or reports that it is not identifiable (for example when the misfit hardly changes with the contact). It needs an applied fit and a run of the well; the run does not have to be one with saturation height on, so the estimate can be made before the first such run. Nothing changes until you press **Apply contacts**, which stores the contacts for the well and marks it out of date. **Apply contacts** with no free water level in any row stores the datum and KB only and says that none is set.

*Step 4, Run and check*

8. Check **Compute saturation-height Sw on Run**. A line under it says what is still missing (**Fit and apply a curve to compute saturation-height Sw.**, **Set a free water level for a well in step 3, then apply the contacts.**, or **Run Analysis (or Run All Wells) to update the saturation-height Sw.** with a **Run All Wells** button). Under **Inputs of the run**, choose the **Permeability** and **Porosity** columns used for J, and the **Fallback** for a rock type without its own curve (**None** or **Pooled curve (All)**).
9. Run the analysis (`F5`, or **Run All Wells**).
10. Read the **Sw versus height** plot and the **Misfit** table of the active well's last run: for the well, each zone and each rock type, the samples, bias (mean `SW − SW_SHF`), RMSE, MAE and R², with the basis. They are taken over net reservoir samples above the free water level. A large bias means the contact, the fit or the resistivity inputs need a second look. The same numbers are on the **SHF** sheet of the Excel export.

**Fit from logs.** After a run, **Fit from logs** fits the curve to the log `Sw` above the contacts instead of to core Pc. It is not independent of the resistivity `Sw` (it smooths `SW` along a hydrostatic profile), so it is a cross-check only: the fits are shown as **log-derived**, and **Use SHF Sw for pay and HCPV** is disabled for any well that uses one.

**Use SHF Sw for pay and HCPV.** By default `SW_SHF` is a cross-check and pay, N/G, average Sw and HCPV use `SW`. When you check **Use SHF Sw for pay and HCPV** (core Pc fits only), the pay flags, net pay, N/G, average Sw and HCPV use `SW_PAY`, the saturation-height Sw where there is one and `SW` elsewhere; the counts are listed in the run's notes. In a Monte Carlo run, the samples that use the saturation-height Sw keep it in every realisation (see [Uncertainty (Monte Carlo)](#uncertainty-monte-carlo)).

**What to keep in mind.** The permeability used for J can come from the resistivity Sw (through Swirr), and the log rock types are classified from the same permeability, so the residual `SW − SW_SHF` can look smaller than the real disagreement. Core permeability is the independent choice. There is no pressure-gradient free water level and no closure correction beyond the minimum Pc.

### LRLC Workbench

Low-resistivity low-contrast (LRLC) pay is sand that holds hydrocarbons but reads a low resistivity, so a conventional Sw calls it wet. The **LRLC Workbench** tab (after Saturation-Height; **Interpretation → LRLC Workbench**, `Ctrl+7`; **Interpretation → LRLC Panels → LRLC Screening…**, `Ctrl+L`, opens it on the Screening panel) screens for such intervals, overlays the resistivity cutoff that the Sw model implies, offers Pickett, Buckles and Thomas-Stieber diagnostics, finds the likely cause of the low resistivity in each zone, and applies and checks the corrections for it. The equations and their limits are in [Calculation Methods](calculation-methods.md#lrlc-screening-and-diagnostics-v1110).

**Always on** *(v2.1.0)*. The screening is part of every run; there is no switch for it. It costs little (in a test on one well of 50 000 samples, a run took about 0.29 s with it and 0.21 s without). A session saved with LRLC off by an earlier version opens with it on, and its wells show as out of date until they are run. As long as no correction is switched on (an Rt step, a Qv estimate, the sand basis or variable m/n), **LRLC changes no Sw, pay, HCPV, Swirr or permeability value**: it only adds the diagnostic columns below. Switching a correction on is a separate step for each zone in the Remediation panel. A well without a resistivity curve mapped gets no LRLC output and a note.

The tab header shows the active well, a zone selector (**All zones** or one zone of the well) and a status line. Before a run it reads **Run the analysis to compute LRLC results**. When settings or results are out of date, a second line reads **Out of date: run the analysis**, with a **Run All Wells** button. The tab never runs the analysis itself; run it with `F5` or **Run All Wells**.

**The work in four steps.** The panels are numbered in the order of the work: **1 Screening** (which intervals are candidates), **2 Diagnosis** (why the resistivity is low in each zone), **3 Remediation** (the correction for that cause) and **4 Validation** (what the correction changed). **Methods** is the reference and has no number. A dot on each step says where it stands: green when it is done, amber when it needs a run, grey while it is still to do. The line above the steps says what to do next, for example **Step 2: 5 zones have candidate intervals. Tick Diagnose the cause of each zone on Run, then run the analysis.**, with a link to that step; when the corrections are applied it gives the net pay before and after. Any step can be opened at any time.

The usual path is: run the analysis; on **2 Diagnosis** tick **Diagnose the cause of each zone on Run** and run again; select a zone with a probable cause and press **Apply remedy**; run again; read **4 Validation**.

Five panels follow.

**Screening panel**

- **Scope and the four levels.** Choose where a value is set: **Project default**, **Project zone**, **Well default** or **Well zone** (the zone scopes use the zone selector next to them). A zone takes, for each value separately, the first of well zone, well default, project zone, project default, then the built-in value. Under each value a line names the level it currently comes from (for example *well zone UPPER*, *project default* or *built-in*). **Set here** writes the value at the chosen scope; **Inherit** removes it there, so the value falls back to the next level.
- **Screening parameters.** **Rt maximum (ohm.m)** (default 5), **Rt / Rsh contrast maximum** (default 2), **Minimum criteria met (of 6)** (default 5), **Rt cutoff Sw target** (default: the zone's Sw cutoff) and **Movable water tolerance** (default 0.05). These are **design defaults, not published constants: calibrate them per field.** The Vsh, PHIE and Sw cutoffs are not separate LRLC settings; the screening uses the pay cutoffs of the zone as set on the Parameters window, and a line under the values shows them.
- **Indicators** and **Curves** are fold sections at the bottom of the settings column: click the header to open one. The header counts what differs from the defaults, and a section with such a value opens by itself.
- **Indicators.** **Use the gas flag as a hydrocarbon indicator** and **Use deep / shallow resistivity separation**, and the **Swirr column for the movable-water flag** (`SWIRR`, `SWIRR_BUCKLES`, `SWIRR_CLEANZONE` or `SWIRR_STAT`).
- **Curves.** A role for each auxiliary curve the LRLC tools read: `RM`, `RS`, `RXO`, `PEF`, `DTS` and `HIRES`. The radial invasion step reads `RM`, `RS` and `RXO`; the elastic flag reads `DTS`; the Rt deconvolution takes its reference curve from `HIRES`, else `RXO`. A role is found automatically from the curve names (shown as **Auto (name)**, or **Auto (none found)**); pick a curve to override it, or **Not used**. Roles are saved with the well. See [Auxiliary curve roles](data-formats.md#auxiliary-curve-roles).
- **Screening candidates (last run).** One row per zone: samples, **Candidate (ft)** (thickness flagged by the screening), **Candidate, not pay (ft)** (flagged but not net pay), **% of net reservoir**, average PHIE, VSH, Sw and Rt of the candidates, and the zone's Rt cutoff when it is on. A note names any criterion that could not be evaluated in the well, for example when there is neither a gas flag nor a deep and shallow resistivity.
- **Rt cutoff overlay.** **Compute the Rt cutoff (`RT_CUT`) on Run** adds the curve `RT_CUT`, the resistivity at which the primary Sw model returns the Sw target. It is an overlay only: it changes no Sw, flag or pay. A sample whose resistivity is above `RT_CUT` is pay by the Sw criterion. The table gives one cutoff per zone (the Sw target, the cutoff in ohm.m, the samples it is based on and which samples they are: pay, net reservoir or gross sand). **Interpretation → LRLC Panels → Rt Cutoff Overlay…** opens the tab on this section.
- **Elastic flag** *(v1.14.0)*. A section of the content column, below the Rt cutoff overlay. It screens for sand that is not water-bearing from the acoustic impedance and the Vp/Vs ratio, independently of the resistivity. It is off by default.
  - **Compute the elastic flag on Run** switches it on for the project. It adds the columns `AI`, `VPVS` and `ELASTIC_FLAG`, and adds one point to `LRLC_SCORE` where the flag is set (the score then runs from 0 to 7 in that well). **It changes no Sw, pay, HCPV or `LRLC_FLAG`.**
  - **Curves.** A line names the `DT`, `DTS` and `RHOB` curves in use. The flag needs a shear slowness curve: when none is mapped, a warning says so, the flag is skipped, and **Go to Curves** opens the curve roles of this panel. `DT` and `DTS` must be in µs/ft; a curve in µs/m is not converted and the stage is skipped with a note.
  - **After a run** the section shows a line with the flagged samples and thickness, a table with one row per zone (net samples, flagged samples, flagged thickness, invalid samples, the shale `AI` and Vp/Vs and the baseline used), and two crossplots of the relative `AI` and the relative Vp/Vs against porosity for the net reservoir, coloured by the flag, with the wet trend and the threshold lines. The crossplots divide by the median shale of each zone; the run divides by the shale around each depth with the rolling baseline, so single points can differ slightly.
  - **Advanced settings.** The thresholds and the choices behind them are in a collapsed section. It opens by itself when a value differs from its default. It holds the shale baseline (**Rolling median**, **Zone median** or **Shale interval**), the rolling window and the minimum shale samples, the shale Vsh limit, the wet-sample Sw, the water interval, the scope of the wet trend, the minimum wet samples and porosity span, the drops of `AI` and Vp/Vs below the wet trend (default 0.05 and 0.03) and which attributes must deviate. Each value has **Set here** and **Inherit** like the screening parameters, and a line names the level it comes from.
  - **The thresholds are design defaults, not published constants. Calibrate them on wells with known fluids.** The equations and their limits are in [Calculation Methods](calculation-methods.md#elastic-attribute-flag-v1140).
- **Method & Reference.** Below each tool a compact strip shows the method title, one line of short citations and a link, **Assumptions, limits and references**, that opens the [Methods panel](#lrlc-workbench) at that method. On Diagnosis the strip also shows the equations typeset (right-click them to copy as plain text); on Screening *(v1.14.0)* and on the Remediation pages it is one line without equations. Entries marked *(to verify)* have citation details that are not yet confirmed against the original.

**Diagnosis panel.** At its top, **Diagnose the cause of each zone on Run** switches the diagnosis on for the project: a run then adds the Thomas-Stieber laminar shale volume and the cause table. It changes no Sw and no pay. It is the same switch as **Compute Thomas-Stieber** on the Laminated sand page of Remediation. When you tick it, every well that has no Thomas-Stieber end-points at any level gets the proposed ones (the line beside the box names the wells); check them on the **Thomas-Stieber** sub-tab. Without the switch the cause table is filled only by a run with a correction or a Qv estimate on, and the laminated cause is not judged. Four sub-tabs follow, all of which read the last run.

- **Zones.** One row for each zone with its status, the net reservoir thickness, the **Primary cause** and the **Other causes** (each marked *probable* or *possible*) and whether the zone is **Laminated** for the shoulder-bed guard. Select a row to see the **Evidence**: each criterion of each cause with its value, the condition and whether it is met. The criteria, thresholds and the way the primary cause is chosen are in [Calculation Methods](calculation-methods.md#diagnosis). The **Remedy** group, directly under the zone table, lists for each cause what to change; **Apply remedy** switches that correction on for the zone on the Remediation panel and opens it (the analysis is not run). The **Evidence** follows it. The **Qv evidence** table shows the Qv estimate, the clay conductivity level and its three inputs. A zone with too few net reservoir samples reads *Too few net reservoir samples*. The diagnosis is a ranked hypothesis, not a result.
- **Thomas-Stieber.** For each zone the proposed `phi_max` and `phi_sh` (clean-sand and shale porosity), where the proposal comes from (the zone or the whole well), the number of clean and shale samples, and the values applied now. A crossplot of `PHIT` against `Vsh` shows the laminar line, the dispersed line, the line to the shale apex, lines of constant `Vlam`, the end-points and the samples coloured by class. After a run the classes are those of the run; before it, the plot is a preview with the applied or the proposed end-points. A second table counts the classes of the last run per zone (laminar, dispersed, mixed, structural, clay-supported, not classified), with the laminar share, the mean `Vlam` and the number of samples outside the triangle. With **All zones** in the header the crossplot shows every sample of the well, each classed with the end-points of its own zone (the triangle is drawn when the zones share one pair); click a row of the table to see one zone. **Apply end-points** stores the proposal of the selected zone for this well and stays on the page, so the table and the crossplot show it at once; the analysis is not run.
- **Pickett.** A log-log plot of the measured resistivity against porosity (`PHIE`, or `PHIT`), coloured by `VSH` or by zone, with iso-Sw lines from the current `a`, `m`, `n` and Rw of the zone and a highlighted *Sw = 1* line. For a single zone in variable m/n Curve mode *(v1.14.0)* the iso-Sw lines use the variable m model at the median Vsh of the zone, and a note under the plot says which model drew them; with several zones plotted they keep the constant `m`. With formation temperature on, the resistivity is first brought to the Rw reference temperature, so the fitted Rw is the value of the Parameters window. Water-bearing (wet) points are proposed automatically (low `VSH`, the lowest resistivities in each porosity bin); the options are the **maximum VSH**, the minimum porosity, the quantile, the number of bins and the minimum number of points. **Add box** and **Remove box** edit the selection by dragging a rectangle on the plot; **Reset to automatic** discards the manual boxes. The boxes are kept for the zone while the program is open and are not saved in the session. The fit mode is **m and Rw** (slope and intercept) or **Rw only (m fixed)** (m kept at its current value). The fit result shows m, `a·Rw`, Rw, their standard errors, the number of points, R² and a status: *ok*, *too few points*, *narrow porosity range*, or *m outside range* / *Rw outside range* (shown, but not applicable).
- **Buckles.** Porosity against Sw for net-reservoir samples, coloured by zone, with curves of constant bulk volume water (BVW) and the curve of the zone's Buckles number. Samples flagged water-free have their own marker. Points that follow one of the curves are at irreducible water. The table gives, per zone, the samples, the mean BVW, the mean `SW − SWIRR` and the water-free thickness.

**Applying a Pickett fit.** A fit changes nothing until you press **Apply m** or **Apply m and Rw**. The values are written to the **active well**: for a zone selected in the header, as well-zone values of that zone (which makes the zone its own segment of the run, so it re-estimates its own automatic values); for **All zones**, as well values. `a` and `n` are never changed, and the Rw written is the fitted `a·Rw` divided by the `a` of that scope. Applying Rw switches that scope's Rw from Auto to Manual. Before anything is written, a confirmation row under the buttons says where the values go and what changes; **Apply to well** applies them and **Cancel** discards the request. The entries carry the source *pickett* and the date. Apply is disabled unless the status is *ok*. With the fit **Rw only (m fixed)** there is no fitted `m`: **Apply m** is disabled and says so, the other button reads **Apply Rw** and writes only Rw, and `m` stays as it is stored. After Apply the well is marked **out of date** and the results shown stay those of the earlier run until you run again.

**Remediation panel.** Everything that changes Sw is chosen here, zone by zone, and takes effect on the next run. The panel is one page: a list of the corrections on the left and the selected correction's settings on the right. The list has two groups, **Rt corrections** in the order the steps run (**Overview**, **Rt deconvolution**, **Radial invasion**, **Laminated sand**, **Pyrite**) and **Saturation** (**Clay Qv**, **Sw basis**, **Variable m/n**). Each row shows, in grey, its state for the zone: *on* or *off* for an Rt step, *curve* or *scalar* for variable m/n, the basis for Sw basis, and *changed* when it has changes not yet written. The menu entries and **Go to** links of the Rt corrections and Saturation tools open the matching page.

The zone is the one chosen in the **Zone** selector of the Workbench header; the panel has no zone selector of its own. The row above the list holds **Apply to** (**Zone of this well**, **Well default** or **Project default**; it starts on the zone when a zone is selected and on the well default for all zones), and a line that says where changes are written. **Changes are written as you make them**, a moment after the change, as on Screening and in the Parameters window: the step switches, the chain options and every value. There is no Apply or Discard button; to undo a change, set the value back. The wells concerned are marked out of date, and nothing is computed until you run the analysis. Choosing another zone in the header first writes a change that is still waiting, to the zone it was made in. If a set of values breaks a rule (the shale porosity must be at least 0.02 below the clean-sand porosity, and the sensitivity warning limit below the invalid limit), those values are not written and a message names the rule; correct a value and the set is written. A proposal or a fit is written only when you press its button (**Apply proposal**, **Apply fit**, **Apply core CEC**, **Apply end-points**, **Apply remedy**).

A few settings are not scoped by **Apply to**, and the line above the list names where they go: **Compute Thomas-Stieber**, **Compute the VPYR column** and the **Shoulder-bed guard** are project settings, the shoulder-bed mark of RT belongs to the well, and **When a step cannot produce a value** is written as the default of the well (or of the project with **Project default**).

Each Rt step page starts with its switch, for example **Apply the radial invasion correction in zone UPPER** (the end of the text follows **Apply to**). Below it are the inputs most zones need, then an **Advanced** heading with the tuning values (on the Rt deconvolution page *(v1.14.0)* these are a collapsed **Advanced settings** section that opens by itself when a value differs from its default). A step switch at **Well default** or **Project default** starts from what that level lists today, so a zone's own steps are not copied to the default. Ticking **Laminated sand** also ticks **Compute Thomas-Stieber** and ticking **Pyrite** also ticks **Compute the VPYR column**, because the steps need those inputs. Each page ends with a one-line Method & Reference strip; its link opens the full write-up in the Methods panel.

- **Overview.** **Sw reads** names the resistivity the Sw models read in the zone, with the step switches as shown on the page. The table lists each zone and **Other zones (default)**, what it reads and which steps are on, as stored; it is a summary, and the steps are switched on their own pages. **When a step cannot produce a value** chooses between *Invalid step output becomes NaN* and *Use the previous Rt (measured Rt for the first step)*. **Auto Rw and auto Rsh keep reading the measured Rt.** A registered Rt step without a page of its own (there is none in this version) gets its switch here.
- **The mapped RT is shoulder-bed corrected.** On the Overview. Tick it when the curve mapped as RT has already been shoulder-bed corrected or deconvolved. It is saved with the well. In a laminated zone with the laminated-sand step, the run then warns that the laminated-sand correction is meant for the raw deep RT; it still computes the result. With the guard on, the Rt deconvolution step is not applied while this is ticked.
- **The mapped RT is invasion corrected** *(v1.15.0)*. On the Overview, under the shoulder-bed check. Tick it when the curve mapped as RT has already been corrected for invasion. It is saved with the well. The radial invasion step needs the raw deep RT, so with the guard on it is not applied in any zone while this is ticked (*Radial invasion not applied in Zone X: RT is marked invasion corrected (guard).*); with the guard off it runs and the run warns. If the mapped RT is changed later, the note says that the mark is ignored.
- **Shoulder-bed guard (laminated zones).** On the Overview. The same setting as **Interpretation → LRLC Panels → Shoulder-bed Guard (laminated zones)**, which writes at once, as it does here. On by default. The text under it lists, after a run, which zones are laminated and what the guard did there. Shale beds that the logs resolve (at least one response width thick) are left out of the laminated check *(v1.15.0)*, and the line says how much, for example *Zone UPPER: not laminated (10 ft of resolved shale beds left out of the laminated check).* See [Calculation Methods](calculation-methods.md#shoulder-bed-guard).

- **Laminated sand.** **Compute Thomas-Stieber (laminar shale volume) on the next run** switches the decomposition on for the project. The end-points are the clean-sand porosity `phi_max` and the shale porosity `phi_sh` (both *not applied* until set); **Apply proposal** copies the proposed end-points of the zone into the form, and a warning line appears when the zone has no usable end-points. **Vlam source** is **Thomas-Stieber split** or **Constant value**, with the constant `Vlam`. Under **Advanced**: the shale volume limit of the correction and the two sensitivity limits. Without applied end-points Thomas-Stieber gives no `VLAM` and the laminated-sand step has nothing to correct.
- **Pyrite.** **Compute the VPYR column on the next run** switches the column on without using it for a correction. **Pyrite volume** is **Constant VPYR** or **From RHOB and PEF** (needs a PEF curve, mapped as an auxiliary curve role), with the connected pyrite fraction `f` and the pyrite resistivity `Rpy`. Under **Advanced**: the density and PEF of pyrite, of the matrix and of the shale. `f` is 0 by default, so selecting the pyrite step changes nothing until you set it; both values are calibration values for the field. A crossplot of PEF against RHOB shows the samples, coloured by `VPYR`, with the mixing direction to pyrite.
- **Clay (Qv).** **Qv source** is **Constant Qv of the Waxman-Smits parameters** or **Estimate from Vsh and the shale CEC**, with the shale CEC (meq/100 g); the grain density is under **Advanced**. With core CEC loaded, the line under the values shows the calibration (shale CEC, the number of core and log pairs, R²) and **Apply core CEC** copies it into the form. Only Waxman-Smits reads the estimate.
- **Sw basis.** **Automatic** (sand laminae where the laminated-sand step is on), **Sand laminae** or **Bulk**. A line says which porosity and shale volume the zone reads, and warns when the bulk basis is used with the laminated-sand step on, because Indonesian and Simandoux then count laminar shale twice. When the diagnosis has one, a second line suggests the Sw models that fit the corrections of the zone. The primary Sw model is a project parameter and nothing on this panel changes it; **Open Parameters > Sw models** goes to it.
- **Variable m/n.** Gives the zone one cementation exponent `m` and one saturation exponent `n` for every sample, from porosity and shale volume, instead of one pair for the zone. **Interpretation → LRLC Panels → Variable m/n…** opens the Remediation panel on this page. It is off until a zone is set to **Curve**. The page starts with the fit; the controls below it, under **Manual**, set the mode and the models by hand.
  - **Mode.** **Scalar (one m and one n per zone)**, the default, changes nothing. **Curve (m and n per sample)** makes every Sw model, and `RT_CUT`, read `M_VAR` and `N_VAR`.
  - **m model.** **Formula c0 + c1 PHI + c2 Vsh + c3 / PHI** with the four **m coefficients**, or **Shell 1.87 + 0.019 / PHI (carbonates)**. A line under the controls shows the `m` and `n` of the zone, which are used where the curve cannot be evaluated, and **Set c0 to the zone m** copies that `m` into `c0`. The coefficients default to `c0` 2.15 and the others 0, a constant, so setting Curve with the defaults changes nothing.
  - **Shell.** It is used only where the zone's lithology preset is Carbonate. With the Shell model chosen, a badge says what the preset is and whether Shell is evaluated or refused. To use it in another zone, tick **Use Shell in this zone although the preset is not Carbonate**; the run then notes that you confirmed it. In Shell, `m` rises as porosity falls. Borai (1987) reports the opposite trend in tight Abu Dhabi carbonates, so check the formula against core.
  - **n model.** **Constant n of the zone** or **n = d0 + d1 Vsh**, with the two **n coefficients**. There is no fit for `n`.
  - **Porosity.** **Effective porosity (PHIE)** or **Total porosity (PHIT)**, used in the `m` formula and the fit.
  - **Clip range.** A line shows the range to which `m` and `n` are clipped (1.0 to 4.0 by default; the project settings `clip_m` and `clip_n`), and a second line gives, for the last run, the 5th, 50th and 95th percentile of `M_VAR` and `N_VAR`. Clipped samples and samples that fell back to the constant values are counted in the run's messages.
  - **Fit m to the wet points.** After a run, fits `c0`, `c1` and `c2` to the wet points of the Pickett selection, using the Rt the Sw models read (`RT_SW` of the last run, or `RT`) and the zone Rw. It frees `c1` only if the porosity spread of the points allows it and `c2` only if the Vsh spread does, and needs 15 points for each free coefficient. The text below the button names the curve, the basis (**bulk** or **sand**), the porosity, the Rw and the `a` that were read. The table gives the coefficients with approximate standard errors, then the points used, the RMSE and the status. A plot shows the fitted against the observed `m`, and `m` against porosity at three Vsh values with the zone's constant `m` for reference. With an automatic Rw, the fitted `m` depends on an Rw estimated with the constant `m`; the fit moves when the Rt chain changes. The fit writes nothing. **Apply fit** copies it into the settings under **Manual**: Curve mode, the formula model, the coefficients and the porosity; it never changes the `n` model. They are written, like any other change, to the scope chosen in **Apply to** (the coefficients at full precision, though the boxes show three decimals) and marks the wells out of date. **Apply fit** is disabled when the status is *implausible m*. The manual wet-point boxes of the Pickett tab are not saved, so after a restart the fit starts from the automatic proposal.
  - **Fix Rw.** Shown after a fit when the Rw is automatic. It writes the present value as a manual Rw of the zone or well, so that the new `m` does not move it.
  - **Fit n to a reference Sw.** Choose **Core Sw** (a water saturation column in the core file) or **Saturation-height Sw (core Pc fit)** and press **Fit n**. The line below gives `n` with its approximate standard error, the samples used and the misfit in Sw, or the reason no `n` is proposed. **Apply n** writes it to the zone or well; run the analysis to use it. See [Calculation Methods](calculation-methods.md#fit-of-n-to-a-reference-sw).
  - **Pickett iso-lines** *(v1.14.0)*. For a single zone in Curve mode the Pickett tab draws its iso-Sw lines with this model (evaluated at the median Vsh of the zone), and says so under the plot; with several zones plotted, or where the model cannot be evaluated, it keeps the constant `m`.
- **Rt deconvolution** *(v1.14.0)*. Sharpens the deep resistivity in beds thinner than the vertical response of the tool, and gives `RT_DECON`. **Interpretation → LRLC Panels → Rt Deconvolution…** opens the Remediation panel on this page. The step is the first of the Rt chain: the invasion, laminated-sand and pyrite steps read `RT_DECON` where it is on. The page reads the deep curve (`RT`) and one high-resolution reference curve that shows the beds.
  - **Step.** **Apply the Rt deconvolution** at the top of the page switches the step on for the zone (or the default chosen in **Apply to**); like the settings, it takes effect after a run. The box is disabled, with the reason, when the shoulder-bed guard is on and the mapped RT is marked shoulder-bed corrected. When the zone was laminated in the last run, a line says so and gives the two ways out (the laminated-sand correction when the laminations are thinner than the reference curve resolves, or the guard switched off on the Overview page when the reference curve resolves the beds), with a link, **Open Laminated sand**.
  - **Reference curve.** **Automatic** takes the `HIRES` role, else `RXO`, else the mapped density curve, else the gamma ray; or pick one. A line names the curve in use. Without any of them a warning appears with **Open Screening > Curves**. The boundaries come from the reference curve, so a curve that does not show a bed gives no boundary there.
  - **The deep curve is already vertically enhanced.** Set this check for an array induction curve or any other curve that was enhanced before delivery. With the shoulder-bed guard on, the step is then not applied in any zone; with the guard off it runs with a warning. The app never sets it: when the mapped deep curve looks like an array or high-resolution induction curve, a note on the page and a warning in the run say so.
  - **Tool and response width.** **Tool** offers generic presets (array induction 1, 2 and 4 ft, deep laterolog 2 ft, deep dual induction 8 ft) and **Custom**; the preset sets the **FWHM** (the vertical resolution of the deep curve, in feet), and with Custom you type it. **The widths are generic, not specifications of any tool**: while a preset or the default is used, the badge **generic, confirm with tool charts** is shown. **Confirm the width against the charts of the tool that was run, because the result depends on it.** A laterolog preset adds a note that the Gaussian response is only an approximation for it. **Response** is **Gaussian** (default) or **Doll geometric factor** with the coil spacing; the Doll response is the closed form of the two-coil geometric factor, checked against its numerical integral; the original paper was not consulted.
  - **Propose.** Computes the result for the zone in a background task and shows it; nothing is written. The plot has three tracks: the reference curve, the measured and deconvolved deep curves, and the picked boundaries. A line gives the beds, the boundaries and the reference curve. Beds thinner than the response width are only partly recovered.
  - **Response-width sensitivity.** Under the proposal a line shows how the answer moves with the width: **the median Rt increase in the raised beds at 0.8, 1 and 1.25 times the response width**, with the count of samples over the change limit at a width where some were rejected. A large spread means the answer depends on the width; check it against the charts. It is information only.
  - **Editing the boundaries.** **Add boundary** and **Remove boundary** let you click on the reference or the Rt track to add a boundary or to remove the nearest one; the table lists every boundary with its origin (automatic, added or removed), the bed below it, the Rt before and after and whether the bed sits on a bound. **Delete boundary** (or **Restore boundary** for a removed one) acts on the selected row and **Reset edits** clears all edits. Each change runs the proposal again.
  - **Apply proposal.** Writes the inputs and the boundary edits of the proposal as the settings of the page; the well is then marked out of date.
  - **Windows and counts.** A table lists each solve window with its beds, smoothing weight, relative misfit and status, and a line counts the samples that are valid, amplified (beyond the change limit), within one response width of a segment end, or empty. A window with a high misfit usually has a missing or wrong boundary. The misfit warning is automatic (twice the relative noise you set for the deep curve) unless you set a value.
  - **Advanced settings.** A collapsed section with the smoothing of the reference curve, the edge threshold, the minimum contrast and minimum bed thickness, the solve window and overlap, the solver (**Regularised least squares** or **Multiplicative iteration**), the smoothing weight (**Automatic** or a value), the relative noise of the deep curve (default 0.03), the output (**Bed values (blocky)** or **Bed values with the fit residual**), the largest change from the measured Rt (default 10), the misfit warning (**Automatic** or a value) and the tolerance of boundary edits. It opens by itself when a value differs from its default. The tool, response and solver settings are saved with the well and used in every zone (**Apply to** a zone writes them as the default of the well and says so); the largest change and the misfit warning belong to the zone.
  - **Interactions.** With the guard on, the step is dropped in a laminated zone and when RT is marked shoulder-bed corrected; use the laminated-sand correction there. When the radial invasion step runs in the same zone, a note says that only the deep curve is deconvolved. In a Monte Carlo run `RT_DECON` is held at its value. The equations, the invalid cases and the limits are in [Calculation Methods](calculation-methods.md#rt-deconvolution-for-thin-beds-v1140).
- **Radial invasion.** Corrects the deep resistivity for mud-filtrate invasion, from the deep, medium and shallow resistivity curves, and gives `RT_INV`, `RXO_INV` and `DI_INV`. **Interpretation → LRLC Panels → Radial Invasion Correction…** opens the Remediation panel on this page. A warning at the top says: **RM, RS and RXO must already be corrected for borehole, mud and shoulder-bed effects; this step does not correct them.**
  - **Step.** **Apply the radial invasion correction** at the top of the page switches the step on for the zone (or the default chosen in **Apply to**); like the settings, it takes effect after a run.
  - **Curves.** A line names the `RM`, `RS` and `RXO` curves found, or *not mapped*. When `RM` or `RS` is missing the line is a warning with a link, **Open Screening > Curves**, that goes to the curve roles. The step needs the deep curve and `RM` and `RS`, or the deep curve, one of them and `RXO`; otherwise it is skipped in the zone and the run says so.
  - **Tool.** **Generic induction**, **Generic laterolog** or **Custom radii**. The **Investigation diameters** (deep, medium and shallow, in inches) and the **Shape exponent p**, under **Advanced**, follow the preset; they can be edited only with Custom radii. **The presets are generic placeholders, not specifications of any tool.** While a preset is used unchanged, the badge **generic, confirm with tool charts** is shown, the run gives an information message and the exports record the tool as unconfirmed. Confirm the diameters and the exponent against the chart book of the tool that was run.
  - **RXO.** **Use RXO as the flushed-zone resistivity** (the default, effective only when `RXO` is mapped) or **Ignore RXO**.
  - **Limits of the fit.** Under **Advanced**: **Smallest diameter** (default 8 in, about the bit size) and **Largest diameter** (default 120 in), **Minimum curve contrast** (default 1.15; below it the sample is non-unique and keeps the measured Rt) and **Maximum rms of the fit (ln)** (default 0.15, used only when there is a redundant observation).
  - **Rmf.** **Rmf (ohm.m)** and **Rmf temperature (°F)** (default 75). `Rmf` is used only as a lower bound for `Rxo` at formation temperature and as a check; leave it unset to have no bound. If the LAS header holds an `Rmf`, a line reads, for example, **Header: Rmf 0.35 ohm.m at 68 °F.** and **Apply header Rmf** copies it into the form, where it is written like a value you type. Header values in °C are converted; a value with another unit is not offered, and a value without a unit is taken as ohm.m. The temperature comes from the surface temperature, gradient and datum of the Parameters window. See [Data Formats](data-formats.md#mud-values-in-the-las-header-v1130).
  - **Counts.** A table lists for each zone the tool, the valid samples, the fitted and non-unique samples, the samples with the diameter at the lower and the upper bound, the poor fits, the failed samples and those with missing curves, with the median of `RT_INV / RT` and of `DI_INV`.
  - **Plots.** **Profile at a depth** shows the resistivity against radial distance for the chosen depth (a spin box, or a click on the crossplot): `Rxo` out to the diameter, then `Rt`, with the tool readings as markers and the model's apparent values as crosses. The **RS/RT against RM/RT crossplot** shows the samples with the loci that the generic model gives for `Rxo / Rt` of 0.05, 0.1, 0.3, 3, 10 and 30 as the diameter changes. It needs only `RT`, `RM` and `RS`, so it is useful before the step is switched on.
  - **Interactions.** The shoulder-bed guard does not block this step, except when the mapped RT is marked invasion corrected (see the Overview). The step runs before the laminated-sand and pyrite steps, so those read `RT_INV`. In a Monte Carlo run `RT_INV` is held at its value.

Each tool has a compact **Method & Reference** strip; on Diagnosis it shows the equations, on Screening and the Remediation pages it is one line. The full write-up is in the **Methods** panel.

**Methods panel.** The last panel, after Validation, is a reference for every method of the Workbench. A list on the left groups the methods by where the tool lives (Screening, Diagnosis, Remediation); the page on the right shows the typeset equations, a **Where** table that explains each symbol with its units, the criteria table of the screening, the assumptions and limits as paragraphs, and the full references with DOI links. It is read-only and follows the theme. The link in any Method & Reference strip opens it at that method, and a **Back to …** link at the top of the page then returns to the panel and page the strip is on.

**Validation panel.** Compares the well with and without the corrections, after a run in which a correction was active. It reads **Compared with the Sw this well gives without the corrections**: the "before" is the measured Rt, the constant Qv and the bulk basis, with the same model and cutoffs. The table **Pay before and after the corrections** gives, for the well and each zone, the net pay, the change in feet, the average Sw in pay and the HCPV, before and after. A line says whether pay Sw is the resistivity Sw or saturation height where available; the corrections change pay only at samples that saturation height does not hold. When saturation-height results exist, **Resistivity Sw against saturation-height Sw** gives the bias and RMSE before and after (smaller is better). The plot **Sw before and after** has two tracks on one depth axis. The first draws the Sw before (`SW_BASE`, grey) and after (`SW`) with the gap between them filled: green where Sw is lower after the corrections, amber where it is higher; `SW_SHF` is dashed when there is one. The second draws the change of Sw by itself. The plot opens on the interval where the corrections changed Sw, named in the line above it (outside it the two curves are the same); use the toolbar to move or zoom. The Zones table of the Summary tab adds **Net (base)**, **Avg Sw (base)** and **HCPV (base)** columns for the same comparison.

**Results added.** When a resistivity curve is mapped, a run adds `BVW`, `WATER_FREE_FLAG`, `LRLC_SCORE` and `LRLC_FLAG`; `RT_CUT` when the cutoff is on; and `RT_SW`, the resistivity the Sw models read, only when a correction step is active. The corrections add `VLAM`, `VDISP`, `PHI_SAND` and `TS_CLASS` (Thomas-Stieber), `VPYR`, `QV_EST`, `RT_SAND`, `RT_PYR`, and the baseline `SW_BASE` and `NET_PAY_BASE_FLAG` where one is active; the deconvolution step adds `RT_DECON`, the invasion step adds `RT_INV`, `RXO_INV` and `DI_INV`, a zone in curve mode adds `M_VAR` and `N_VAR`, and the elastic flag adds `AI`, `VPVS` and `ELASTIC_FLAG` (and one point to `LRLC_SCORE`); see [Data Formats](data-formats.md#lrlc-result-columns) for the units. The columns go to the exports like any other, and the Log Display shows them (see [Log Display](#log-display)). In a [Monte Carlo run](#uncertainty-monte-carlo) the corrections are held at their values, and `Rsh` also moves the laminated-sand Rt; the Uncertainty tab says which inputs are not varied.

**A short workflow for a laminated sand.**

1. Run the analysis and look at the **Screening candidates**. On **2 Diagnosis**, tick **Diagnose the cause of each zone on Run** and run again, then read the **Zones** table.
2. If a zone shows *Thin beds / laminations* (probable), open **Diagnosis → Thomas-Stieber**. Check the proposed `phi_max` and `phi_sh` against the crossplot: the clean samples should sit near the clean-sand end-point and the shale samples near the shale one.
3. On that sub-tab press **Apply end-points** when the zone has none yet (ticking **Diagnose** already stored the proposals for wells without end-points). Back on **Zones**, press **Apply remedy** for the zone, or on the **Laminated sand** page of **Remediation** tick **Apply the laminated-sand correction (Hagiwara)** (this also ticks **Compute Thomas-Stieber**). Leave the Sw basis on **Automatic**. If the mapped RT is shoulder-bed corrected, tick that box on the **Overview**, or better map the raw deep resistivity.
4. Run the analysis (`F5`). The log shows `VLAM`, `RT_SAND` and `SW_BASE`.
5. Open **Validation** for the net pay, average Sw and HCPV before and after, and the Sw comparison with saturation height if you have it. Check the Sw model: Archie or Waxman-Smits suit the sand basis.
6. Pay that grows with the correction is a hypothesis to check against test or core results, not a finding.

**Scientific References.** **Help → Scientific References…** opens a read-only list of the literature behind the methods, grouped by method, with DOI links. Entries whose details are not confirmed end with *(citation details to be confirmed)*. **Export BibTeX…** writes the whole list as a `.bib` file.

**Sessions.** LRLC settings are saved with the session, in format 2.5, only when LRLC is used, and in format 2.6 when a laminated-sand, pyrite, Qv, guard or diagnosis setting, an Rt step of those kinds or a shoulder-bed mark is in use. Format 2.7 is written when a zone uses variable m/n curves or the radial invasion step, or any of their settings is stored, format 2.8 *(v1.14.0)* when the elastic flag is on, a zone uses the Rt deconvolution, or any of their settings is stored, and format 2.9 *(v1.15.0)* when a mapped RT is marked invasion corrected. Version 1.14.0 opens a 2.9 session with a notice and without the mark, and then applies the invasion step again. Version 1.13.0 opens a 2.8 session with a notice and without those settings; the deconvolution is then skipped with a note. After an upgrade, wells with LRLC on show as out of date once; a run gives the same numbers. See [Session Management](session-management.md).

### Machine Learning

The **Machine Learning** tab (also **Interpretation → Machine Learning**, `Ctrl+8`) trains three kinds of model on the wells of the project. All three are optional: a project that uses none of them calculates exactly as before. The tab needs scikit-learn; without it the tab says so and nothing else changes.

| Task | What it predicts | How a run can use it |
|---|---|---|
| Log imputation | NPHI, RHOB, DT, GR or RT from the other curves | The filled curve can replace the measured one in the analysis, per well. A filled GR or RT carries a stated risk (see below). |
| Permeability | `PERM_ML` from the logs, trained on core permeability | Choose **ML** as **Primary permeability** in the Parameters window. |
| Rock type | `ROCK_TYPE_ML` from the logs, trained on core rock types | Set **Rock-type propagation** to the classifier. Core labels still take precedence. |
| Interpreted property | `VSH_ML`, `PHIE_ML`, `PHIT_ML` or `SW_ML` from the logs, trained on the results of the training wells' last run | Display, QC and export only. The Log Display draws the prediction dashed beside the run's own curve. |

**Workflow.** The tab shows the work as four numbered steps, with a dot on each and a line above them that says what to do next. On **1 Data and features**, pick the task and the target and tick the training wells and the features. On **2 Train and validate**, choose the model and how it is tested, then **Train**; the checks and **Train** stay below the settings, which scroll, and the model card on the right shows the result. The button is disabled, with the reason shown, when there are too few wells or samples. Training runs in the background and can be cancelled. On **3 Register and apply**, a trained model is kept only after **Register model**, and **Apply to wells…** writes the prediction to the chosen wells; nothing is written to a well before that. **4 Use in analysis** holds the switch that lets the model selected in step 3 feed a run.

**Choose how the model is tested.** On step 2, **How to test** offers three methods; pick one before training. A method the ticked wells do not allow is greyed out and its tooltip says why. **Each well in turn (LOWO)** is the default with two or more wells: every ticked well is left out once and predicted by a model trained on the others, and the final model is trained on all of them. From eight wells up the wells can be left out in groups (**Advanced → Folds**). **Chosen test wells (blind test)** shows a second list, **Test wells**: tick the wells to hold out. They are never trained on; the model is trained on the other ticked wells and scored once on the test wells, and its warnings are judged on the test wells only. Use it when you already know which wells you want to keep as an independent check; with one test well the score rests on that well alone. **Depth blocks (one well)** is the only method for a single well: the score comes from depth blocks of that well and the card says the result is optimistic. The model card names the method and, for a blind test, the test wells; a test well that lacks a feature cannot be scored and is named. Read the model card before using a model: it lists the score per well, the comparison with a simple baseline and every warning. For a log or permeability model the card also plots the held-out samples: predicted against observed, and the residual against depth, coloured by well. These plots need the held-out predictions, which are not saved in the session file; after reopening a session, use **Retrain** to see them again. **Compute feature importance** refits each validation fold and shuffles one feature at a time in its held-out samples; the bar is the loss of score. Correlated logs share their importance, so a short bar does not prove a log is useless. On the Diagnostics tab, core plugs whose log sample rests on a modelled input are drawn as hollow markers on the core crossplots and are not part of the statistics.

**Models that carry a risk.** Three kinds of model may feed the analysis but say what you accept, beside every switch that turns them on, on the model card and as a warning in every run that uses them (`ML_MODEL_RISK`):

- **A filled GR.** The shale volume of the filled samples rests on a model, and GR depends on tool vintage and borehole corrections the data does not carry.
- **A filled RT.** Resistivity depends on the fluid. A model trained on wells whose sands hold hydrocarbon predicts a high RT in the sands of any other well, so a saturation or pay computed from a modelled RT is not evidence of hydrocarbon.
- **A model with VSH or PHIE as a feature.** It reads those curves from the well's last run. Its output belongs to the parameters of that run: when the well's parameters change, the output is out of date and is no longer used until you apply the model again. The prediction is not recomputed when the run that uses it changes VSH or PHIE; to iterate, run, apply, and run again.

Whatever the curve, a sample with a modelled input never calibrates an estimate: the GR baseline, the shale point, the automatic Rw and Rsh and the Swirr estimate are taken from measured samples only. With a filled RT, the Rt deconvolution and the invasion step of the LRLC Workbench do not run on the modelled samples (they model a tool response); those samples keep their value through these steps, and the run says how many. A model that uses the output of another model as a feature stays display only.

**Interpreted properties.** The task **Interpreted property** trains on wells you have already run: the label is the VSH, PHIE, PHIT or SW of each training well's last run, and the features are measured curves only. The model reproduces that interpretation from the logs. It does not check it: an error in the training wells' parameters is learned with everything else. Use it to carry an interpretation to a well with fewer curves, or as a QC of where a well departs from the others. The output never feeds the analysis. Run the training wells first; samples whose result rests on a modelled input are left out of training. The model shows **Out of date** when the parameters of a training well change, because its labels are then another run's. For `SW_ML`, tick RT as a feature, with the same caveat as everywhere else: resistivity depends on the fluid.

**Synthetic curves are marked.** A predicted curve is a model output, not a measurement. Exports describe the columns as `SYNTHETIC`, the Provenance sheet names the model, and the workbook gains an **ML Models** sheet. The flag columns (`NPHI_ML_FLAG`, `PERM_ML_FLAG`, `ROCK_TYPE_ML_FLAG`) are 0 where nothing was predicted, 1 for a normal prediction and 2 where the sample lies outside the range the model was trained on.

**A filled curve in the analysis.** With **Use the filled curve in the analysis** the run reads the measured curve where it exists and the model where it does not. The curve mapping is not changed. `ML_INPUT_FLAG` marks the samples that rest on a filled value, and the summary states how many samples and how much net pay they are. Three rules apply on those samples:

1. Estimates for the whole well (shale point, automatic Rw, Swirr, the saturation-height fit on log Sw) leave them out.
2. Direct detections are not evaluated there: no gas flag, no pyrite volume, no elastic flag, and the porosity criteria of the low-resistivity screening count as not evaluable.
3. Everything else (Vsh, porosity, Sw, permeability, pay, HCPV) is calculated and flagged.

**Out of date: retrain.** A session stores the description of each model, not the trained model itself. After loading a session the models show **Out of date: retrain**; the banner offers to retrain them, which gives the same model from the same data. Until then a run that asks for a model output uses the measured curve, the log cutoffs or the Timur permeability and warns about it.

**Uncertainty.** Monte Carlo keeps the model outputs fixed in every realisation. The error of the model is not varied, so the spread is understated where a result rests on a model; the Uncertainty tab says which outputs were held.

### Summary

Results at a glance: the analysis scope (whole well or the selected formations), **Net Pay Analysis** (gross sand, net reservoir, net pay, N/G reservoir, N/G pay, and the average PHIE and Vsh in pay weighted by thickness and the average Sw weighted by pore volume), **HCPV Summary** (gross, net reservoir, and net pay), a **Thickness Summary** chart, and **Used in last run**: the Vsh, PHIE, and Sw cutoffs that run used (not the current settings). When the zones used different cutoffs, the cell reads, for example, **varies by zone (0.25–0.40)**. Before a run it shows **—** and **Run to see the parameters used**; when the current settings differ from the run, a hint says **Out of date: run the analysis**.

When the active well has formation tops, a **Zones** table gives one row per zone: top and bottom, gross, net, N/G, average PHIE and Sw, HCPV, and the a, m, n, Rw, and cutoffs used; hover a parameter to see its source (for example **well·zone** or **auto (fallback: well)**).

A zone that ends up with no gross, no net reservoir, or no net pay is marked so you can check whether that is expected. Hover the zone, top, or bottom cell for the reason:

| Zone result | Row | Meaning |
|---|---|---|
| No valid samples | Muted | VSH, PHIE, or Sw is missing over the whole zone. |
| No gross | Muted | No sample passes the Vsh cutoff: shale by this cutoff, as expected for a seal. |
| No net reservoir | Warning colour | Gross exists but no sample passes the PHIE cutoff. Tight rock, or check the cutoff and the porosity inputs. |
| No net pay | Muted | Net reservoir exists but no sample passes the Sw cutoff. May be water-bearing; check the Rw inputs if pay is expected. |
| Zone has no shale | Info colour | The zone's automatic GR baseline found no shale, so GRmax comes from the well. |

These marks are diagnostic, not errors, and no dialog opens. On the Parameters window **Zones** page, the cutoff cell that caused the result (Vsh, PHIE, or Sw) is marked the same way and carries the same tooltip, at **Well** scope for the active well while its results are up to date.

With two or more wells, a **Wells** table lists every well with its status, pay summary, and **Issues** (the number of warnings, or the error of a failed well), plus a **Field total** row (thickness and HCPV summed, PHIE and Vsh weighted by net pay, Sw weighted by pore volume). The Field total counts wells whose results are current or out of date and leaves out wells whose latest run failed; its status reads, for example, **4 wells (1 out of date)**. Check **Show zones per well** to add each well's zones. Click a well's row to make it the active well.

When the run has rock types, a **Rock types** group sits below the Zones table. For the active well it lists, per rock type and for the unassigned samples, the gross sand, net reservoir and net pay thickness, N/G pay, the average PHIE and Sw in pay, the HCPV, the geometric-mean permeability, the FZI and the share of core-labelled samples; with two or more wells it also lists each well's rock types. A **Field total** per rock type is shown only for a **Project pooled** fit, where a rock type means the same rock in every well; for a per-well or per-zone fit the table reads **mixed definitions** and shows no field total. The group is hidden while rock typing is off and no run has rock types. When rock typing is on but the active well has not been run with it, the group shows a hint instead: **Rock typing is on. Run the analysis for this well (or Run All Wells) to see pay and HCPV per rock type here.**, or, when no definitions are applied, **Rock typing is on but no definitions are applied. Fit and apply them in the Rock Typing tab.**

### Uncertainty (Monte Carlo)

The **Uncertainty** tab turns the deterministic HCPV and net pay into a range. You give some parameters a distribution, Petrophyter re-evaluates the wells many times with values drawn from those distributions, and the tab reports **P90 / P50 / P10** for the field, each well and each zone, plus a histogram, an exceedance curve and a tornado. It is optional: until you enable a distribution nothing is computed, and the deterministic results, the Summary and the exports are never changed by it. The equations are in [Calculation Methods](calculation-methods.md#uncertainty-monte-carlo-v190).

**Setting up the distributions.** Open **Parameters → Uncertainty** in the Parameters window (page group **Uncertainty**). Each row is one parameter: **a**, **m**, **n**, **Rw (ohm.m)**, **Rsh (ohm.m)**, **Vsh cutoff**, **PHIE cutoff**, **Sw cutoff**, **Matrix density**, **Fluid density**, **Shale density**, **Shale neutron**, **NPHI matrix**, **GR clean**, **GR shale** and **Temperature gradient**. For a row:

- check the box on the left to vary that parameter (the other controls stay disabled until you do);
- **Kind** is **Triangular** (Low, Mid and High), **Normal** (Mid is the mean offset, Sd the standard deviation; draws are truncated at three standard deviations) or **Uniform** (Low and High);
- **Mode** is **Relative** or **Additive**. A relative offset is a percentage of the value (Low `-10 %` and High `+10 %` give values between 0.9 and 1.1 times the value); an additive offset is in the unit of the parameter (m `-0.15` to `+0.15`). Rw, Rsh, a and the temperature gradient start as relative, the others as additive;
- **Per well** gives each well its own draw of the parameter. It is used only when **Between wells** (below the table) is not **Shared**.

Low, Mid, High and Sd are offsets from the value the analysis resolved for each well and zone, not absolute values. With **Shared** draws the same draw is applied to every well and zone in a realisation, on top of whatever scopes, lithology presets or automatic estimates gave each of them its own value, so the wells move together (the widest field spread). A line under the table repeats this and names what is not varied: **porosity inputs (densities, shale point, NPHI matrix, gas correction), GR baseline, temperature, depth**, without those you have enabled. A tornado without them understates the total uncertainty. An automatic Rw, Rsh, shale point or GR baseline is varied about its estimate and not estimated again.

**Temperature gradient.** It acts only in wells where the temperature correction of Rw, or the Waxman-Smits B from temperature, is on. When no well uses either, the page and the run say that it has no effect.

**m and n as curves** *(v1.13.0)*. When a well has a zone in variable m/n Curve mode, the distributions of **m** and **n** are one additive offset for the whole curve: the draw is added to `M_VAR` or `N_VAR` at every sample and each sample is held to 1.0 to 4.0. The mode must be **Additive** for both; with **Relative** the run is refused with *m: m and n are curves in this well: use additive offsets.* The coefficients, the clip range and the curve shape are not varied, and the result and the exports list *m/n curve shape (coefficients; only a whole-curve offset is varied)* among the inputs that are not varied. When the radial invasion step is on, `RT_INV` is held at its value for every realisation and *invasion-corrected Rt (frozen)* is listed the same way; the tool diameters and `Rmf` are not varied. The same holds for `RT_DECON` *(v1.14.0)*, listed as *deconvolved Rt (frozen)*, and the elastic flag is not part of the run.

**Suggested ranges** fills every row with a triangular range and its default mode: a ±10 %, m ±0.15, n ±0.20, Rw and Rsh −20 % to +25 %, Vsh cutoff ±0.05, PHIE cutoff ±0.02, Sw cutoff ±0.05, matrix and fluid density ±0.02 g/cc, shale density ±0.03 g/cc, shale neutron ±0.03, NPHI matrix ±0.01, GR baselines ±10 API, temperature gradient ±15 %. These are design defaults, not measured ranges. It overwrites the values you typed but enables nothing; use it as a starting point and edit the ranges to what you know about the field.

Below the table:

- **N** is the number of realisations, from 50 to 5000 (300 by default). Use more for smoother percentiles.
- **Seed** and **New seed**: the same seed, N, sampling and ranges always give the same numbers, so a result can be reproduced; **New seed** draws a different random seed.
- **Sampling** is **Latin hypercube** (the default; it covers each range evenly, so percentiles settle with fewer realisations) or **Random**.
- **rho(m, n)** is the rank correlation between the m and n draws, from −0.95 to 0.95. The default 0 draws them independently; a non-zero value needs both m and n enabled, otherwise the page reports it and the run is refused.
- **Between wells** decides how the parameters marked **Per well** are drawn: **Shared** (one draw for all wells, the default), **Independent** (each well has its own) or **Correlated**, with **rho(wells)** between 0 and 1. With independent draws the errors of the wells partly cancel in the field total, so its P90 to P10 range is narrower. Rw is not marked by default, because wells in one aquifer share the error of Rw. See [Calculation Methods](calculation-methods.md#draws-between-wells).

Edits are stored in the project at once and mark the session as changed, but they never make a well out of date. A message under the controls explains an invalid setting (for example a triangular range whose Low is above its High). Nothing enabled is a normal starting state, not an error.

**Running and stopping.** Choose **Run → Run Uncertainty…** (or press **Run Monte Carlo** on the Uncertainty tab; there is no keyboard shortcut). It uses the current parameters of every well that has data and an RT curve, whether or not the wells have been run. The status bar shows `Monte Carlo 230/300`, and you can keep working. **Run → Stop Monte Carlo** (or **Cancel** on the tab) stops the run and keeps no partial result. The action is greyed out, with a tooltip saying why, when no distribution is enabled, when a Monte Carlo run is already going, or while an analysis run is in progress; starting it with no well that has an RT curve shows a warning banner instead. The run works on its own copy of the data and parameters. **New Project** or **Load Session…** cancels a Monte Carlo run and discards its result. Closing the window while it runs asks **Monte Carlo is still running. Quit anyway?** If it fails, a **Monte Carlo failed** dialog gives the reason.

**Reading the tab.** Choose the **Metric**: HCPV net pay, HCPV net reservoir, Net pay, Avg PHIE in pay or Avg Sw in pay. HCPV and thickness are in ft (HCPV is a column thickness per unit area, not a volume). The header line gives the seed, N, sampling and the run time.

- **Table.** One row for the **Field**, then each well with its zones indented, with **P90**, **P50**, **P10**, **Mean**, **Deterministic**, **N valid** (realisations where the metric is defined) and **P(zero)** (the share of realisations with no net pay). The convention is the industry one: **P90 is the low case, the value exceeded with 90 % probability; P10 is the high case**, so P90 ≤ P50 ≤ P10. **Deterministic** is the same calculation with every offset at zero, on the current parameters. The Field row is computed from the per-realisation field totals, not by adding well percentiles, so it can differ from the sum of the wells' P90 values. Select a row to draw it.
- **Histogram and exceedance.** Bars of the realisations for the selected row, with P90, P50 and P10 as vertical lines and the deterministic value dashed, and the exceedance curve (the percent of realisations at or above each value) on the right axis.
- **Tornado.** For HCPV net pay and Net pay, one bar per enabled parameter: the output when only that parameter is at the 10th and at the 90th percentile of its own distribution and everything else is at its base value, sorted by swing, with the deterministic value as the centre line. The table below gives the input values, the outputs, the swing and a **Rank corr. (field)** column, the rank correlation of the parameter's draws with the field value of the selected metric over all realisations. The tornado changes one parameter at a time, so it misses interactions; the rank correlation, which uses the whole sample, is the cross-check.
- **Diagnostics.** The share of draws clipped to the physical limits of each parameter, the share of realisations with no net pay for each well, any well left out and why (for example no RT curve), and warnings. **Percentiles not converged at N = ...; increase N** appears when P90, P50 or P10 of the field HCPV net pay or net pay differ by more than 2 % of the P50 between the first and the second half of the realisations; raise N and run again.

**Out of date.** An **Out of date** chip appears when the result no longer matches the project: a well's parameters changed (or it was removed), a well with an RT curve was added, or the distributions, N, seed or sampling changed. The result stays readable. When a well's deterministic run is out of date, a note says that the **Deterministic** column uses the current parameters while the Summary tab is out of date. Run Uncertainty again to refresh.

**Reproducing a result.** Results are not saved in a session; the configuration is. Open the session, run Uncertainty with the same seed, and the numbers are identical. The Excel export (below) records the seed, N and sampling next to the statistics.

### Export

Choose the **Scope**: **Active well** or, with two or more wells, **All wells**. Use **Download CSV** to save the full results table, **Download Excel** to save a workbook with the results and a summary, or **Download LAS** to save the results as LAS. For **All wells**, the CSV has a `WELL` column, the workbook has a **Summary** sheet with the field total, a **Zones** sheet, and one results sheet per analysed well, and LAS asks for a folder and writes one file per well with its own header. The **Results Preview** title says what it shows, for example **Preview — showing 500 of 4,812 rows (well Alpha)**; the preview always shows the active well, and with **All wells** a note reads, for example, **Export contains 3 wells, 12,340 rows**. **Depth interval** is an explicit choice: **All depths**, or **Selected interval (1000–1019 ft)** using **Top MD** and **Bottom MD**. **Zone** fills these two with the depths of a formation of the active well and chooses the interval. It is off with **All wells**, because a zone has other depths in every well; an interval you set there applies to every well. The choice applies to the preview and to every export (CSV, Excel and LAS, for one well or all wells), and is written in the provenance as **Depth interval**. The Excel **Summary** sheet still describes the whole run. A success banner reports the saved path.

With a Monte Carlo result, the workbook also gets an **Uncertainty** and a **Tornado** sheet (see [Visualization and Export](visualization-and-export.md#uncertainty-in-the-exports-v190)); CSV and LAS are unchanged.

With an LRLC run *(v1.14.0)*, the workbook adds an **LRLC** sheet (the zones, the Rt correction chain and the references) and a CSV export writes three files next to it, `<name>.lrlc_zones.csv`, `<name>.lrlc_steps.csv` and `<name>.lrlc_refs.csv` (see [Visualization and Export](visualization-and-export.md#lrlc-in-the-exports-v1110)).

With saturation-height modelling run, the results (CSV, Excel and LAS) carry `SW_SHF`, `HAFWL` and `SW_SHF_RESID`, plus `SW_PAY` when SHF Sw is used for pay, and the workbook adds an **SHF** sheet (see [Visualization and Export](visualization-and-export.md#saturation-height-in-the-exports-v1100)). Without it, nothing is added.

With rock typing on, the results (CSV, and the well sheets and the combined sheet of the workbook) carry the extra columns `RQI`, `FZI`, `ROCK_TYPE`, `ROCK_TYPE_SOURCE` and `RT_MARGIN`, plus `PERM_RT` and `R35` when those are turned on. The workbook adds a **Rock Types** sheet with one row per well and rock type, an **Unassigned** row per well, and **Field total** rows when the definitions are project-wide. **Export definitions** (shown once definitions are applied) saves the rock-type definitions table to CSV. LAS writes `ROCK_TYPE`, `FZI`, `RQI`, `RT_MARGIN` and `PERM_RT` as numeric curves; the text column `ROCK_TYPE_SOURCE` is left out, like the other text columns. Without rock typing, nothing is added.

With [Conditioning](#conditioning), the results carry `BAD_HOLE_FLAG` and the despiked curves, and the provenance gives the rule, the settings and the depths of the samples that were changed, and the core shift.

A status line above the preview reads **Ready — results current**, or for example **2 wells out of date · 1 latest run failed**. Before exporting wells that are out of date or whose latest run failed, a dialog offers **Run out-of-date wells** (runs them and returns to the Export tab; it does not export), **Export last successful results** (the status is written in the file), or **Cancel**. Failed wells without earlier results are left out and named. Every export records the Petrophyter version, the run time, the status, and the parameter hash: a **Provenance** sheet in Excel, an `~OTHER` section in LAS, and a `<name>.provenance.txt` file next to a CSV. See [Data Formats](data-formats.md#exported-files). Merged data is saved as LAS with **File → Save Merged LAS…**.

## Sessions

A session is a JSON file that stores the project, so you can reopen it later.

- **File → Save Session…** (`Ctrl+S`) writes the project to the current session file, and asks for a file the first time; **File → Save Session As…** (`Ctrl+Shift+S`) always asks. The session holds the project parameters and project zone parameters, and for every well its LAS file paths, curve mapping, analysis scope, well and well-zone parameters, and the paths of its tops and core files. **Save Session** is also on the toolbar.
- **File → Load Session…** (`Ctrl+Shift+O`) replaces the loaded wells with the saved ones: it reads the LAS, tops, and core files again from their saved paths, restores every parameter scope, and re-activates the saved active well. A well whose files are missing is skipped; one banner lists everything that could not be restored. The wells are rebuilt in the background with the progress in the status bar (`Restoring 3 of 10: BKS-03`); **New Project** or another **Load Session…** cancels it.

An asterisk at the start of the window title (`*BKS-01 — Petrophyter`) means there are unsaved changes: loaded or removed wells, tops, core data, merges, parameters, or curve mapping. Running an analysis does not count. Closing the window, loading a session, or starting a new project with unsaved changes asks **Save**, **Discard**, or **Cancel**; **Cancel**, or cancelling the Save's file dialog, keeps everything as it is.

Sessions store paths, not the data or the results. Restored wells need a run: press **Run All Wells** to reproduce the results. A session saved by an older version (format 1.x) holds parameters only; loading it applies them to the project and the active well, and leaves the loaded wells in place. The rock-type definitions and settings are saved with the session, so a loaded session keeps them. So are the Monte Carlo distributions, N, seed and sampling, but not the Monte Carlo result: run **Run → Run Uncertainty…** again and the seed reproduces it.

The format number of a session depends on what the project uses, and the highest one needed is written:

| Format | Written when the project uses |
|---|---|
| 2.1 | none of the features below |
| 2.2 | rock typing |
| 2.3 | a changed Monte Carlo uncertainty setup |
| 2.4 | saturation-height content (the settings, applied fits, Pc data or contacts); Pc files are read again from their saved paths |
| 2.5 | a changed LRLC setting, threshold or auxiliary curve role. The LRLC screening is always on and does not raise the format by itself |
| 2.6 | the laminated-sand, pyrite, Qv, guard, diagnosis or shoulder-bed settings of the LRLC Workbench |
| 2.7 | the variable m/n curves or the radial invasion step |
| 2.8 | the Rt deconvolution or the elastic flag |
| 2.9 | a mapped RT marked as invasion corrected |
| 2.11 | a machine-learning model, or a setting that uses one (there is no format 2.10) |
| 2.12 | a deviation survey, a Monte Carlo setup that uses the porosity points, the GR baselines, the temperature gradient or draws per well, or a mapped RT marked as vertically enhanced |
| 2.13 | a step of [Conditioning](#conditioning): a bad-hole rule, a despiked curve or a core shift |

A newer minor format opened in this version loads with a note that unknown settings were not loaded. See [Session Management](session-management.md) for the complete list of saved parameters.

## Appearance

- **Theme:** choose **View → Theme → Light** or **View → Theme → Dark**. The whole application, including icons, plots, the Parameters window, and dialogs, switches immediately. Petrophyter remembers your choice.
- **Data Browser:** choose **View → Data Browser** (`Ctrl+B`) to hide or show the panel and give the result tabs more room. A check mark indicates that it is visible.
- **Layout:** Petrophyter remembers the window geometry, splitter position and Data Browser visibility between runs. The workspace layout is remembered too (see [The Window menu](#the-window-menu)); the first start opens on **Data QC**.

## Keyboard shortcuts

| Shortcut | Action | Menu path |
|---|---|---|
| `Ctrl+N` | Start a new project | **File → New Project** |
| `Ctrl+O` | Open LAS file(s) | **File → Open LAS File(s)…** |
| `Ctrl+S` | Save session | **File → Save Session…** |
| `Ctrl+Shift+S` | Save session as | **File → Save Session As…** |
| `Ctrl+Shift+O` | Load session | **File → Load Session…** |
| `F5` | Run analysis | **Run → Run Analysis** |
| `Ctrl+Shift+R` | Run all wells | **Run → Run All Wells** |
| `Esc` | Stop the running analysis (only while a run is active) | **Run → Stop analysis** |
| `Ctrl+P` | Open the Parameters window, or go to it | **Parameters → Parameters Window** |
| `Ctrl+B` | Show or hide the Data Browser | **View → Data Browser** |
| `Ctrl+W` | Close the open tool | **Window → Close** |
| `Ctrl+L` | Open the LRLC Workbench on its Screening panel | **Interpretation → LRLC Panels → LRLC Screening…** |

Each tool also has a shortcut, `Ctrl+1` to `Ctrl+9`, `Ctrl+0`, `Ctrl+D` and `Ctrl+E`; see [The Interpretation menu](#the-interpretation-menu).

`F5`, `Ctrl+P`, and `Ctrl+B` work from any window of the application. Other menu items, including **Open Formation Tops…**, **Open Core Data…**, **Save Merged LAS…**, and **Exit**, have no shortcut. The Export tab buttons have no shortcut either.

## Troubleshooting

- **Plot Engine shows Interactive (requires pyqtgraph) and it cannot be selected.** pyqtgraph is missing from the Python environment. Launch Petrophyter with `run_petrophyter.bat`, which uses the `mldl` environment, or install it with `pip install pyqtgraph`. Meanwhile, choose **Classic (matplotlib)** under **Advanced → Plot Engine**.
- **Run Analysis is greyed out.** Load a LAS file first. The action is also disabled while a run is in progress.
- **Run Uncertainty… is greyed out.** Enable at least one distribution on **Parameters → Uncertainty**; hover the action for the reason. It is also disabled while a Monte Carlo run or an analysis run is in progress. If a warning says no well has an RT curve, map an RT curve in **Curve Mapping** and load a well that has one.
- **A well is missing from the Uncertainty tab.** It could not be evaluated (no RT curve, no effective porosity, or the analysis failed). The Diagnostics list on the tab names it and gives the reason; the field row leaves it out.
- **The Uncertainty tab shows Out of date.** A well's parameters, the distributions, N, the seed or the sampling changed since the run. Press **Run → Run Uncertainty…** again.
- **Percentiles not converged at N = …; increase N.** The field P90, P50 or P10 moved by more than 2 % of the P50 between the first and the second half of the realisations. Raise **N** on **Parameters → Uncertainty** (up to 5000) and run again.
- **Saturation-height Sw is blank.** The line above the steps of the Saturation-Height tab names the step that is still open. `SW_SHF` is empty where the sample has no contact (set and apply a free water level for the well or its zone), the fit is missing or not applied (press **Fit**, then **Apply fit**), the permeability or porosity chosen for J is missing, or the contact is TVDSS and no KB is typed. The notes of the run count the samples in each class. Also check that **Compute saturation-height Sw on Run** is on and that the well was run after the last change.
- **Use SHF Sw for pay and HCPV is greyed out.** A fit in use for the well is log-derived. Fit from core Pc data and apply it, or keep the resistivity Sw for pay.
- **Fit is greyed out on the Saturation-Height tab.** No well has Pc data. Load it with **File → Open Pc Data…**.
- **Core Matching is greyed out.** Load core data with **File → Open Core Data…** first.
- **Run All Wells skips a well.** Its results are up to date. Use **Run Analysis** (`F5`) to rerun the active well anyway.
- **In the import dialog, a file well has no match.** The name in the well column does not match the header of any loaded well. Pick the loaded well by hand in the **Match** column, check the spelling or the UWI, or load the well's LAS file first. The **Assign to N wells** button stays disabled while a file well that fits several loaded wells is unresolved; hover it to see why.
- **A file I opened was not merged.** Only files placed in the same group in the Load Summary are merged. Files with different well identities are loaded as separate wells; change the group only if the header names differ but the files belong to the same well.
- **Numbers use a decimal point even though Windows uses a decimal comma.** This is intended. Petrophyter always shows and accepts numbers in English (US) format, with a period as the decimal separator and no thousands separator (for example, `4500.0 ft`), whatever the Windows regional setting.
- **Results look wrong.** Check the curve units, the curve mapping, and the shale parameters, and confirm that the depth unit is correct.

For these and other issues, see [Troubleshooting](troubleshooting.md).
