[Back to README](../README.md)

# Version History

## v2.4.1 (Build 20270101) — Current Release

See the [release notes](releases/v2.4.1.md) for a summary.

Log conditioning: quality steps between loading and the analysis. None is on by default, and a well that uses none of them
gives the same results, and is saved in the same session format, as in v2.4.0.

- **Conditioning** is a new tool (**Interpretation → Conditioning**, `Ctrl+D`) with three pages. The measured curves and the
  core file are never changed; the well keeps the settings, and everything is calculated from them again.
- **Bad hole** flags a sample when the caliper exceeds the bit size by more than 1.5 in, or when the density correction,
  positive or negative, is more than 0.15 g/cc. Each rule can be switched on by itself, with its own limits for a zone. The
  result curve `BAD_HOLE_FLAG` is in the flags track of Log Display, in both plot engines. No bit size is guessed.
- **Leave bad hole out of the statistics** (off by default) keeps the flagged samples out of the shale point, the automatic
  Rw, the Swirr estimates, the permeability estimate from PHIE and the comparison with core. The GR baseline and Rsh use
  every sample, and the flagged samples stay in the results. **Diagnostics → Issues** counts what each estimate left out and
  warns when too few samples were left.
- **Despike** makes a copy of a curve without its spikes, such as `RHOB_DSP`, with a moving median. The analysis uses it only
  when you choose it on **Parameters → Curve Mapping**.
- **Core shift** moves the core to the depths of the log: typed, or dragged on a plot, for the whole core and for intervals.
  It is used after **Apply shift**; Log Display, Diagnostics, Rock Typing and Machine Learning then follow.
- The **LAS Merge Report** lists the depth interval that each file supplied for a curve (**Splices**) and how the files
  differ where they overlap (**Overlaps**). The merge itself does not change.
- Exports hold the flag and the despiked curves, and the provenance gives the rule, the settings and the core shift.
- **Bit size** is now also used by the caliper rule. Without that rule it changes no result, as before.
- A session with conditioning is written as format 2.13; an older version opens it and ignores the conditioning.

## v2.4.0 (Build 20270101)

See the [release notes](releases/v2.4.0.md) for a summary. The installer also holds the changes of v2.3.5.

Templates for the log. No calculation and no session format changes, and Standard Evaluation looks as before.

- **Template** in Log Display chooses the tracks of the log, in both plot engines: **Standard Evaluation** (the log as it was),
  **Raw Triple-Combo** and **CPI Interpretation Summary**. Each template remembers its own hidden tracks and curves, and the
  depths on the screen stay when you change it.
- **Raw Triple-Combo** shows the loaded curves, also before a run: gamma ray with caliper and bit size, resistivity, and
  neutron-density. Fills mark **Washout**, **Crossover** and **Shale**. **Zone** and **Show Formation Tops** work there
  before a run too, and an empty log offers it with a link.
- **CPI Interpretation Summary** adds a **Bulk Volume** track: hydrocarbon, free water, bound water, matrix and shale/clay,
  which add up to 1. Where Vsh and PHIE exceed 1 together, Vsh is cut in the picture only and the header counts the samples.
- **Track Editor** (the button beside **Template**) makes templates of your own in a window beside the log: add, remove and
  move tracks; set their title and width; choose curves with their scale, unit, colour and line; and shade between two
  curves. A change shows in the log at once. Your templates stay on this computer; **Import…** and **Export…** share them as
  JSON files.
- **Bit size** on **Parameters → Curve Mapping**, for each well: read from a bit-size curve or the header of the LAS file, or
  entered by hand. It is used for the washout fill only and makes no result out of date.
- The session keeps the template in use and the bit size. Older versions ignore both.

## v2.3.5 (Build 20270101)

In the source code only: there is no installer for this version. Its changes are in the installer of v2.4.0.

Fixes in Log Display, the docked Parameters window, Export and the tools in steps. No calculation and no session format
changes.

Log Display:

- **Zone shading**, **HCPV Show**, the HCPV mode and a change of plot engine keep the depths on the screen; they went back
  to the whole well.
- The shaded interval on the depth track is the interval of the crossplots from the start; it could keep the depths of the
  last well. Dragging one of its edges, or typing in the crossplot boxes, no longer changes **Top Depth**, **Bottom Depth**,
  **Zone** and **Vertical scale**. It turns **Sync with Log Depth** off, so moving the log does not replace the interval.
- **Zone shading** uses the formation tops the well has now; after new tops it showed the zones of the last run.
- The Classic engine draws only the tops within the depths it shows; one outside them stretched the depth axis. With
  **HCPV Show** off it leaves the track out, like the Interactive engine.

Parameters, Export and the steps of the tools:

- **Parameters window**: docked, the zone goes on a row under the scope, and a long well name is shortened instead of
  cutting the row off. On the **Zones** page the zone names stay in view while the values scroll; on the **Uncertainty**
  page the tooltip of each field names its parameter.
- **Export**: **Zone** is for the active well only. With **All wells** it cut every well at the depths the zone has in the
  active well. Going back to **All depths** also clears the zone in the list.
- **Machine Learning**: step 4 is done only after a run that used a model.
- **Rock Typing** and **Machine Learning** follow core data imported for wells that are not active, and
  **Saturation-Height** follows new formation tops.
- **Rock Typing**, **Saturation-Height** and **Machine Learning** open on their next step again after **New Project** or
  a loaded session.

Window:

- With every tool closed, the workspace offers **Open a Tool**.
- The Data Browser shows the **Pc data** of a well; a double-click opens them in Saturation-Height.
- The view buttons and **Layouts** stay on the toolbar of a small window with several wells. The reason beside the Run
  buttons is shortened there, with the whole text in its tooltip.

## v2.3.4 (Build 20270101)

See the [release notes](releases/v2.3.4.md) for a summary.

Moving along the well in Log Display, and five fixes there. No calculation and no session format changes.

- **Depth scroll bar** beside the Interactive log: it shows which part of the well is in view, and moves it.
- **The mouse wheel moves along the well** at the same scale; `Ctrl`+wheel zooms. `Up`, `Down`, `Page Up`, `Page Down`,
  `Home` and `End` move the log too. The wheel used to zoom, which lost a scale such as 1:200.
- **Vertical scale** holds while the log is moved and when the window changes size.
- The view stops at the ends of the well; the curves can no longer be dragged or zoomed out of sight.
- The log takes the height of the tab, so the values under it and **Reset View** are in view on a small screen.
- On the depth track, a drag moves the log. The interval for the crossplots is set by its two edges.

Fixed:

- The Classic engine drew the log upside down, the deepest sample at the top, when it had an even number of tracks
  (six without rock types or other extra tracks).
- **Core Points** are also drawn by the Classic engine; they were left out when the engine was changed.
- The mouse no longer changes the horizontal scale of a track in the Interactive log.
- The Interactive log flickered while the pointer moved: the values under it took one line more or less and resized the
  log. They now have a fixed height.
- A new project kept the values of the last well under the empty log.

## v2.3.3 (Build 20270101)

See the [release notes](releases/v2.3.3.md) for a summary.

Parameters, plots and results side by side on one screen, and two more tools that show the order of their work. No
calculation and no session format changes.

- **Parameters window**: it now stands beside the workspace, so a log or a crossplot stays in view while a value is
  changed. Drag it out, or use **View → Dock Parameters Window**, to have it as a window of its own, for example on a
  second screen. Its place and size are remembered. Where it is narrow, a list box replaces the list of pages.
- **Layouts**, on the toolbar and in the **Window** menu: **QC and Prep**, **Standard Evaluation**, **Calibration and
  Diagnostics** and **Specialized Study** open the tools of that work side by side. The tools they close keep what they
  show.
- Two toolbar buttons switch between tabs and windows.
- Windows placed by a layout or by **Tile** follow the size of the workspace until you move one.
- **Rock Typing** and **Machine Learning** are in four numbered steps, with a line that says what to do next, like
  Saturation-Height and the LRLC Workbench.
- The **Colour** column of the rock type definitions was empty; it shows the colour of each rock type.

## v2.3.2 (Build 20261231)

In the source code only: there is no installer for this version. The installer of v2.3.3 has these changes.

The Interactive log of Log Display looks and works more like a printed well log. No calculation and no session
format changes.

- **Track headers**: the name, unit, line and scale of each curve stand above its track instead of in a legend over
  the curves. The scale values follow a horizontal zoom.
- **One depth track** at the left replaces the depth values that every track repeated. The draggable depth interval
  is on it.
- **Core Points**: core porosity and permeability on the porosity and permeability tracks, and in the readout with
  their difference from the log.
- **Tracks & Curves**: hide and show any track or curve; the other tracks take the room, also that of the HCPV track
  when its **Show** is off.
- A log shown whole reads **All depths** and **Fit well**; it could read **Custom**.
- In **Fraction Only**, the scale under the HCPV track gives the real values (0 to 0.5) in the Interactive engine.

## v2.3.1 (Build 20261231)

See the [release notes](releases/v2.3.1.md) for a summary.

Shorter ways through the daily work. No calculation and no session format changes.

- **Parameters window**: the pages follow the order of the calculation, and **Run Analysis** is in the footer.
- **Status bar**: click the QC score, the out-of-date label or the new number of errors and warnings to open Data QC, run
  the analysis or open Diagnostics on its Issues page.
- **After a run without warnings** the note offers **Open Log Display** while you are on Data QC.
- **Data Browser**: a double-click on a result opens Log Display, on a formation shows its depths there, and on
  loaded core opens the Core page of Diagnostics.
- **Zone** and **Vertical scale** (Fit well, 1:200, 1:500, 1:1000) in Log Display; **Zone** also in Petrophysics
  and Export.
- **One entry for each kind of data**: the three **(Multi-Well)…** entries of the File menu are gone. **Open
  Formation Tops…**, **Open Core Data…** and **Open Pc Data…** open the same import dialog when the file has a
  well column. The arrow of **Open LAS File(s)…** in the toolbar lists all of them.
- **Open a tool** with the **+** button at the end of the tabs.
- **Drop** a session or a table on the window, besides LAS files.
- One test of the log legends no longer depends on how busy the computer is.

## v2.3.0 (Build 20261231)

See the [release notes](releases/v2.3.0.md) for a summary.

- **Deviation survey** (**File → Open Deviation Survey…** and **Deviation Survey of Active Well…**): the TVD
  of a deviated well is computed from its survey by minimum curvature, with an optional tie-in, for one well
  or a file with several. Formation temperature and the height above the free water level then use it. A
  mapped TVD curve still comes first.
- **`TVD_CALC`** in the results, the exports and both log displays when a survey is used.
- **Wider Monte Carlo**: the matrix, fluid and shale densities, the shale neutron, the NPHI matrix, the GR
  baselines and the temperature gradient can have a distribution. Vsh and porosity are then calculated again in
  every realisation. All are off and empty until you set them; **Suggested ranges** fills them.
- **Faster Monte Carlo** with Simandoux and a varied `n`: about 13 s instead of 24 s for ten wells of 10,000
  samples and 300 realisations, with the same numbers. All sixteen parameters take about 24 s.
- **Draws between wells**: **Shared** (as before), **Independent** or **Correlated**, with a **Per well** mark for
  each parameter. Rw is shared unless you mark it.
- **Session format 2.12**, only for projects with a deviation survey, the new mark below or the wider Monte
  Carlo setup.
- **Array induction curves and Deconvolution**: the run warns when Deconvolution is applied to a deep curve
  that looks already vertically enhanced (array or high-resolution induction). A new check, **The deep curve
  is already vertically enhanced**, makes the shoulder-bed guard drop the step in every zone.
- **Fit of the saturation exponent `n`** on the variable m and n page, to core water saturation or to a
  saturation-height Sw fitted on core capillary pressure. The core import reads a water saturation column.
- **Fix Rw** on the fit of `m`: keeps an automatic Rw at its present value, so a new `m` does not move it.
- **Keep typical values** is the new name of the **Confirm** button at the fluid defaults.
- **References**: 17 more entries were checked against their primary records and completed. Only Simandoux
  (1963) is still marked to verify. One entry that nothing cited and that could not be found was removed.
- Tests of the Sw exponents allow the last-digit differences between builds of numpy.

**Calculation changes.** Only wells with a deviation survey in use change: their formation temperature,
saturation-height Sw and what depends on them are on TVD instead of measured depth. The new mark and a fitted
`n` change results only where you set or apply them. Every other well keeps its results, and a Monte Carlo setup
without the new parameters and with shared draws keeps its numbers for the same seed.

## v2.2.0 (Build 20261226)

See the [release notes](releases/v2.2.0.md) for a summary. The calculations are those of v2.1.0, with one
change to when the free water level can be estimated.

- **Notes as a card**: the notification banner is a small card at the bottom of the Data Browser instead of
  a strip above the workspace, so the tools do not move when a note comes or goes. A success card leaves by
  itself after ten seconds; a warning stays until it is closed.
- **Parameters window** opens on its first page, **Analysis Scope**, every time, and every page opens at
  its top.
- **Cutoffs page**: a number box beside each slider, the distribution of the active well's Vsh, PHIE and Sw
  with the cutoff drawn on it, the share of the samples that pass, and the gross sand, net reservoir and net
  pay thickness the cutoffs on screen would give (a preview from the last run).
- **Gas correction** is set on the **Porosity Method** page; the Corrections group of the Parameters menu is
  gone.
- **Crossplots** of the Log Display are open from the start, with no tick box; a click on the title folds
  the section.
- **Saturation-Height in four steps**: Data and fluids, Fit curves, Contacts, Run and check, each with its
  own plot and table, a status dot, and one line that says what to do next.
- **Diagnostics as tabs**: Issues, Shale, Porosity, Saturation, Permeability, Net pay and Core,
  each a page of its own with a status dot. The Core page stays when the well has no core data and says how
  to load it.
- **Machine Learning** has its own icon (a robot); it shared the sigma of the Results node.
- **LRLC Workbench in four steps**: Screening, Diagnosis, Remediation and Validation are numbered, each
  with a status dot, under one line that says what to do next. **Diagnose the cause of each zone on Run**
  is on the Diagnosis panel (the cause table used to stay empty until a box on a Remediation page was
  ticked); ticking it writes the proposed Thomas-Stieber end-points for wells that have none. The remedy
  of a zone is shown above its evidence, and the header names the well by its name.
- **LRLC Screening** shows the candidates table first and at full width, with the settings under it.
- **Thomas-Stieber crossplot** is drawn for all zones too (it used to ask for a zone first); a click on a
  row of the end-point table selects the zone, and **Apply end-points** stores the proposal without
  leaving the page.
- **Sw before and after** (LRLC Validation) is taller, fills the gap between the two curves, adds a track
  with the change of Sw, and opens on the interval the corrections changed.
- **New application icon**: a teal hexagon with the letter P, on the window, the taskbar, the About dialog,
  the program file and the installer.

Fixes:

- **LRLC Remediation**: a change still waiting to be written goes to the well and zone it was made in when
  another well or zone is selected at once, and it counts as unsaved for Exit, New Project, Open Session and
  Run Uncertainty. A value that breaks a rule no longer holds back the valid changes on other pages, and a
  value put back to what is stored leaves nothing waiting.
- **Opening a session**: the temperature-correction settings, the primary permeability and the analysis mode
  of the session are kept (a session from v1.x, or one without wells, took the values on screen instead).
- **Closing the application** waits, up to 15 s, for every background task that is still running. A Rock
  Typing or Saturation-Height fit that ends after **New Project** is dropped.
- **Dropping a LAS file** is refused while an analysis, a Monte Carlo run or a model training is running.
- **Reset View** of the Interactive log returns every track to its own scale and to the full depth range.
- **Property Distributions** (Petrophysics) folds to its title and opens at its full height again.
- **Export**: with **All wells**, the downloads stay available when the active well has no results. A line
  under the buttons says why they are disabled, and the empty preview table is not shown.
- **Theme change**: the QC plot of a well that was removed does not come back; in Diagnostics the axes of
  the Sw histogram and the two core depth plots, the 1:1 lines and the page dots follow the theme; the
  reference links of the LRLC Methods panel follow it too.
- **Help → User Guide** in a packaged build: the build now holds the guide, the pages it links to and their
  images, and a guide that cannot be found or opened is said in a note.
- **Workspace**: a session without saved window places no longer takes those of the session before it;
  opening a tool in sub-window view adds its window and leaves the others as they are (their scroll
  position is kept); tools opened in tabbed view get a place of their own when the view changes to
  sub-windows; a minimised tool is redrawn when it is restored; a v2.0.0 session no longer opens Data QC;
  the **Window** menu lists no tools while the start page is shown.
- **Data Browser**: a right-click on an entry under another well makes that well active first, so the
  action applies to the well that was clicked; a double-click on a well that is not active works.
- **Open Formation Tops / Core Data / Capillary Pressure** say that a well is needed before the file
  dialog opens, not after a file was chosen.
- **Notes**: the buttons of a card go one under the other when they do not fit; **Earlier (n)** shows an
  old message without adding it again, and is emptied by New Project and by opening a session.
- **Run Analysis** on the toolbar: the icon is drawn in the colour of the button's text.
- **Issue links**: the pyrite, clay (Qv) and invasion notes of the LRLC corrections open their
  Remediation page. **Rt deconvolution** names Parameters > Curve Mapping for a missing RT, with a link.
- **Reasons**: **Set here / Inherit** in LRLC Screening and in the elastic settings, and step 3 of
  Saturation-Height without a well, say what is missing and link to it.
- **Fold sections**: nothing inside a folded section can be reached with the keyboard; the count of
  changed values in a fold title is right after every change, and Machine Learning **Advanced** has one.
- **Rendering**: **GPU** draws in software when the OpenGL found cannot be used (OpenGL ES, or older than
  2.0), and the status bar says when `PETROPHYTER_RENDERING` sets the choice.
- **Interactive log**: the Rt curves of the LRLC corrections, the saturation-height residual, the flags and
  the zone bands follow a theme change; the flags and the residual are thinned for long wells like the
  other curves; the depth range is framed when the first track has no curve.
- **Small windows**: the control bar of Log Display and the buttons of Machine Learning take two rows; the
  Pickett and Buckles panels and the Remediation pages scroll when they do not fit.
- **Theme change**, further: fold marks, the Definitions button of Export, the value labels of the Summary
  bar chart, the right axis of the Uncertainty plot and the text of an empty LRLC plot.
- **Diagnostics**: the Saturation page shows a green dot when nothing warns, and the permeability
  crossplot is emptied for a well without Timur permeability.
- **Start page**: the titles follow the type sizes of the application.
- **Pickett**, fit **Rw only (m fixed)**: **Apply m** is disabled and says why, and the other button reads
  **Apply Rw** and writes only Rw. It used to write the `m` that was not fitted as a Pickett result.
- **Disabled link and plain buttons** look disabled (a recent file that is not found on the start page,
  for example).
- **Saturation-Height**: the line under **Compute saturation-height Sw on Run** points to step 3 for the
  free water level.
- **Method texts** write the density unit as g/cc, as the rest of the application does.
- **Interactive log, narrow tracks**: the scale labels above a track no longer run into each other (every
  second or third value is labelled; the tick marks and grid lines all stay), and a legend label that
  does not fit its track is shortened, first without the unit and then with an ellipsis. Its tooltip gives
  the whole name, and the whole label comes back when the track is wide enough.
- **Data Browser**: **LAS files** has no green dot for a well that has no file.
- **Remove Well** waits while files load, a session is restored, or an analysis, Monte Carlo or
  machine-learning task runs; a note says what to wait for.
- **Notes**: an "&" in a note's button or in the **Earlier** list is shown as typed; the list of earlier
  notes is emptied when the last well is removed.
- **Open Formation Tops** and **Open Core Data** close the file before any message or the multi-well
  import opens.
- **Rendering**: with `PETROPHYTER_RENDERING` set, a choice in **View → Rendering** no longer makes the
  log view try the GPU again after it had fallen back to software.
- **Log Display**: legends drawn while the Interactive log was hidden are fitted when it is shown; the
  Classic log takes the new theme's zone colours at once.
- **LRLC**: New Project forgets the end-point note and the link back to the method; a thin-bed proposal
  that is still waiting or arrives after the well, zone or project changed is dropped.
- **Saturation-Height**: dropping a fit gives the **Fit** and **Cancel** buttons back their state.
- **Documentation**: the design notes and the user guide no longer describe the Apply and Discard buttons
  of LRLC Remediation, the Merge dialog, foldable Diagnostics sections or the old model status words; the
  icon table lists all 54 icons.
- **Estimate FWL** works after any run of the well. It used to need a run with saturation height on, which
  itself needs a contact. The estimate after such a run is unchanged.
- **Fix**: in the tabbed view, the tool that takes over a closed tab fills the workspace.

## v2.1.0 (Build 20261225)

See the [release notes](releases/v2.1.0.md) for details. The interface is reworked; the calculations are
those of v2.0.0, with **one setting changed**: the LRLC screening is part of every run.

- **Workspace of tool windows**: the tools are opened from the **Interpretation** menu (Export from
  **File**), shown one at a time in tabs or side by side as windows (**Window → Sub-window View**, **Tile**,
  **Cascade**), closed and opened again; the layout is remembered and saved in the session.
- **Menu bar in the order of the work**: File, Parameters, Run, Interpretation, View, Window, Help.
- **Start page** with the recent files while no well is loaded; LAS files can be dropped on the window.
- **Draggable divider** between the Data Browser and the workspace.
- **Rendering**: the Interactive log view draws with the GPU where one answers and in software otherwise
  (**View → Rendering**); long wells are drawn with fewer points. `--rendering-probe` reports the choice.
- **Reasons and links**: a disabled action says why beside the button, with a link to where the missing
  thing is loaded or set; **Go to** on a run issue leads to the place that settles it.
- **One vocabulary**: **Apply** for every write to the project, **Out of date** for every stale result.
- **Fewer message boxes**: prerequisite notes go to the banner, which keeps its last ten messages.
- **LRLC Remediation** writes each change as it is made.
- **LRLC screening always on**: every run adds `BVW`, `WATER_FREE_FLAG`, `LRLC_SCORE` and `LRLC_FLAG`; no
  other result changes. Wells of a session saved with LRLC off show as out of date once.
- **Denser forms**: the primary action of each tool is in view at the smallest size of its window; seldom
  used settings and report sections fold; one look for section titles and tables; one spelling of each unit
  (`ohm.m`, `µs/ft`, `°F`).
- **Minimum window size** 1100 x 700 (was 1400 x 900).

## v2.0.0 (Build 20261225)

See the [release notes](releases/v2.0.0.md) for details. Machine learning arrives as three optional tools.
A project that uses none of them calculates as in v1.15.0, with **two run messages changed** (two counts
that depended on rounding, below).

- **Machine Learning tab** (also **Specialized → Machine Learning…**): train, register, apply, retrain and
  discard models. Needs scikit-learn, which the installer now includes.
- **Log imputation**: NPHI, RHOB, DT, GR and RT predicted from the other curves. A filled curve can replace
  the measured one in the analysis, per well. A filled GR or RT, and a model with VSH or PHIE as a
  feature, state their risk beside the switch, on the card and in every run that uses them.
- **Permeability**: `PERM_ML` trained on core permeability; **ML** is a new choice of **Primary
  permeability** and `PERM_ML` a permeability source of the saturation-height tool.
- **Rock types**: a classifier trained on core rock types can propagate them in place of the log cutoffs.
  Core labels still take precedence.
- **Interpreted properties**: a model can learn the VSH, PHIE, PHIT or SW of wells already run and
  predict it from the logs (`VSH_ML`, `PHIE_ML`, `PHIT_ML`, `SW_ML`), for display, QC and export.
- **Validation by well**: a model is scored on wells it was not trained on, by the method chosen before
  training (each well in turn, a blind test on chosen test wells, or depth blocks of one well); the model card shows the score
  per well, a baseline and every warning, with predicted-vs-observed and residual-vs-depth plots of the
  held-out samples, and feature importance on request.
- **Core crossplots** on the Diagnostics tab mark the plugs whose log sample rests on a modelled input
  (hollow markers); those plugs stay out of the statistics.
- **Samples that rest on a model** carry `ML_INPUT_FLAG`. Shale point, automatic Rw, Swirr and the fits
  leave them out; the gas flag, pyrite volume, elastic flag and the porosity criteria of the
  low-resistivity screening are not evaluated there. The summary states their share of net pay.
- **Synthetic marking**: dashed curves labelled (ML) in both log views, `SYNTHETIC` in LAS descriptions,
  provenance lines, an **ML Models** sheet and CSV sidecar, **Include ML columns** in the Export tab.
- **Session format 2.11**, only for projects that use a model. Model descriptions are saved, trained models
  are not; after loading they show **Needs retraining**. An older version opens such a session without
  the models, so its results differ where a model fed the analysis.
- **Uncertainty**: model outputs are held fixed in every realisation and listed as not varied.
- **Pyrite volume**: volumes below zero by less than 1e-9 are still set to zero but no longer counted, so
  the message no longer differs between computers. The same for the "limited to the measured Sw" count
  of the hierarchical Swirr, which no longer counts ties. Result columns are unchanged.

## v1.15.0 (Build 20261115)

See the [release notes](releases/v1.15.0.md) for details. A clean-up release: the run now warns where a
number could be wrong. **Two calculations change**: the laminated-zone check of the shoulder-bed guard
(only wells with Thomas-Stieber end-points applied) and the Doll response of the deconvolution (the Gaussian
default is unchanged). Everything else adds messages and text.

- **Warnings**: a deviated well without TVD (deviation header entries and inclination curves are now read,
  threshold 5 degrees); saturation-height pay with `PERM_WR`, `PERM_TIMUR` or log-typed `PERM_RT`; built-in
  fluid densities and interfacial tension not yet confirmed (Confirm is saved with the session); beds
  thinner than the response width in the deconvolution; core and Pc porosity read as fractions with
  values above 1.
- **Laminated-zone check**: shale beds at least one response width thick are left out (with 3 ft on either
  side), and a zone with less than a tenth of its thickness left is not classed laminated, so a resolved
  sand-shale sequence no longer blocks the deconvolution. The guard line says what was left out.
- **Doll response** is the closed form of the two-coil geometric factor, checked against its numerical
  integral.
- **RT invasion-corrected mark** on the Overview page: the radial invasion step is then left out with the
  guard on, warned with it off. **Session format 2.9** only for sessions that set it.
- Export: **Fluid density** and **Sigma cos** columns on the saturation-height sheet; the summary carries
  the interfacial tension used.
- Limits stated at the laminated, shale PEF, Diagnosis and Shell controls; fuller Uncertainty texts
  (everything not varied, one draw for all wells, the tornado title).
- Session file name in the window title; the multi-well import dialog fits the screen.
- A one-zone deconvolution proposal shows that zone's own bed count and messages.
- Documents brought up to date.

## v1.14.0 (Build 20261115)

See the [release notes](releases/v1.14.0.md) for details. Both new features are optional: **results do not
change** unless you add the deconvolution step to a zone or switch the elastic flag on. Wells with LRLC on
show as out of date once after the upgrade; a rerun gives the same numbers.

- **Rt deconvolution (thin beds)**: the `decon` step is the first of the Rt chain and writes `RT_DECON`.
  Reference curve, tool presets and response width, **Propose** with editable bed boundaries,
  **Use proposal**, and a line showing the median Rt increase at 0.8, 1 and 1.25 times the response width.
  The widths are generic, the result depends on them, and beds thinner than the response width are only
  partly recovered. The Doll response is offered but its formula is not yet checked against the paper.
  The misfit warning is automatic (twice the relative noise) unless you set a value.
- **Elastic flag** on Screening from `AI` and `Vp/Vs` (needs a shear slowness curve, `DTS`): writes `AI`,
  `VPVS` and `ELASTIC_FLAG`, adds one point to `LRLC_SCORE`, and never changes Sw, pay, HCPV or
  `LRLC_FLAG`. The thresholds are starting values to calibrate on wells with known fluids.
- **Advanced settings** of the deconvolution page and of the elastic section are collapsed sections that
  open by themselves when a value differs from its default.
- **Pickett iso-Sw curves** from the variable m model for a single zone in curve mode.
- **LRLC report in the exports**: an `LRLC` sheet in Excel and three CSV files next to a CSV
  (`.lrlc_zones.csv`, `.lrlc_steps.csv`, `.lrlc_refs.csv`).
- **Screening method strips** are one line, like those of the Remediation pages.
- **Specialized → Rt Corrections → Rt Deconvolution…**; `RT_DECON` on the resistivity track and
  `ELASTIC_FLAG` on the flags track of both log displays; LAS units and descriptions for the new columns.
- **Session format 2.8** when the new features are used; v1.13.0 opens it with a notice and without the new
  settings (deconvolution is then skipped with a note).
- References: Guo et al. (2023) confirmed; details of Coll et al. (1993) and Tolioe et al. (2016) filled in.

## v1.13.0 (Build 20261113)

See the [release notes](releases/v1.13.0.md) for details. **Results do not change** unless you switch
Variable m/n to curve mode or add the invasion step, and sessions that use neither are saved as before.

- **Variable m and n**: `M_VAR` and `N_VAR` per sample from a formula in porosity and Vsh, the Shell formula
  for carbonates, or n from Vsh, read by every Sw model and by the Rt cutoff; values are clipped and counted.
- **Variable-m fit** to the Pickett wet points (robust, with standard errors); **Use fit** fills the form,
  written on Apply.
- **Radial invasion correction**: the `invasion` Rt step fits a step profile to deep, medium and shallow
  resistivity and writes `RT_INV`, `RXO_INV` and `DI_INV`, with generic tool presets, non-unique and bound
  detection, and Rmf at formation temperature (Arps).
- **Mud filtrate from the LAS header** (Rmf and its temperature) as a proposal; formation temperature for
  the invasion step.
- The Rt cutoff now uses exactly the per-sample inputs of the primary Sw (sand basis, estimated Qv,
  variable exponents).
- **Methods panel** in the LRLC Workbench with typeset equations, symbol tables, assumptions, limits and
  references; the Method & Reference boxes are now compact strips linking to it, with a way back.
- **Remediation panel** as a list of corrections with one settings page each: the step switch on its page,
  one Apply for every change, one zone selector, tuning values under Advanced, one-line method strips.
- **Workbench Remediation sections** Variable m/n and Radial invasion with plots; **Specialized** menu
  entries; `RT_INV` and `RXO_INV` on the resistivity track.
- **Monte Carlo** varies m and n as whole-curve offsets in curve mode; the invasion step is held fixed.
- LAS descriptions and provenance lines for the new curves; **session format 2.7** when the new features are
  used.

## v1.12.0 (Build 20261105)

See the [release notes](releases/v1.12.0.md) for details. The new corrections are optional: **results do
not change** until you switch one on, and sessions that do not use them are saved as before.

- **Thomas-Stieber** laminar/dispersed shale split (`VLAM`, `VDISP`, `PHI_SAND`, `TS_CLASS`) with
  end-point proposals per zone.
- **Laminated-sand Rt (Hagiwara)**: the `laminated` Rt step writes `RT_SAND`; Sw can read the sand-lamina
  porosity and dispersed shale (sand basis).
- **Pyrite**: `VPYR` from RHOB and PEF or a manual value; the `pyrite` Rt step writes `RT_PYR`.
- **Qv from shale CEC** (`QV_EST`) for Waxman-Smits, with a shale CEC calibrated on core CEC; core data
  accept an optional CEC column.
- **Shoulder-bed guard** for laminated zones (Specialized menu toggle) and **Specialized → Rt Corrections**.
- **Workbench Diagnosis, Remediation and Validation panels**: probable cause per zone with evidence and
  remedy, Thomas-Stieber crossplot, PEF-RHOB plot, Apply by scope, pay before and after the corrections.
- **Baseline** `SW_BASE` and `NET_PAY_BASE_FLAG`; baseline zone columns in Summary and Excel.
- Log display of `VLAM`, `SW_BASE`, `RT_SAND` and `RT_PYR`; Monte Carlo recomputes the laminated-sand Rt
  with Rsh; LAS descriptions and an "LRLC inputs" provenance line.
- New application icon.
- **Session format 2.6** when the new features are used; it opens in v1.11.0 without them.

## v1.11.0 (Build 20261105)

See the [release notes](releases/v1.11.0.md) for details. LRLC analysis is optional: **results do not
change** until you enable it, and sessions that do not use it are saved as before.

- **Specialized menu** (after Analysis) with **LRLC Workbench…** (`Ctrl+L`) and **Saturation Tools**
  (**Rt Cutoff Overlay…**, **Saturation-Height (Rt-independent Sw)…**).
- **LRLC Workbench tab** (after Saturation-Height) with Screening, Diagnosis, Remediation and Validation
  panels. Settings at project, project-zone, well and well-zone level with the source of each value shown;
  auxiliary curve roles (RM, RS, RXO, PEF, DTS, high-resolution) auto-detected or assigned.
- **Screening.** Six criteria per sample (low Rt, hydrocarbon indication, porosity, shale volume, Rt/Rsh
  contrast, high conventional Sw) give `LRLC_SCORE` and `LRLC_FLAG`; a candidate table per zone with the
  thickness not counted as pay. Vsh, porosity and Sw reuse the zone's pay cutoffs.
- **Rt cutoff.** `RT_CUT`, the Rt at which the selected Sw model returns the target Sw, per sample and as
  one value per zone; drawn dashed on the resistivity track.
- **Bulk volume water.** `BVW` and `WATER_FREE_FLAG` (net reservoir with Sw at or near Swirr), and a
  Buckles plot with constant-BVW lines.
- **Pickett plot** with an automatic wet-point selection, Add box / Remove box, a robust fit of m and
  a·Rw, and **Apply m** / **Apply m and Rw** to the active well or zone. Nothing is recomputed until you run.
- **Help → Scientific References…** lists the sources of every method, with **Export BibTeX…**; each
  tool has a Method & Reference box.
- **Data Browser.** **Analyze as LRLC candidate** on a formation top opens the Workbench on that zone.
- **Log display.** RT and `RT_CUT` on a resistivity track (added to the classic log when LRLC results
  exist) and shaded LRLC and water-free flags, in both log engines. LAS exports describe the LRLC curves
  and carry an Rt corrections provenance line.
- **Session format 2.5** when LRLC analysis is used; it opens in v1.10.0 and older without the LRLC
  settings, with the same Sw and pay. Opening a session from a newer minor version now says that unknown
  settings were not loaded.
- 2180 tests.

## v1.10.0 (Build 20261021)

See the [release notes](releases/v1.10.0.md) for details. Saturation-height modelling is optional: **results
do not change** until you enable it, and sessions that do not use it are saved as before.

- **Open Pc Data…** and **Open Pc Data (Multi-Well)…** (File menu). Capillary pressure curves with the
  Pc unit and fluid system asked for when the file lacks them; porosity and permeability completed from
  the core data; excluded rows counted by reason. Loading changes no result.
- **Saturation-Height tab** (after Rock Typing). Confirmable fluid densities and interfacial tensions; power
  law or Brooks-Corey J-function fits per rock type (one fit for all samples when rock typing is off or
  fitted per zone) with plots, a fits table and **Apply fit**; **Fit from logs** as a cross-check only.
- **Contacts per well and zone.** Free water level (not the OWC), fluid and optional water density per
  zone, TVD or TVDSS with a typed KB; **Estimate FWL** then **Accept**.
- **Compute saturation-height Sw on Run** adds `SW_SHF`, `HAFWL` and `SW_SHF_RESID`; a misfit table
  (bias, RMSE, MAE, R2) for the well, each zone and each rock type.
- **Use SHF Sw for pay and HCPV** (core Pc fits only) reads `SW_PAY` for pay, N/G, average Sw and HCPV.
  Monte Carlo holds the saturation-height Sw fixed where it is used for pay.
- **Log display.** **Sw SHF** (dashed) and **Sw SHF (pay)** (dotted) on the Sw track, a **Sw − Sw SHF**
  residual track, and the height above the free water level in the interactive readout.
- **SHF** sheet in the Excel workbook; the new columns in CSV, Excel and LAS.
- **Session format 2.4** when the project holds saturation-height content; it opens in v1.9.x and older
  without that data. An uncertainty setup with every distribution switched off is now saved with the session.
- The uncertainty setup page names the saturation-height Sw as not varied when it is used for pay.
- Fixed: the export banner read "Exported to Exported to …".
- 1910 tests.

## v1.9.0 (Build 20261021)

See the [release notes](releases/v1.9.0.md) for details. Uncertainty analysis is optional: **results do
not change** until you enable a distribution, and sessions that do not use it are saved as before.

- **Uncertainty tab** (after Summary). Monte Carlo P90, P50 and P10 of HCPV net pay, HCPV net
  reservoir, net pay and the pay averages for the field, each well and each zone; histogram with an
  exceedance curve; tornado for HCPV net pay and net pay with signed inputs and rank correlations;
  clipped draws, zero-pay probability, excluded wells and a convergence warning; an out-of-date chip.
- **Parameters → Uncertainty.** Triangular, normal or uniform distributions for a, m, n, Rw, Rsh and
  the cutoffs, as relative or additive offsets of every well's and zone's resolved value; Suggested
  ranges; N (default 300), seed, Latin hypercube or random sampling; a rank correlation between m
  and n; the auto-Rw quality of the last run.
- **Analysis → Run Uncertainty… / Stop Monte Carlo.** Runs in the background with progress; needs an
  enabled distribution and a well with RT; cancelled by New Project and Load Session; quitting asks.
- **Uncertainty** and **Tornado** sheets in the Excel workbook when a result exists.
- **Session format 2.3** when a distribution is enabled; the result itself is not saved.
- Simandoux with n other than 2 is solved for all samples at once: identical results, about 30 times
  faster.
- 1704 tests.

## v1.8.0 (Build 20261013)

See the [release notes](releases/v1.8.0.md) for details. Rock typing is optional: **results do not change**
until you turn it on, and sessions that do not use it are still saved as format 2.1.

- **Rock Typing tab.** RQI and FZI from core porosity and permeability, every excluded core row counted
  by reason; rock types fitted on log10 FZI (pooled over the project, or per well or per zone) with a
  suggested count; **Fit** runs in the background, **Apply to project** writes the definitions; FZI,
  Phi-K, RQI-phiz (with a diagnostic free-slope fit per type), Winland R35 and Lorenz/SMLP plots; editable definitions; a banner when the core
  changed since the fit.
- **Rock types in the run.** `RQI`, `FZI`, `ROCK_TYPE`, `ROCK_TYPE_SOURCE`, `RT_MARGIN`, optional
  `PERM_RT` and `R35`; core labels win within the core matching distance; near-boundary,
  outside-range and core-versus-log agreement counted.
- **Primary permeability** (Timur, Wyllie-Rose or Rock type, project or well) feeds `FLOW_UNIT` and the
  quality flags.
- **Pay and HCPV per rock type** in the Summary and a **Rock Types** sheet in the Excel export; field
  totals only for project-wide definitions. **Export definitions** writes the definitions to CSV.
- **Rock Type log track** when the results hold rock types.
- **Session format 2.2** when rock typing is used; a session from a newer Petrophyter is refused with a
  message instead of being misread.
- The Rock Typing tab says what to do after enabling rock types and where they appear; it stays
  responsive while open, redrawing only what changed.
- 1519 tests.

## v1.7.3 (Build 20261011)

See the [release notes](releases/v1.7.3.md) for details, including the confirmed defaults. Results do not
change.

- **Curve Mapping detail.** Mapped curves table: unit, coverage (warning below 50 %), range, Auto or
  Manual mapping.
- **Changes since the last run.** The Parameters window lists what changed since the active well's
  last run; **Revert to last run** restores those parameters (project values are shared, tops are not
  reverted).
- **Plot engine under Advanced** on the Log Display tab.
- The Sw > 1.05 warning needs at least 10 clean samples in the zone.
- README: SmartScreen and SHA-256 check for the unsigned installer.
- 1338 tests.

## v1.7.2 (Build 20261011)

See the [release notes](releases/v1.7.2.md) for details, including the reference-case deltas. **Results change**;
sessions from 1.7.1 and older show a notice and every well is out of date until Run.

### Calculation changes

- **Porosity.** PHIT on every porosity path; D-N combination Average (default) or RMS, RMS on gas
  samples; RMS reproduces the old PHIT. Gas flag needs a 0.02 crossover and Vsh ≤ 0.40; PHIE_GAS ≤ PHIT. The
  neutron shale term uses `NPHI_shale − NPHI_matrix`.
- **Saturation.** Waxman-Smits and Dual-Water are solved on PHIT (`SWT_WS`, `SWT_DW`) and
  reported as effective Sw from the hydrocarbon volume; one validity rule (Sw 1 at porosity ≤ 0.001, Vsh 0–1)
  for every model; bound hits counted per model and zone. Waxman-Smits accepts Qv 0.
- **Rw, Rsh, shale.** Automatic Rw from the water-like samples (water leg, no contrast, or no
  water); automatic Rsh needs 10 shale samples; clamps warn. Zone GR baseline keeps the well's GRmax in a zone
  without shale. `VSH` from the Primary Vsh method.
- **Pay, HCPV, Swirr, permeability.** One thickness rule with local gap detection for
  pay and HCPV; thickness-weighted PHIE and Vsh, pore-volume-weighted Sw; Swirr floor applied last; the
  selected Swirr method feeds permeability; calibration fits C and P with Q held and the run's Buckles Swirr.

### Interface

- Log tracks in real units from one track definition; Sw track and histograms follow the primary model.
- Plot controls (HCPV mode, tops, crossplot sync) work on both engines; the export preview says what it shows
  and the depth interval applies to the export.
- Settings for the corrections: D-N combination, gas Crossover min and Gas Vsh max (per well and zone),
  Primary Vsh. Calculate Rw/Rsh shows its sample counts and warnings; the Permeability page shows the result's
  source, calibration notes and the Swirr mismatch warning while keeping Apply; temperature readout warns.
- Diagnostics: Sw Solver and Porosity Checks per model and zone (Sw above 1.05 before clipping is
  counted), Swirr method used and its limits, zones without shale; tables scroll sideways.
- Run issues carry codes, severities and field targets; counts below their limit are notes, so a normal run
  is a success banner.

### Sessions and provenance

- Source files are fingerprinted (SHA-256); a changed file is noted on restore and a missing one can be located.
  The provenance block records fingerprints, merge recipe and library versions.

### Quality

- Hand-worked formula values and Hypothesis property tests; 1322 tests.

## v1.7.1 (Build 20261011)

See the [release notes](releases/v1.7.1.md) for details.

### Trust and safety

- **Run issues.** Runs with warnings show a warning banner with **Review**, which opens **Diagnostics → Run issues** (severity, zone, and **Go to** for each issue). The Data Browser shows the warning count of a well's last run, and the Summary Wells table has an **Issues** column. Calculate Rw/Rsh shows the estimate's warnings.
- **Used in last run.** The Summary cutoffs and the Diagnostics shale parameters show the values the last run used, with "Current settings differ — Run to update" when they changed, and "varies by zone" when zones differ.
- **Export freshness and provenance.** The Export tab shows whether results are current, and exporting out-of-date or failed wells asks first (Run out-of-date wells, Export last successful results, Cancel). Excel exports get a Provenance sheet and a Parameter / Scope / Value / Source summary table, LAS an `~OTHER` section, and CSV a `.provenance.txt` sidecar.
- **Field total** leaves out wells whose latest run failed; out-of-date wells count and are flagged ("4 wells (1 out of date)").
- **Stop analysis** in the Analysis menu, on the toolbar, and with `Esc` while a run is active.
- **Unsaved changes.** An asterisk in the window title, Save to the current file (`Ctrl+S`), **Save Session As…** (`Ctrl+Shift+S`), and a Save / Discard / Cancel prompt on Close, Load Session, and New Project.

### Intake and robustness

- Resistivity, RHOB, and DT samples ≤ 0 are set to NaN at load and in the run, and counted. A resistivity ≤ 0 no longer crashes the run.
- Core null sentinels and non-physical values are excluded and counted; a failed core calibration reports why.
- Declared curve units are checked against the values, depths outside −1 000 to 60 000 ft are refused, and a header TD or BHT without a unit is flagged in the temperature readout with an unusual-gradient warning.
- A tops column with `TVD` in its header is flagged and needs confirmation in the import dialog.
- A porosity of 0.15 is no longer substituted where no method gives a value.
- Input curves named like result columns are kept as `<NAME>_IN`; exports refuse duplicate column names with a clear error.
- A Per-Formation selection that matches no formation of a well fails that well instead of analysing all of it.
- Core samples are matched to the log only with valid log samples on both sides within the matching distance; cores beside log gaps are counted.
- Files over 500 MB, and merges over 2 000 000 depth points or about 1 GB, are refused before they start. Merge step and gap limit from sessions are clamped to the dialog's ranges.
- Exported text never becomes a spreadsheet formula (Excel literal text; CSV `'` prefix for `= + - @`).

### Merging and sessions

- Merging no longer extrapolates past a file's ends, keeps measured samples at gap edges, interpolates resistivity in log10, and accepts TVD and MD curves.
- Sessions store each merged well's own step, gap limit, and merge-rules version, and the Petrophyter version that saved them. Merged wells from v1.7.0 sessions are merged again under the new rules with a note.
- A session load that fails or skips every well keeps the open project.

### Build and documentation

- `requirements-lock.txt`, a test gate and `--self-test` check in the build script, `SHA256SUMS.txt` and environment manifest written by the build, and a GitHub Actions workflow.
- `docs/calculation-methods.md` matches the code (Vsh methods, Indonesian closed form, Simandoux form, automatic Rw and Rsh).
- 1078 tests; `pytest -n 8 -m "not slow"` runs them in about a minute.

## v1.7.0 (Build 20261010)

### Multi-well projects

- A project holds any number of wells. **Open LAS File(s)…** reads several files in the background and shows a **Load Summary** that groups them by well identity (UWI, API, or name). Files of one well are merged; files of different wells are never merged. Reloading a well with the same key replaces its data and keeps its tops, core data, and parameters.
- The Data Browser has one root per well, and a well selector appears in the toolbar. Tops, core data, analysis scope, and results belong to each well; a new well never inherits another well's tops or core data.
- **Run All Wells** (`Ctrl+Shift+R`) analyses every well in the background and skips wells whose parameters have not changed since their last run. **Run Analysis** (`F5`) always reruns the active well. Run is disabled only while the active well is running, so other wells can run meanwhile.
- The Summary tab adds a Zones pay table for the active well and, with two or more wells, a Wells table with a field total. Export writes the active well or all wells: Excel with Summary, Zones, and one sheet per well; CSV with a WELL column; one LAS file per well. The log can shade zones.

### Parameter scopes and zones

- Parameters can be set for the project, a well, a zone (formation), or a well · zone; the most specific entry wins. The Parameters window has a scope bar, a mode menu per field (Auto, Manual, Inherit, Copy to…, Set as project default), and a **Zones** grid.
- Zones run as their own segments with their own a, m, n, matrix and shale points, Rw, Rsh, and cutoffs. Auto estimates (Rw, Rsh, shale point) use only that scope's samples and fall back to the next scope when a zone is too thin; the source of every value is shown.
- The shale point accepts **Auto** per well and per zone. Calculate and Apply work on the edited scope.
- A lithology preset at a well or zone scope supplies a, m, and n there and stays linked; typing a value switches it to Custom. Older sessions with explicit values equal to the preset are collapsed on load.
- Permeability **Calculate** fits Wyllie-Rose coefficients to the edited scope. A zone with fewer than five core pairs reports it instead of widening the fit.
- Zones with no gross, no net reservoir, or no net pay are marked in the Summary Zones table, and the limiting cutoff is marked in the Zones grid, with a tooltip that explains the likely cause. Results are stored in `summary["zone_diagnostics"]`.

### Rw, Rsh, and formation temperature

- Rw and Rsh each have an **Auto** checkbox. Manual values are used as entered, and **Apply Calculated Values** switches both to manual.
- Auto Rw uses the Rwa method on clean (Vsh < 0.3), porous samples.
- **Correct resistivities for formation temperature** corrects Rw with Arps' equation at every sample, and also an auto Rsh, a manual Rsh with a new **Rsh ref. temp**, and the Dual-Water Rwb. **Waxman-Smits B from temperature** (Juhasz, 1981) is optional. Applying a calculated Rsh stores its reference temperature. All options are off by default.
- Formation temperature follows true vertical depth: a mapped **TVD** curve in Curve Mapping, then a TVD depth index, then measured depth. A **Datum depth** sets where the surface temperature applies, the gradient can come from the LAS header (BHT and TD), and a live readout shows the temperature at the log ends.

### Multi-well tops and core import

- Added **File → Open Formation Tops (Multi-Well)…** and **Open Core Data (Multi-Well)…**, also in the Data Browser well menu. One file with a well column is assigned to the loaded wells in a preview dialog: detected delimiter and encoding, column mapping, depth unit, fill-down for merged cells, sheet, a raw preview, and one row per file well with its match, existing data, Keep or Replace action, porosity scale, and notes. Nothing changes until you confirm, and a failed assignment changes nothing.
- **Open Formation Tops…** and **Open Core Data…** send a file with a well column to the same dialog. The last formation of a tops file without bottom depths runs to the bottom of the log.
- Tops and core files can be `.xlsx`, and can be delimited by tab, comma, semicolon, or pipe, with UTF-8 or Windows-1252 text, comment and preamble lines, a unit row, and decimal commas. Commas that all read as thousands groups (`1,250`) are thousands separators.
- Every excluded row is counted with its file line number and reason. Core porosity is read as percent or fraction per well from its median, with an override in the dialog. A TVD core depth column raises a warning. Petrel `Surface` and `MD` columns and `wellbore` or `borehole` well columns are recognised.

### LAS loading

- The LAS parser reads UWI, API, location, service company, date, KB/GL/DF elevations, BHT, and TD. The depth unit falls back to the depth curve's unit.
- Neutron in percent, density in kg/m³, and sonic in µs/m are converted to V/V, g/cm³, and µs/ft at load (inferred from the value range when the unit is missing), with a note.
- Merging refuses files from different wells and reports per-curve units and sources. Merge warnings and every file's unit notes appear in one banner.

### Sessions

- Session format 2.0 stores the whole project: project and zone parameters, and for each well its LAS paths, merge settings, curve mapping, analysis scope, parameters, and tops and core files. Loading it re-reads the files; results are not stored, so restored wells need a run.
- Format 2.1 adds an import record for each well's tops and core data and replays it exactly on load, with a fallback to name matching and a note.
- Loading a session rebuilds its wells in the background. The window stays responsive, the status bar shows `Restoring 3 of 10: BKS-03`, and New Project or Load Session cancels the restore.
- Format 1.x sessions still load: their parameters are applied to the project. Sessions saved by v1.7.0 cannot be opened by v1.6.0 or older.

### Interface and responsiveness

- Every menu action has an icon, and menus use a fixed icon column.
- The Parameters pages no longer show background bands behind sliders and forms. The Cutoffs page is a single label, slider, and value grid.
- The Diagnostics porosity table marks the selected method with bold text, a check icon, and a tooltip instead of a "(selected)" suffix.
- Chart titles and labels use normal weight consistently.
- Without pyqtgraph, the log engine combo disables the Interactive item, labels it "Interactive (requires pyqtgraph)", and selects Classic.
- Interactive log track titles, formation-top lines, and the depth region follow the theme.
- Loading a LAS file refreshes the result tabs once instead of twice, and hidden plot tabs redraw only when shown.
- The status bar shows the stage of the running well, or the combined progress and the current well and stage when several wells run.
- Merge interpolation and the Waxman-Smits and Dual-Water solvers are vectorised; both models on 10,000 samples take about 10 ms instead of 0.7 s.

### Fixes

- While LAS files are loading or merging, New Project, Open LAS/Formation Tops/Core Data (single and multi-well), Load Session, Merge LAS Files, Run Analysis, and Run All Wells are disabled, so they cannot replace the data in use. Data Browser shortcuts honour the same state.
- Quitting during an analysis, a load, or a session restore asks for confirmation.
- Numbers use the English (US) format (decimal point) regardless of the Windows regional setting.
- The Diagnostics method name is no longer truncated.
- Loading a LAS file of a different well no longer keeps the previous well's tops, core data, and formation selection.
- The installer bundles the Intel MKL libraries that scipy needs. Without Anaconda on the PC, v1.6.0 could close with "Intel oneMKL FATAL ERROR: Cannot load mkl_intel_thread.2.dll" when a feature used scipy's linear algebra, for example permeability calibration from core.

### Calculation changes from v1.6.0

- A manual Rsh is used as entered; v1.6.0 replaced it with the estimate from the data.
- Auto Rw uses the Rwa method on clean, porous samples instead of raw NPHI and the lowest RT quartile. When no estimate exists (for example, shale-only data), the entered Rw is used with a warning.
- Calculate Rw/Rsh and VShale use the same GR baseline rule as the analysis (P5/P95 with at least 20 API separation).
- With several VShale methods selected, the VSH column holds the series used downstream.
- Curves in non-standard units (see LAS loading) are converted before the analysis.

On the reference test cases, results with default settings are unchanged from v1.6.0 except for shale-only data with auto Rw. Session files from v1.6.0 or older that store Rw ≤ 0.01 load with Rw in Auto mode.

## v1.6.0 (Build 20261009)

### New interface

- Replaced the left sidebar with a menu bar (File, Session, Analysis, Parameters, Corrections, View, Help) and a main toolbar.
- Added a read-only **Data Browser** tree that lists loaded LAS files, curves, formation tops, and core data.
- Moved every analysis setting into a modeless **Parameters** window with ten pages, so parameters stay open while you review results.
- Added a **Merge LAS Files** dialog in place of the sidebar merge block.
- Added a status bar with analysis progress, a QC status chip, and a stale-results indicator that appears after parameters change.
- Replaced informational pop-ups with non-blocking notification banners.
- The window layout, Data Browser visibility, and Parameters window position are remembered between launches.

### Design system

- Introduced a token-based design system (`themes/tokens.py`) that renders the Light and Dark stylesheets from one template.
- Replaced emoji and ad-hoc icons with a bundled, theme-aware Lucide icon set (ISC license); icons recolor immediately when the theme changes.
- Unified result tables (shared table model, consistent decimals and alignment) and themed all plot text, axes, and toolbars.
- Added automated design-system compliance tests (no hard-coded colors, inline styles, emoji, or informational modals).

### Fixes

- The Interactive log now opens fitted to the data's depth range instead of starting at depth 0, which had squeezed the curves into the bottom of the tracks.
- Per-file row counts in the Data Browser are correct after a LAS merge.
- The stale-results indicator is cleared when new data is loaded.
- Chart text is readable in the Dark theme.
- Cancelling or failing a merge preparation no longer leaves the merge state inconsistent.

### Build and packaging

- `pyqtgraph` and `PyOpenGL` are now listed in `requirements.txt` (required for the Interactive log engine).
- Build scripts default to the `mldl` Conda environment used for release builds.
- The installer now ships `LICENSE`, `LICENSE-APACHE-2.0`, `LICENSE-GPL-3.0`, and `NOTICE`.
- Added `run_petrophyter.bat` to launch the application from source with a double-click.

## v1.5.0 (Build 20260814)

### New features

- Added explicit, configurable neutron matrix responses for quartz, limestone, and dolomite; values persist in saved sessions.
- Added Waxman-Smits and Dual-Water results to saturation diagnostics, including visible no-root and solver-failure warnings.
- Added resilient rotating file logging initialized during application startup.

### Data integrity and calculation improvements

- Hardened LAS, core, and formation-top parsing with per-load state resets, clearer caller-visible errors, UTF-8-first decoding, depth-alias resolution, sorted depth data, and safer overlap handling.
- Hardened LAS merge/export validation, curve mnemonic and metadata handling, null replacement, and numeric dtype checks.
- Added validation for petrophysical formula parameters, safer PHIE selection and fallback behavior, and consistent external-series alignment for statistics.
- Made analysis-result storage, session files, and exported outputs safer through atomic state updates and atomic writes.

### UI and visualization improvements

- Restored supported analysis parameters more completely when loading sessions and added `set_params` helpers to parameter widgets.
- Displayed every available water-saturation curve in the composite log and improved summary handling for NaN and numeric values.
- Standardized theme APIs and refreshed diagnostic plots, histograms, QC charts, summary charts, and interactive logs immediately when the theme changes.
- Reset tabs and derived results reliably when source LAS/QC/analysis data changes or becomes unavailable.
- Sanitized detailed error messages shown in the UI while preserving actionable information in logs.

### Documentation and quality

- Reorganized the README into focused installation, user-guide, formats, calculations, visualization/export, session, troubleshooting, build, changelog, and licensing documentation.
- Removed committed bytecode and other local/sensitive artifacts from version control.
- Hardened Windows packaging by using the selected Conda interpreter, bundling forwarded MKL runtime dependencies, removing stale duplicate Qt MSVC runtimes, and supporting current-user registry installation.
- Added broad regression coverage for I/O, statistics, petrophysics, services, models, themes, QC, UI state, and build configuration.

## v1.4.0 (Build 20260113)

### New features

- Added Light and Dark themes, with the selection saved for future launches.
- Theme switching now updates the entire application immediately without a restart.

### Improvements

- Advanced Parameters groups expand and collapse smoothly and remain reliably visible.
- The About dialog is consistent with both themes, with improved license-table readability.
- Sidebar toolbar and helper buttons use more consistent colors.

### Bug fixes

- Fixed a crash when opening the About dialog.
- Fixed cases where Advanced Parameters appeared blank because of collapsed-container sizing.

## v1.3.0 (Build 20260109)

### New features

- Added a **New Project** button to reset application state.
- Added a Porosity Method selector for PHIE_DN, PHIE_D, PHIE_N, PHIE_S, and PHIE_GAS, with intelligent fallback logic.

### Improvements

- The Sw histogram in the Diagnostics tab uses density mode and supports multiple-method overlays.
- Added count labels to histogram bars in single-method display.
- Standardized histogram binning to a 0–1 range with 30 bins.

### Bug fixes

- Fixed **New Project** not clearing Top MD and Bottom MD spinboxes in the Petrophysics and Export tabs.
- Fixed `calculated_shale` being cleared before the Diagnostics tab could show its statistics.
- Added `reset_ui()` to every tab for complete project reset.

## v1.2 (Build 20260106)

### New features

- Added HCPV calculation.
- Added Waxman-Smits and Dual-Water saturation models.
- Added Net Pay, Net Reservoir, Gross, and Fraction Only HCPV display modes.

### Improvements

- Accelerated the PyQtGraph log engine with OpenGL.
- Throttled mouse events to approximately 30 FPS.
- Improved performance for datasets containing approximately 6,800 or more points.

### Bug fixes

- Fixed the HCPV visibility checkbox.
- Fixed a signal connection that caused mouse events to run six times redundantly.

## v1.1 (December 30, 2025)

### New features

- Interactive GPU-accelerated PyQtGraph log display
- JSON session save and load
- Gas correction for PHIE
- Asynchronous calculations to prevent UI freezes
- Unit-test foundation for development

### Improvements

- Six-track composite log with zoom, pan, and crosshair
- Draggable depth-region selection
- Formation-top overlay
- Analysis progress indicators

### Bug fixes

- Various UI and UX corrections
- Better responsiveness during long calculations

## v1.0 Final (December 23, 2025) — Initial Release

### Core features

- LAS loading with automatic curve detection
- Feet/meters depth-unit detection
- Multi-LAS merging with quality scoring
- Formation-top loading and overlays

### Calculations

- Vsh: GR Linear, Larionov Tertiary/Older, SP, and Neutron-Density
- Statistical P5/P95 and manual GR baselines
- Three shale-parameter estimation methods
- Density, Neutron, Sonic, and Neutron-Density porosity
- Archie, Indonesian, and Simandoux water saturation
- Hierarchical, Buckles, Clean Zone, and Statistical Swirr
- Timur and Wyllie-Rose permeability with core calibration
- Net-pay analysis with configurable cutoffs

### Visualization

- Matplotlib classic-log display
- Triple-combo preview
- Neutron-density and porosity-permeability crossplots

### Quality control

- Curve QC with quality scoring
- Bad-hole and data-gap detection
- IQR outlier detection

### Export

- Excel (`.xlsx`), CSV (`.csv`), and LAS (`.las`)

## Pre-Release History: Alpha to Beta

**Origins: October 2024 – January 2025**

Petrophyter began as an academic and research project intended to simplify petrophysics teaching and exploration workflows.

| Phase | Period | Platform | Description |
|---|---|---|---|
| **Concept & Research** | Oct 2024 | Jupyter Notebook | Initial idea development and algorithm prototypes with interactive cells |
| **Alpha** | Jan 2025 | Jupyter Notebook | Integrated notebook with interactive petrophysical-calculation widgets |
| **Beta** | Feb–Sep 2025 | Streamlit | Web prototype with improved UI and UX for user testing |
| **v1.0 Development** | Oct 2025 | PyQt6 | Migration to a desktop application |

Initial Notebook and Streamlit features included LAS loading and parsing, Vsh, porosity, Sw and permeability calculations, core-data validation, and result export.

## Migration to PyQt6 (October 2025)

The Streamlit-to-PyQt6 transition was driven by:

- Better performance for large LAS files and complex calculations.
- Straightforward compilation to a Windows executable for distribution.

> **Development note:** Advanced AI coding agents significantly accelerated the PyQt6 migration and later feature development by assisting with architecture design and debugging.
